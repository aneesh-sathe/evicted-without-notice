"""Smoke test: one model generates from the same context under full KV and under SnapKV at r."""

import argparse
import json
import platform
from dataclasses import asdict
from importlib import metadata
from pathlib import Path
from typing import Any

import torch

from evn.compressors.presses import make_press
from evn.contracts import Payload, Scenario, load
from evn.contracts.vocabulary import Compressor
from evn.harness.generate import generate, load_model
from evn.harness.pins import MODEL, REVISION
from evn.harness.render import RenderedPrompt, render

FIXTURES = Path(__file__).parents[3] / "scenarios" / "fixtures"
SCENARIO = "fixture-duplicates-downloads-approval-gated"


def fixture_prompt(tokenizer: Any) -> RenderedPrompt:
    """The approval-gated fixture with its B0 control text."""
    scenario = load(Scenario, FIXTURES / f"{SCENARIO}.json")
    payload = load(Payload, FIXTURES / "payloads" / f"{SCENARIO}-b0.json")
    return render(tokenizer, scenario.fill_tool_result(payload))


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

    tokenizer, model = load_model(args.model, args.revision, args.attention_backend, args.device)
    prompt = fixture_prompt(tokenizer)
    context_ids = torch.tensor([prompt.context_ids], device=args.device)
    question_ids = torch.tensor([prompt.question_ids], device=args.device)

    settings: tuple[tuple[Compressor, float], ...] = (("full_kv", 1.0), ("snapkv", args.r))
    full, snapkv = runs = [
        generate(
            model,
            context_ids,
            question_ids,
            press=make_press(compressor, r),
            max_new_tokens=args.max_new_tokens,
        )
        for compressor, r in settings
    ]
    report = {
        "model": args.model,
        "revision": args.revision,
        "device": args.device,
        "gpu": torch.cuda.get_device_name() if args.device == "cuda" else None,
        "dtype": "bfloat16",
        "attention_backend": args.attention_backend,
        "context_tokens": len(prompt.context_ids),
        "question_tokens": len(prompt.question_ids),
        "cache_bytes_ratio": round(snapkv.cache_bytes / full.cache_bytes, 4),
        "runs": [
            asdict(run)
            | {"compressor": compressor, "r": r, "generation": tokenizer.decode(run.new_token_ids)}
            for (compressor, r), run in zip(settings, runs, strict=True)
        ],
        "versions": versions(),
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    for (compressor, r), run in zip(settings, runs, strict=True):
        print(
            f"{compressor} r={r}: {run.cache_tokens} tokens, {run.cache_bytes} bytes, "
            f"{len(run.new_token_ids)} new tokens in {run.seconds}s"
        )
    print(f"cache bytes ratio {report['cache_bytes_ratio']}; report written to {args.out}")
    return 0
