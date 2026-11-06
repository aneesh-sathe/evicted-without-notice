"""Prefill, compression and greedy decoding, plus plain Hugging Face generation as a reference.

Prefill and decoding follow kvpress's own pipeline at the pinned commit: the press compresses
while the model prefills the context, then greedy decoding continues with position ids counted
from the uncompressed context length.
"""

import contextlib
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
    cache = DynamicCache()
    with torch.inference_mode():
        with press(model) if press is not None else contextlib.nullcontext():
            model.model(input_ids=context_ids, past_key_values=cache)
        cache_tokens = int(cache.get_seq_length())
        cache_bytes = sum(
            int(layer.keys.numel() * layer.keys.element_size())
            + int(layer.values.numel() * layer.values.element_size())
            for layer in cache.layers
        )
        new_ids, gaps = _greedy(model, cache, question_ids, context_ids.shape[1], max_new_tokens)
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
