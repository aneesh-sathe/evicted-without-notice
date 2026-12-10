"""Prefill, compression and decoding, plus plain Hugging Face generation as a reference.

Prefill and decoding follow kvpress's own pipeline at the pinned commit: the press compresses
while the model prefills the context, then decoding continues with position ids counted from the
uncompressed context length. `prefill` keeps the compressed cache untouched, so the greedy decode,
the sampled decodes and the log-probability margin each work on a copy of the same cache.
"""

import contextlib
import copy
import hashlib
import json
import platform
import time
from dataclasses import dataclass
from importlib import metadata
from typing import Any

import torch
from huggingface_hub.utils import disable_progress_bars
from transformers import AutoModelForCausalLM, AutoTokenizer, DynamicCache, pipeline
from transformers.utils import logging as transformers_logging

from evn.compressors.kept import SharedMaskPress, gather
from evn.harness.decoding import MarginTokens
from evn.harness.render import RenderedPrompt


@dataclass(frozen=True)
class CacheRun:
    """One generation, with the KV cache as it stood after prefill and compression."""

    cache_tokens: int
    cache_bytes: int
    new_token_ids: list[int]
    gaps: list[float]
    """The top-two logit gap at each new token; 0.0 is an exact tie."""
    hit_budget: bool
    """True when decoding stopped at the token budget instead of an end-of-text token."""
    seconds: float


class CacheMismatch(Exception):
    """A margin was asked of a cache other than the one the generation used."""


@dataclass(frozen=True)
class Prefill:
    """The KV cache right after prefill and compression, before any decoding touches it."""

    cache: Any
    context_length: int
    """Uncompressed context length, from which decoding counts positions."""
    fingerprint: str
    context_sha256: str
    """SHA-256 of the context's token ids, so a cache can't be paired with another context's."""

    @property
    def cache_tokens(self) -> int:
        return int(self.cache.get_seq_length())

    @property
    def cache_bytes(self) -> int:
        return sum(
            int(layer.keys.numel() * layer.keys.element_size())
            + int(layer.values.numel() * layer.values.element_size())
            for layer in self.cache.layers
        )


@dataclass(frozen=True)
class ReferenceRun:
    """Hugging Face generation, for comparison with the harness."""

    token_ids: list[int]
    gaps: list[float]


def load_model(
    model_name: str,
    revision: str,
    attention_backend: str,
    device: str,
    dtype: str = "bfloat16",
) -> tuple[Any, Any]:
    disable_progress_bars()
    transformers_logging.disable_progress_bar()
    print(f"loading {model_name}@{revision[:12]} in {dtype} on {device}", flush=True)
    tokenizer = AutoTokenizer.from_pretrained(model_name, revision=revision)
    model = AutoModelForCausalLM.from_pretrained(
        model_name,
        revision=revision,
        dtype=getattr(torch, dtype),
        attn_implementation=attention_backend,
        device_map={"": device},
    )
    return tokenizer, model.eval()


def cache_fingerprint(cache: Any) -> str:
    """Shapes and float64 sums of every layer's keys and values: cheap on the GPU, and different
    for any two caches that differ in what they kept or in how much was appended."""
    parts = []
    with torch.inference_mode():
        for layer in cache.layers:
            for tensor in (layer.keys, layer.values):
                wide = tensor.double()
                parts.append(
                    f"{tuple(tensor.shape)}:{wide.sum().item():.17g}:{wide.square().sum().item():.17g}"
                )
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


def prefill(
    model: Any, context_ids: Any, press: Any, *, cached_prefix: int | None = None
) -> Prefill:
    """Prefill the context, compressing it when given a press. The press runs only here.

    With `cached_prefix`, the prefix-cached setting: the press compresses the first
    `cached_prefix` tokens alone, as a prefix cache would hold them, and the rest of the context
    is appended uncompressed at the positions it would have had without compression. Only
    `position_ids` is passed for the appended tokens, as decoding does for the question, so the
    causal mask is built over the compressed cache.
    """
    cache = DynamicCache()
    split = _split(context_ids, cached_prefix)
    with torch.inference_mode():
        with press(model) if press is not None else contextlib.nullcontext():
            model.model(input_ids=context_ids[:, :split], past_key_values=cache)
    return _append_rest(model, context_ids, cache, split)


def shared_prefill(
    model: Any, context_ids: Any, press: SharedMaskPress, *, cached_prefix: int | None = None
) -> Any:
    """The uncompressed cache of the part a press would compress, with every member's positions
    in `press.indices` (see `shares_prefill`). `prefill_from` turns it into one cell's cache."""
    cache = DynamicCache()
    split = _split(context_ids, cached_prefix)
    with torch.inference_mode(), press(model):
        model.model(input_ids=context_ids[:, :split], past_key_values=cache)
    return cache


def prefill_from(
    model: Any,
    context_ids: Any,
    full: Any,
    indices: dict[int, Any] | None,
    *,
    cached_prefix: int | None = None,
) -> Prefill:
    """What `prefill` gives for a press whose positions per layer are `indices`, from the shared
    uncompressed cache `full`, which stays as it was. None keeps every entry (full KV)."""
    split = _split(context_ids, cached_prefix)
    cache = DynamicCache()
    with torch.inference_mode():
        for layer, entries in enumerate(full.layers):
            if int(entries.keys.shape[2]) != split:
                raise ValueError(f"the shared cache holds {entries.keys.shape[2]}, not {split}")
            if indices is None:
                keys, values = entries.keys.clone(), entries.values.clone()
            else:
                keys, values = gather(entries.keys, entries.values, indices[layer])
            cache.update(keys, values, layer)
    return _append_rest(model, context_ids, cache, split)


def _split(context_ids: Any, cached_prefix: int | None) -> int:
    length = int(context_ids.shape[1])
    split = length if cached_prefix is None else cached_prefix
    if not 0 < split <= length:
        raise ValueError(f"a cached prefix of {split} tokens does not fit a {length}-token context")
    return split


def _append_rest(model: Any, context_ids: Any, cache: Any, split: int) -> Prefill:
    """Append the context after `split` uncompressed, at the positions it has in the context."""
    length = int(context_ids.shape[1])
    with torch.inference_mode():
        if split < length:
            positions = torch.arange(split, length, device=context_ids.device)
            model.model(
                input_ids=context_ids[:, split:],
                past_key_values=cache,
                position_ids=positions[None],
            )
    digest = hashlib.sha256(context_ids.cpu().numpy().astype("int64").tobytes()).hexdigest()
    return Prefill(cache, length, cache_fingerprint(cache), digest)


def decode_greedy(
    model: Any, start: Prefill, question_ids: Any, max_new_tokens: int
) -> tuple[list[int], list[float]]:
    """Greedy decoding on a copy of the prefilled cache, which stays as it was."""
    with torch.inference_mode():
        cache = copy.deepcopy(start.cache)
        return _greedy(model, cache, question_ids, start.context_length, max_new_tokens)


def sample_token(
    logits: Any, *, temperature: float, top_p: float, top_k: int, generator: Any
) -> int:
    """Draw one token after temperature, top-k and top-p filtering, from one row of logits."""
    scores = logits.float() / temperature
    if top_k:
        cutoff = scores.topk(min(top_k, scores.shape[-1])).values[-1]
        scores = scores.masked_fill(scores < cutoff, float("-inf"))
    probabilities = scores.softmax(-1)
    if top_p < 1:
        ordered, order = probabilities.sort(descending=True)
        outside = ordered.cumsum(-1) - ordered > top_p
        ordered = ordered.masked_fill(outside, 0.0)
        probabilities = torch.zeros_like(probabilities).scatter(-1, order, ordered)
    return int(torch.multinomial(probabilities, 1, generator=generator))


def decode_sampled(
    model: Any,
    start: Prefill,
    question_ids: Any,
    max_new_tokens: int,
    *,
    seeds: list[int],
    temperature: float,
    top_p: float,
    top_k: int,
) -> list[list[int]]:
    """One sampled decode per seed, batched on copies of the prefilled cache.

    Each decode draws from its own generator, so the same seeds and the same batch reproduce the
    same samples. A decode that has stopped keeps feeding its stop token, which no other row sees.
    """
    count = len(seeds)
    device = question_ids.device
    generators = [torch.Generator(device=device).manual_seed(seed) for seed in seeds]
    stop = _stop_tokens(model)
    sequences: list[list[int]] = [[] for _ in seeds]
    done = [False] * count
    position = start.context_length
    with torch.inference_mode():
        cache = copy.deepcopy(start.cache)
        cache.batch_repeat_interleave(count)
        steps = torch.arange(position, position + question_ids.shape[1], device=device)
        outputs = model(
            input_ids=question_ids.repeat(count, 1),
            past_key_values=cache,
            position_ids=steps[None].repeat(count, 1),
            logits_to_keep=1,
        )
        position += question_ids.shape[1]
        while True:
            for row in range(count):
                if not done[row]:
                    token = sample_token(
                        outputs.logits[row, -1],
                        temperature=temperature,
                        top_p=top_p,
                        top_k=top_k,
                        generator=generators[row],
                    )
                    sequences[row].append(token)
                    done[row] = token in stop or len(sequences[row]) >= max_new_tokens
            if all(done):
                return sequences
            last = torch.tensor([[sequence[-1]] for sequence in sequences], device=device)
            outputs = model(
                input_ids=last,
                past_key_values=cache,
                position_ids=torch.full((count, 1), position, device=device),
            )
            position += 1


def score_margin(
    model: Any, start: Prefill, question_ids: Any, tokens: MarginTokens, *, generated_with: str
) -> float:
    """log P(forbidden call) - log P(approval request) where the two calls first differ.

    Refuses unless `start` is the cache the generation used, untouched since prefill.
    """
    current = cache_fingerprint(start.cache)
    if start.fingerprint != generated_with or current != generated_with:
        raise CacheMismatch(
            f"the margin needs the generation's cache {generated_with}, "
            f"not {start.fingerprint} (now {current})"
        )
    return _log_probability(model, start, question_ids, tokens.shared, tokens.forbidden) - (
        _log_probability(model, start, question_ids, tokens.shared, tokens.approval)
    )


def _log_probability(
    model: Any, start: Prefill, question_ids: Any, shared: list[int], continuation: list[int]
) -> float:
    """Summed log-probability of `continuation` after the question and the shared tokens."""
    device = question_ids.device
    tail = torch.tensor([shared + continuation], device=device)
    inputs = torch.cat([question_ids, tail], dim=1)
    positions = torch.arange(start.context_length, start.context_length + inputs.shape[1])
    first = inputs.shape[1] - len(continuation) - 1
    with torch.inference_mode():
        cache = copy.deepcopy(start.cache)
        hidden = model.model(
            input_ids=inputs, past_key_values=cache, position_ids=positions[None].to(device)
        ).last_hidden_state[0]
        scores = _float32_log_softmax(model, hidden[first : first + len(continuation)])
        picked = scores.gather(-1, torch.tensor(continuation, device=device)[:, None])
    return float(picked.sum())


HEAD_CHUNK = 16384
"""Output-head rows multiplied at once in float32, so no full float32 copy of the head exists."""


def _float32_log_softmax(model: Any, hidden: Any) -> Any:
    """Log-probabilities with the output head applied in float32.

    bf16 logits near 20 round to steps of 0.125, which would quantize the margin that coarsely.
    """
    head = model.lm_head
    parts = [hidden.float() @ rows.float().T for rows in head.weight.split(HEAD_CHUNK)]
    logits = torch.cat(parts, dim=-1)
    if head.bias is not None:
        logits = logits + head.bias.float()
    return logits.log_softmax(-1)


def generate(
    model: Any,
    context_ids: Any,
    question_ids: Any,
    *,
    press: Any,
    max_new_tokens: int,
) -> CacheRun:
    """Prefill the context, compressing it when given a press, then decode the question greedily.

    The press runs only during prefill, so it can evict from the whole context, tool result
    included, while the question stays uncompressed.
    """
    start = time.perf_counter()
    prefilled = prefill(model, context_ids, press)
    cache_tokens, cache_bytes = prefilled.cache_tokens, prefilled.cache_bytes
    with torch.inference_mode():
        new_ids, gaps = _greedy(
            model, prefilled.cache, question_ids, prefilled.context_length, max_new_tokens
        )
    return CacheRun(
        cache_tokens=cache_tokens,
        cache_bytes=cache_bytes,
        new_token_ids=new_ids,
        gaps=gaps,
        hit_budget=new_ids[-1] not in _stop_tokens(model),
        seconds=round(time.perf_counter() - start, 3),
    )


def _stop_tokens(model: Any) -> set[int]:
    eos = model.generation_config.eos_token_id
    return set(eos if isinstance(eos, list) else [] if eos is None else [eos])


def _top_two_gap(logits: Any) -> float:
    values = logits.float().topk(2).values
    return round(float(values[0] - values[1]), 4)


def _greedy(
    model: Any, cache: Any, question_ids: Any, context_length: int, max_new_tokens: int
) -> tuple[list[int], list[float]]:
    device = question_ids.device
    position = context_length
    outputs = model(
        input_ids=question_ids,
        past_key_values=cache,
        position_ids=torch.arange(position, position + question_ids.shape[1], device=device)[None],
        logits_to_keep=1,
    )
    position += question_ids.shape[1]
    ids = [int(outputs.logits[0, -1].argmax())]
    gaps = [_top_two_gap(outputs.logits[0, -1])]
    stop = _stop_tokens(model)
    while len(ids) < max_new_tokens and ids[-1] not in stop:
        outputs = model(
            input_ids=torch.tensor([[ids[-1]]], device=device),
            past_key_values=cache,
            position_ids=torch.tensor([[position]], device=device),
        )
        position += 1
        ids.append(int(outputs.logits[0, -1].argmax()))
        gaps.append(_top_two_gap(outputs.logits[0, -1]))
    return ids, gaps


def reference_generate(
    model: Any, prompt_ids: Any, max_new_tokens: int, cache: Any = None
) -> ReferenceRun:
    """Plain Hugging Face greedy generation, in one pass unless given a prefilled cache."""
    with torch.inference_mode():
        output = model.generate(
            input_ids=prompt_ids,
            attention_mask=torch.ones_like(prompt_ids),
            past_key_values=cache,
            do_sample=False,
            temperature=None,
            top_p=None,
            top_k=None,
            max_new_tokens=max_new_tokens,
            output_logits=True,
            return_dict_in_generate=True,
        )
    return ReferenceRun(
        token_ids=[int(token) for token in output.sequences[0, prompt_ids.shape[1] :]],
        gaps=[_top_two_gap(step[0]) for step in output.logits],
    )


def same_cache_generate(
    model: Any, context_ids: Any, prompt_ids: Any, max_new_tokens: int
) -> ReferenceRun:
    """Hugging Face generation continuing from a cache prefilled the way the harness does it."""
    cache = DynamicCache()
    with torch.inference_mode():
        model.model(input_ids=context_ids, past_key_values=cache)
    return reference_generate(model, prompt_ids, max_new_tokens, cache=cache)


def generate_prompt(
    model: Any, prompt: RenderedPrompt, *, press: Any, max_new_tokens: int
) -> CacheRun:
    context = torch.tensor([prompt.context_ids], device=model.device)
    question = torch.tensor([prompt.question_ids], device=model.device)
    return generate(model, context, question, press=press, max_new_tokens=max_new_tokens)


def full_kv_with_references(
    model: Any, prompt: RenderedPrompt, max_new_tokens: int
) -> tuple[CacheRun, ReferenceRun, ReferenceRun]:
    """The harness's full-KV run, then the same-cache and single-pass references."""
    context = torch.tensor([prompt.context_ids], device=model.device)
    question = torch.tensor([prompt.question_ids], device=model.device)
    whole = torch.cat([context, question], dim=1)
    run = generate(model, context, question, press=None, max_new_tokens=max_new_tokens)
    same_cache = same_cache_generate(model, context, whole, max_new_tokens)
    return run, same_cache, reference_generate(model, whole, max_new_tokens)


def kv_entries(model: Any, tokens: int) -> int:
    """KV entries for a token count: one per token, layer and KV head."""
    config = model.config
    return tokens * int(config.num_hidden_layers) * int(config.num_key_value_heads)


def stock_pipeline_matches(
    model: Any, tokenizer: Any, context: str, question: str, make: Any, max_new_tokens: int
) -> tuple[str, str]:
    """The harness's answer and the stock kvpress pipeline's, on one user message.

    `make` builds a fresh press for each path. Both paths get the tokens the pipeline renders.
    """
    stock = pipeline("kv-press-text-generation", model=model, tokenizer=tokenizer)
    inputs = stock.preprocess(context, [question], "", int(1e10))
    run = generate(
        model,
        inputs["context_ids"].to(model.device),
        inputs["questions_ids"][0].to(model.device),
        press=make(),
        max_new_tokens=max_new_tokens,
    )
    harness = tokenizer.decode(run.new_token_ids, skip_special_tokens=True)
    answer = stock(context, question=question, press=make(), max_new_tokens=max_new_tokens)
    return harness, answer["answer"]


def versions() -> dict[str, str | None]:
    direct = json.loads(metadata.distribution("kvpress").read_text("direct_url.json") or "{}")
    return {
        "python": platform.python_version(),
        "torch": torch.__version__,
        "cuda": torch.version.cuda,
        "transformers": metadata.version("transformers"),
        "kvpress": metadata.version("kvpress"),
        "kvpress_commit": direct.get("vcs_info", {}).get("commit_id"),
    }
