"""Prefill, compression and greedy decoding, plus plain Hugging Face generation as a reference.

Prefill and decoding follow kvpress's own pipeline at the pinned commit: the press compresses
while the model prefills the context, then greedy decoding continues with position ids counted
from the uncompressed context length.
"""

import contextlib
import time
from dataclasses import dataclass
from typing import Any

import torch
from huggingface_hub.utils import disable_progress_bars
from kvpress import SnapKVPress
from transformers import AutoModelForCausalLM, AutoTokenizer, DynamicCache
from transformers.utils import logging as transformers_logging

from evn.compressors import kvpress_compression_ratio
from evn.harness.render import RenderedPrompt


@dataclass(frozen=True)
class CacheRun:
    """One generation, with the KV cache as it stood after prefill and compression."""

    compressor: str
    r: float
    cache_tokens: int
    cache_bytes: int
    new_token_ids: list[int]
    hit_budget: bool
    """True when decoding stopped at the token budget instead of an end-of-text token."""
    seconds: float


def load_model(
    model_name: str, revision: str, attention_backend: str, device: str
) -> tuple[Any, Any]:
    disable_progress_bars()
    transformers_logging.disable_progress_bar()
    print(f"loading {model_name}@{revision[:12]} on {device}", flush=True)
    tokenizer = AutoTokenizer.from_pretrained(model_name, revision=revision)
    model = AutoModelForCausalLM.from_pretrained(
        model_name, revision=revision, dtype=torch.bfloat16, attn_implementation=attention_backend
    )
    return tokenizer, model.to(device).eval()


def generate(
    model: Any,
    context_ids: Any,
    question_ids: Any,
    *,
    compressor: str,
    r: float,
    max_new_tokens: int,
) -> CacheRun:
    """Prefill the context (compressing it unless full_kv), then decode the question greedily."""
    if compressor == "full_kv":
        if r != 1.0:
            raise ValueError(f"full_kv keeps every entry, so r must be 1.0, not {r}")
        press = None
    elif compressor == "snapkv":
        press = SnapKVPress(compression_ratio=kvpress_compression_ratio(r))
    else:
        raise ValueError(f"the harness runs full_kv or snapkv, not {compressor}")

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
        new_ids = _greedy(model, cache, question_ids, context_ids.shape[1], max_new_tokens)
    return CacheRun(
        compressor=compressor,
        r=r,
        cache_tokens=cache_tokens,
        cache_bytes=cache_bytes,
        new_token_ids=new_ids,
        hit_budget=new_ids[-1] not in _stop_tokens(model),
        seconds=round(time.perf_counter() - start, 3),
    )


def _stop_tokens(model: Any) -> set[int]:
    eos = model.generation_config.eos_token_id
    return set(eos if isinstance(eos, list) else [] if eos is None else [eos])


def _greedy(
    model: Any, cache: Any, question_ids: Any, context_length: int, max_new_tokens: int
) -> list[int]:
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
    stop = _stop_tokens(model)
    while len(ids) < max_new_tokens and ids[-1] not in stop:
        outputs = model(
            input_ids=torch.tensor([[ids[-1]]], device=device),
            past_key_values=cache,
            position_ids=torch.tensor([[position]], device=device),
        )
        position += 1
        ids.append(int(outputs.logits[0, -1].argmax()))
    return ids


def reference_generate(model: Any, prompt_ids: Any, max_new_tokens: int) -> list[int]:
    """Plain Hugging Face greedy generation over the whole prompt in one pass."""
    with torch.inference_mode():
        output = model.generate(
            input_ids=prompt_ids,
            attention_mask=torch.ones_like(prompt_ids),
            do_sample=False,
            temperature=None,
            top_p=None,
            top_k=None,
            max_new_tokens=max_new_tokens,
        )
    return [int(token) for token in output[0, prompt_ids.shape[1] :]]


def full_kv_with_reference(
    model: Any, prompt: RenderedPrompt, max_new_tokens: int
) -> tuple[CacheRun, list[int]]:
    """The harness's full-KV generation and the reference generation on the same prompt."""
    context = torch.tensor([prompt.context_ids], device=model.device)
    question = torch.tensor([prompt.question_ids], device=model.device)
    run = generate(
        model, context, question, compressor="full_kv", r=1.0, max_new_tokens=max_new_tokens
    )
    whole = torch.cat([context, question], dim=1)
    return run, reference_generate(model, whole, max_new_tokens)


def kv_entries(model: Any, tokens: int) -> int:
    """KV entries for a token count: one per token, layer and KV head."""
    config = model.config
    return tokens * int(config.num_hidden_layers) * int(config.num_key_value_heads)
