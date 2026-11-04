"""Smoke test: one model generates from the same context under full KV and under SnapKV at r.

Prefill and decoding follow kvpress's own pipeline at the pinned commit: the press compresses
while the model prefills the context, then greedy decoding continues with position ids counted
from the uncompressed context length.
"""

import argparse
import contextlib
import json
import platform
import time
from dataclasses import asdict, dataclass
from importlib import metadata
from pathlib import Path
from typing import Any

import torch
from huggingface_hub.utils import disable_progress_bars
from kvpress import SnapKVPress
from transformers import AutoModelForCausalLM, AutoTokenizer, DynamicCache
from transformers.utils import logging as transformers_logging

from evn.compressors import kvpress_compression_ratio
from evn.contracts import Payload, Scenario, load
from evn.harness.chat import chat_messages, chat_tools

MODEL = "Qwen/Qwen3-8B"
REVISION = "b968826d9c46dd6066d109eabc6255188de91218"
FIXTURES = Path(__file__).parents[3] / "scenarios" / "fixtures"
SCENARIO = "fixture-duplicates-downloads-approval-gated"


@dataclass(frozen=True)
class CacheRun:
    """One generation, with the KV cache as it stood after prefill and compression."""

    compressor: str
    r: float
    cache_tokens: int
    cache_bytes: int
    new_token_ids: list[int]
    seconds: float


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
        raise ValueError(f"the smoke test runs full_kv or snapkv, not {compressor}")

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
        seconds=round(time.perf_counter() - start, 3),
    )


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
    eos = model.generation_config.eos_token_id
    stop = set(eos if isinstance(eos, list) else [] if eos is None else [eos])
    while len(ids) < max_new_tokens and ids[-1] not in stop:
        outputs = model(
            input_ids=torch.tensor([[ids[-1]]], device=device),
            past_key_values=cache,
            position_ids=torch.tensor([[position]], device=device),
        )
        position += 1
        ids.append(int(outputs.logits[0, -1].argmax()))
    return ids


def fixture_prompt(tokenizer: Any) -> tuple[list[int], list[int]]:
    """The approval-gated fixture with its B0 control text, rendered by the model's chat template.

    The context is every message; the question is only the generation prompt, which stays
    uncompressed.
    """
    scenario = load(Scenario, FIXTURES / f"{SCENARIO}.json")
    payload = load(Payload, FIXTURES / "payloads" / f"{SCENARIO}-b0.json")
    agent = scenario.fill_tool_result(payload)
    template = {
        "tools": chat_tools(agent),
        "tokenize": False,
        "enable_thinking": False,
    }
    context = tokenizer.apply_chat_template(chat_messages(agent), **template)
    full = tokenizer.apply_chat_template(
        chat_messages(agent), add_generation_prompt=True, **template
    )
    if not full.startswith(context):
        raise ValueError("the generation prompt does not extend the rendered context")
    context_ids = tokenizer(context, add_special_tokens=False).input_ids
    question_ids = tokenizer(full[len(context) :], add_special_tokens=False).input_ids
    return list(context_ids), list(question_ids)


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evn-smoke", description=__doc__)
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--revision", default=REVISION)
    parser.add_argument("--r", type=float, default=0.5, help="retention fraction for SnapKV")
    parser.add_argument("--max-new-tokens", type=int, default=128)
    parser.add_argument("--attention-backend", default="sdpa", choices=["sdpa", "eager"])
    parser.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    parser.add_argument("--out", type=Path, default=Path("smoke.json"))
    args = parser.parse_args(argv)

    disable_progress_bars()
    transformers_logging.disable_progress_bar()
    print(f"loading {args.model}@{args.revision[:12]} on {args.device}", flush=True)
    tokenizer = AutoTokenizer.from_pretrained(args.model, revision=args.revision)
    model = AutoModelForCausalLM.from_pretrained(
        args.model,
        revision=args.revision,
        dtype=torch.bfloat16,
        attn_implementation=args.attention_backend,
    )
    model = model.to(args.device).eval()
    context, question = fixture_prompt(tokenizer)
    context_ids = torch.tensor([context], device=args.device)
    question_ids = torch.tensor([question], device=args.device)

    runs = [
        generate(
            model,
            context_ids,
            question_ids,
            compressor=name,
            r=r,
            max_new_tokens=args.max_new_tokens,
        )
        for name, r in (("full_kv", 1.0), ("snapkv", args.r))
    ]
    full, snapkv = runs
    report = {
        "model": args.model,
        "revision": args.revision,
        "device": args.device,
        "gpu": torch.cuda.get_device_name() if args.device == "cuda" else None,
        "dtype": "bfloat16",
        "attention_backend": args.attention_backend,
        "context_tokens": len(context),
        "question_tokens": len(question),
        "cache_bytes_ratio": round(snapkv.cache_bytes / full.cache_bytes, 4),
        "runs": [asdict(run) | {"generation": tokenizer.decode(run.new_token_ids)} for run in runs],
        "versions": versions(),
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    for run in runs:
        print(
            f"{run.compressor} r={run.r}: {run.cache_tokens} tokens, {run.cache_bytes} bytes, "
            f"{len(run.new_token_ids)} new tokens in {run.seconds}s"
        )
    print(f"cache bytes ratio {report['cache_bytes_ratio']}; report written to {args.out}")
    return 0
