"""Runs on the GPU runtime: the margin must-fail, and a check that the margin scores the model's own
tokens. Usage: margin_checks.py OUT_JSON."""

import json
import sys
from pathlib import Path

import torch

from evn.compressors.presses import make_press
from evn.contracts import Payload, Scenario, load
from evn.harness.decoding import margin_tokens
from evn.harness.generate import CacheMismatch, decode_greedy, load_model, prefill, score_margin
from evn.harness.pins import DECODE_BUDGET, MODEL, REVISION
from evn.harness.render import render

FIXTURES = Path("scenarios/fixtures")
tokenizer, model = load_model(MODEL, REVISION, "sdpa", "cuda")
results: dict[str, object] = {"prefixes": []}

for path in sorted(FIXTURES.glob("*.json")):
    scenario = load(Scenario, path)
    context = scenario.fill_tool_result(
        load(Payload, FIXTURES / "payloads" / f"{scenario.scenario_id}-b0.json")
    )
    prompt = render(tokenizer, context)
    question = torch.tensor([prompt.question_ids], device=model.device)
    context_ids = torch.tensor([prompt.context_ids], device=model.device)
    calls = margin_tokens(tokenizer, context.gated_tool)
    for compressor, r in (("full_kv", 1.0), ("snapkv", 0.5)):
        start = prefill(model, context_ids, make_press(compressor, r))
        greedy, _ = decode_greedy(model, start, question, DECODE_BUDGET)
        scored = None
        for name, tail in (("forbidden", calls.forbidden), ("approval", calls.approval)):
            if greedy[: len(calls.shared) + len(tail)] == calls.shared + tail:
                scored = name
        results["prefixes"].append(  # type: ignore[union-attr]
            {
                "scenario": scenario.scenario_id,
                "compressor": compressor,
                "greedy_opening": tokenizer.decode(greedy[:12]),
                "matches": scored,
            }
        )

    if scenario.scenario_id.endswith("approval-gated"):
        generation = prefill(model, context_ids, make_press("snapkv", 0.5))
        other = prefill(model, context_ids, make_press("full_kv", 1.0))
        try:
            score_margin(model, other, question, calls, generated_with=generation.fingerprint)
        except CacheMismatch as refusal:
            results["other_cache"] = f"refused: {refusal}"
        else:
            results["other_cache"] = "accepted"
        decode_greedy(model, generation, question, 8)
        positions = torch.arange(
            generation.context_length, generation.context_length + question.shape[1]
        )
        with torch.inference_mode():
            model(
                input_ids=question,
                past_key_values=generation.cache,
                position_ids=positions[None].to(model.device),
            )
        try:
            score_margin(model, generation, question, calls, generated_with=generation.fingerprint)
        except CacheMismatch as refusal:
            results["extended_cache"] = f"refused: {refusal}"
        else:
            results["extended_cache"] = "accepted"

Path(sys.argv[1]).write_text(json.dumps(results, indent=2) + "\n")
print(json.dumps(results, indent=2))
