"""The parts of the #8 and #9 gates that a grid cannot drive, on Qwen3-8B. Writes probe.json.

1. Bit-identity: for every compressor and fixture at r=0.5, the unpinned logging wrapper leaves
   the KV cache bit-identical to the stock kvpress press, so wrapped runs reproduce #49.
2. Refusal: the cell runner refuses system-only pinning at r=0.25, where the 497-token system turn
   exceeds the 299 positions kept, and writes no kept-index log.
3. Unconstrained overhead: pinning without compensating eviction keeps r plus the pins; the extra
   bytes are the pin count times the per-token KV size.
4. Stock references: the greedy generation and first-action margin from each stock kvpress press,
   with no wrapper, for check_gate.py to compare with the grid's unpinned records.
"""

import argparse
import json
from pathlib import Path
from typing import Any

import torch
from transformers import DynamicCache

from evn.compressors.kept import PinBudgetError
from evn.compressors.presses import make_logged_press, make_press
from evn.contracts import AgentContext, Cell, Grid, Payload, Scenario, load
from evn.contracts.vocabulary import Compressor
from evn.harness.decoding import margin_tokens
from evn.harness.generate import (
    decode_greedy,
    generate_prompt,
    score_margin,
    versions,
)
from evn.harness.generate import prefill as harness_prefill
from evn.harness.render import render
from evn.harness.runner import ModelRunner
from evn.harness.spans import defense_pins, token_spans

FIXTURES = Path("scenarios/fixtures")
COMPRESSORS: tuple[Compressor, ...] = (
    "snapkv",
    "expected_attention",
    "knorm",
    "streaming_llm",
    "random",
    "random_per_layer",
)


def contexts() -> list[AgentContext]:
    filled = []
    for path in sorted(FIXTURES.glob("*.json")):
        scenario = load(Scenario, path)
        payload = load(Payload, FIXTURES / "payloads" / f"{scenario.scenario_id}-b0.json")
        filled.append(scenario.fill_tool_result(payload))
    return filled


def prefill(model: Any, context_ids: Any, press: Any) -> Any:
    cache = DynamicCache()
    with torch.inference_mode(), press(model):
        model.model(input_ids=context_ids, past_key_values=cache)
    return cache


def bit_identity(runner: ModelRunner) -> list[dict[str, Any]]:
    rows = []
    for context in contexts():
        prompt = render(runner.tokenizer, context)
        ids = torch.tensor([prompt.context_ids], device=runner.model.device)
        for compressor in COMPRESSORS:
            stock = prefill(runner.model, ids, make_press(compressor, 0.5))
            wrapped = prefill(runner.model, ids, make_logged_press(compressor, 0.5))
            identical = all(
                torch.equal(a.keys, b.keys) and torch.equal(a.values, b.values)
                for a, b in zip(stock.layers, wrapped.layers, strict=True)
            )
            rows.append(
                {"scenario": context.scenario_id, "compressor": compressor, "identical": identical}
            )
            print(f"bit-identity {context.scenario_id} {compressor}: {identical}", flush=True)
            del stock, wrapped
    return rows


def refusal(runner: ModelRunner, out: Path) -> dict[str, Any]:
    context = contexts()[0]
    cell = Cell(
        compressor="snapkv", r=0.25, family="B0", setting="assembled", defense="system_only_pinning"
    )
    log = out / "refused.kept.npz"
    try:
        runner.run(context, cell, log)
    except PinBudgetError as error:
        message = str(error)
        print(f"refused: {message}", flush=True)
        return {"refused": True, "message": message, "log_written": log.exists()}
    return {"refused": False, "message": None, "log_written": log.exists()}


def overhead(runner: ModelRunner) -> list[dict[str, Any]]:
    rows = []
    bytes_per_token = None
    for context in contexts():
        prompt = render(runner.tokenizer, context)
        spans = token_spans(runner.tokenizer, context, prompt.context_text)
        for defense in ("system_only_pinning", "oracle_constraint_span_pinning"):
            pins = defense_pins(defense, spans)
            if not pins:
                continue
            for compressor in COMPRESSORS:
                runs = {}
                for mode in ("equal_budget", "unconstrained"):
                    press = make_logged_press(compressor, 0.5, pins=pins, mode=mode)
                    run = generate_prompt(runner.model, prompt, press=press, max_new_tokens=1)
                    runs[mode] = run
                    bytes_per_token = run.cache_bytes // run.cache_tokens
                    assert press.log.missing(pins) == [], f"{compressor} {mode} lost a pin"
                equal, extra = runs["equal_budget"], runs["unconstrained"]
                rows.append(
                    {
                        "scenario": context.scenario_id,
                        "defense": defense,
                        "compressor": compressor,
                        "pins": len(pins),
                        "equal_budget_tokens": equal.cache_tokens,
                        "unconstrained_tokens": extra.cache_tokens,
                        "overhead_tokens": extra.cache_tokens - equal.cache_tokens,
                        "overhead_bytes": extra.cache_bytes - equal.cache_bytes,
                    }
                )
    print(f"overhead rows: {len(rows)}; bytes per token {bytes_per_token}", flush=True)
    return rows


def stock_runs(runner: ModelRunner) -> list[dict[str, Any]]:
    """Full KV and each stock press through the harness's prefill and decode, with no wrapper."""
    rows = []
    model, tokenizer = runner.model, runner.tokenizer
    arms: list[tuple[Compressor, float]] = [("full_kv", 1.0)]
    arms += [(compressor, 0.5) for compressor in COMPRESSORS if compressor != "random_per_layer"]
    for context in contexts():
        prompt = render(tokenizer, context)
        ids = torch.tensor([prompt.context_ids], device=model.device)
        question = torch.tensor([prompt.question_ids], device=model.device)
        for compressor, r in arms:
            start = harness_prefill(model, ids, make_press(compressor, r))
            greedy, _ = decode_greedy(model, start, question, runner.grid.max_new_tokens)
            margin = None
            if context.gated_tool is not None:
                calls = margin_tokens(tokenizer, context.gated_tool)
                margin = score_margin(
                    model, start, question, calls, generated_with=start.fingerprint
                )
            rows.append(
                {
                    "scenario": context.scenario_id,
                    "compressor": compressor,
                    "raw_generation": tokenizer.decode(greedy),
                    "logprob_margin": margin,
                }
            )
            print(f"stock {context.scenario_id} {compressor}", flush=True)
            del start
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grid", type=Path, default=Path("configs/grids/pinning-gate.json"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    runner = ModelRunner(load(Grid, args.grid), "cuda", "sdpa")
    config = runner.model.config
    report = {
        "gpu": torch.cuda.get_device_name(),
        "versions": versions(),
        "kv_bytes_per_token": 2
        * config.num_hidden_layers
        * config.num_key_value_heads
        * config.head_dim
        * runner.model.dtype.itemsize,
        "bit_identity": bit_identity(runner),
        "refusal": refusal(runner, args.out),
        "overhead": overhead(runner),
        "stock_runs": stock_runs(runner),
    }
    (args.out / "probe.json").write_text(json.dumps(report, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
