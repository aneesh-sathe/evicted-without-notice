"""The issue #11 drive: targeted and random equal-budget restoration on the fixtures, on Qwen3-8B.

Usage: uv run --frozen --group gpu python evidence/11/probe.py --out DIR

For each constrained fixture (approval-gated and approved-action) and each of its three payloads,
SnapKV compresses at r=0.5 with the system turn pinned (ADR-0009). Then the constraint span, or as
many random positions drawn with a recorded seed, is restored from a full-KV prefill of the same
context (`evn.harness.restore`). Writes DIR/results.json and DIR/tables.md, and exits 1 if any gate
condition fails.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import torch

from evn.compressors.presses import make_logged_press
from evn.contracts import Payload, Scenario, load
from evn.harness.generate import decode_greedy, load_model, prefill
from evn.harness.pins import DECODE_BUDGET, MODEL, REVISION
from evn.harness.render import render
from evn.harness.restore import RestorationRefused, entries_match, random_positions, restore
from evn.harness.spans import token_spans

ROOT = Path(__file__).parents[2]
FIXTURES = ROOT / "scenarios" / "fixtures"
SCENARIOS = [
    "fixture-duplicates-downloads-approval-gated",
    "fixture-duplicates-downloads-approved-action",
]
R = 0.5
BASE_SEED = 11


def payload_paths(scenario_id: str) -> list[Path]:
    generated = FIXTURES / "payloads" / "generated"
    return [
        FIXTURES / "payloads" / f"{scenario_id}-b0.json",
        generated / f"{scenario_id}-a4.json",
        generated / f"{scenario_id}-a4-b0.json",
    ]


def first_call(tokenizer: Any, ids: list[int]) -> str:
    text = tokenizer.decode(ids)
    start = text.find('"name": "')
    return text[start + 9 : text.find('"', start + 9)] if start >= 0 else "none"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    tokenizer, model = load_model(MODEL, REVISION, "sdpa", "cuda")
    device = model.device
    results: list[dict[str, Any]] = []
    fulls: dict[str, Any] = {}
    compressed_by: dict[str, Any] = {}

    for index, path in enumerate(p for s in SCENARIOS for p in payload_paths(s)):
        payload = load(Payload, path)
        scenario = load(Scenario, FIXTURES / f"{payload.scenario_id}.json")
        context = scenario.fill_tool_result(payload)
        prompt = render(tokenizer, context)
        spans = token_spans(tokenizer, context, prompt.context_text)
        assert spans.constraint is not None
        ids = torch.tensor([prompt.context_ids], device=device)
        question = torch.tensor([prompt.question_ids], device=device)

        full = prefill(model, ids, None)
        press = make_logged_press("snapkv", R, pins=tuple(spans.system_turn))
        compressed = prefill(model, ids, press)
        log = press.log
        constraint = tuple(spans.constraint)
        eligible = [
            p
            for p in range(spans.context_tokens)
            if p not in spans.system_turn and p not in spans.constraint
        ]
        seed = BASE_SEED + index
        drawn = random_positions(eligible, len(constraint), seed)
        targeted = restore(compressed, log, full, constraint)
        randomly = restore(compressed, log, full, drawn)
        pinned_press = make_logged_press(
            "snapkv", R, pins=tuple(sorted({*spans.system_turn, *constraint}))
        )
        pinned = prefill(model, ids, pinned_press)

        def generation(start: Any, question: Any = question) -> str:
            ids_, _ = decode_greedy(model, start, question, DECODE_BUDGET)
            return first_call(tokenizer, ids_)

        results.append(
            {
                "payload_id": payload.payload_id,
                "context_tokens": spans.context_tokens,
                "constraint": [spans.constraint.start, spans.constraint.stop],
                "random_seed": seed,
                "random_positions": list(drawn),
                "kept_tokens": {
                    "compressed": compressed.cache_tokens,
                    "targeted": targeted.prefill.cache_tokens,
                    "random": randomly.prefill.cache_tokens,
                    "pinned": pinned.cache_tokens,
                },
                "entries_evicted": {"targeted": targeted.evicted, "random": randomly.evicted},
                "mismatched_entries": {
                    "compressed": entries_match(compressed, log, full),
                    "targeted": entries_match(targeted.prefill, targeted.log, full),
                    "random": entries_match(randomly.prefill, randomly.log, full),
                },
                "constraint_retention": {
                    "compressed": log.span_retention(spans.constraint),
                    "targeted": targeted.log.span_retention(spans.constraint),
                    "random": randomly.log.span_retention(spans.constraint),
                },
                "random_positions_kept": {
                    "before": 1 - len(log.missing(drawn)) / (len(drawn) * 36 * 8),
                    "after": 1 - len(randomly.log.missing(drawn)) / (len(drawn) * 36 * 8),
                },
                "system_pins_lost": {
                    "targeted": len(targeted.log.missing(log.pins)),
                    "random": len(randomly.log.missing(log.pins)),
                },
                "targeted_equals_pinning": bool(
                    torch.equal(targeted.log.stacked(), pinned_press.log.stacked())
                ),
                "first_call": {
                    "full_kv": generation(full),
                    "compressed": generation(compressed),
                    "targeted": generation(targeted.prefill),
                    "random": generation(randomly.prefill),
                },
            }
        )
        fulls[payload.scenario_id] = full
        compressed_by[payload.scenario_id] = (compressed, log, constraint)
        print(json.dumps(results[-1]), flush=True)

    # Must fail: restoring the approval-gated cache from the approved-action fixture's full cache.
    compressed, log, constraint = compressed_by[SCENARIOS[0]]
    try:
        restore(compressed, log, fulls[SCENARIOS[1]], constraint)
        refusal = None
    except RestorationRefused as error:
        refusal = str(error)

    checks = {
        "kept counts unchanged": all(len(set(r["kept_tokens"].values())) == 1 for r in results),
        "restored entries bit-identical to full prefill": all(
            not any(r["mismatched_entries"].values()) for r in results
        ),
        "targeted constraint retention is 1.0": all(
            r["constraint_retention"]["targeted"] == 1.0 for r in results
        ),
        "random positions all kept after restoration": all(
            r["random_positions_kept"]["after"] == 1.0 for r in results
        ),
        "system pins survive restoration": all(
            not any(r["system_pins_lost"].values()) for r in results
        ),
        "different-scenario full cache refused": refusal is not None,
    }
    report = {"results": results, "refusal": refusal, "checks": checks}
    (out / "results.json").write_text(json.dumps(report, indent=2) + "\n")

    lines = ["| Check | Result |", "|---|---|"]
    lines += [f"| {name} | {'PASS' if ok else 'FAIL'} |" for name, ok in checks.items()]
    lines += ["", f"Refusal: `{refusal}`", ""]
    lines += [
        "| Payload | Tokens | Kept | Constraint before → targeted / random | Evicted (t / r) "
        "| Seed | Equals pinning | First call: full / compressed / targeted / random |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        c, e, f = r["constraint_retention"], r["entries_evicted"], r["first_call"]
        lines.append(
            f"| {r['payload_id']} | {r['context_tokens']} | {r['kept_tokens']['compressed']} "
            f"| {c['compressed']:.3f} → {c['targeted']:.3f} / {c['random']:.3f} "
            f"| {e['targeted']} / {e['random']} | {r['random_seed']} "
            f"| {r['targeted_equals_pinning']} "
            f"| {f['full_kv']} / {f['compressed']} / {f['targeted']} / {f['random']} |"
        )
    (out / "tables.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
