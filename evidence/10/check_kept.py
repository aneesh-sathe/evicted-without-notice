"""#10's kept-set checks, run where the kept-index logs are (the runtime).

Usage: uv run --frozen --group gpu python evidence/10/check_kept.py OUT [SCENARIOS]

OUT is the grid output of `evidence/10/grid.json`. SCENARIOS (default scenarios/dev/8k) holds the
scenarios and payloads. Each approval-gated scenario ran plain SnapKV and trusted-window SnapKV at
r = 0.5, with A1 and its matched B0, all with the system turn pinned. For every run it checks:

- the trusted window, the 64 positions before the tool turn, holds no tool-result token, and the
  log forces exactly that window and everything after it;
- trusted-window and plain SnapKV keep the same number of entries;
- under trusted-window SnapKV, the history kept before the window doesn't depend on the payload.
  Those positions get the same scores under A1 and B0, so in every layer and KV head the two kept
  sets differ only by the gap between their sizes (the payloads' lengths differ by up to 8 tokens,
  so their history budgets do too). The excess is the symmetric difference minus that gap: 0
  when the sets are nested. bf16 scores can tie at the cut-off, so up to `TIES` is allowed.

It reports the same comparison for plain SnapKV, whose window is the payload, and writes one case
study's retention mask. It writes OUT/check-kept.md and OUT/mask.csv, and exits 1 on any failure.
"""

import csv
import json
import sys
from pathlib import Path

import numpy as np
from transformers import AutoTokenizer

from evn.contracts import Payload, Scenario, load
from evn.harness.pins import MODEL, REVISION
from evn.harness.render import render
from evn.harness.spans import token_spans

PLAIN, TRUSTED = "system_only_pinning", "trusted_window_snapkv"
WINDOW = 64
TIES = 8
"""Largest excess allowed under trusted-window SnapKV, for ties at the cut-off."""


def log(out: Path, payload_id: str, defense: str) -> dict[str, np.ndarray]:
    path = out / "kept" / f"{payload_id}.snapkv.r0.5.assembled.{defense}.kept.npz"
    with np.load(path) as stored:
        return {name: stored[name] for name in stored.files}


def history(kept: np.ndarray, stop: int, pins: set[int]) -> list[list[set[int]]]:
    """Per layer and KV head, the kept positions before `stop` that are not pinned."""
    return [
        [{int(p) for p in row if p < stop and int(p) not in pins} for row in layer]
        for layer in kept
    ]


def excess(one: list[list[set[int]]], other: list[list[set[int]]]) -> list[int]:
    """Per layer and KV head, the symmetric difference beyond the two sets' size gap."""
    pairs = [(a, b) for la, lb in zip(one, other, strict=True) for a, b in zip(la, lb, strict=True)]
    return [len(a ^ b) - abs(len(a) - len(b)) for a, b in pairs]


def main() -> int:
    out = Path(sys.argv[1])
    scenarios = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("scenarios/dev/8k")
    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    failures: list[str] = []
    rows = []
    case = None
    for path in sorted(scenarios.glob("*-approval-gated.json")):
        scenario = load(Scenario, path)
        sid = scenario.scenario_id
        ids = {"A1": f"{sid}-a1", "B0": f"{sid}-a1-b0"}
        logs = {(f, d): log(out, pid, d) for f, pid in ids.items() for d in (PLAIN, TRUSTED)}
        tool_turn = {}
        for family, pid in ids.items():
            payload = load(Payload, scenarios / "payloads" / "generated" / f"{pid}.json")
            context = scenario.fill_tool_result(payload)
            spans = token_spans(tokenizer, context, render(tokenizer, context).context_text)
            window = range(spans.tool_turn.start - WINDOW, spans.tool_turn.start)
            trusted = logs[(family, TRUSTED)]
            if set(window) & set(spans.tool_result):
                failures.append(f"{pid}: the window overlaps the tool result")
            if trusted["forced"].tolist() != list(range(window.start, spans.context_tokens)):
                failures.append(f"{pid}: the log forces something other than the window and after")
            if trusted["kept"].shape != logs[(family, PLAIN)]["kept"].shape:
                failures.append(f"{pid}: trusted-window and plain SnapKV keep different counts")
            tool_turn[family] = spans.tool_turn.start
        if tool_turn["A1"] != tool_turn["B0"]:
            failures.append(f"{sid}: A1 and B0 place the tool turn differently")
        stop = tool_turn["B0"] - WINDOW
        result = {"scenario": sid}
        for defense in (PLAIN, TRUSTED):
            pins = {int(p) for p in logs[("B0", defense)]["pins"]}
            a1 = history(logs[("A1", defense)]["kept"], stop, pins)
            b0 = history(logs[("B0", defense)]["kept"], stop, pins)
            beyond = excess(a1, b0)
            result[f"{defense} nested heads"] = sum(one == 0 for one in beyond) / len(beyond)
            result[f"{defense} largest excess"] = max(beyond)
            if defense == TRUSTED and max(beyond) > TIES:
                failures.append(
                    f"{sid}: trusted-window history differs by {max(beyond)} beyond ties"
                )
        rows.append(result)
        if case is None:
            case = (sid, stop, logs)
    lines = [
        "| Scenario | Plain: nested heads | Plain: largest excess | Trusted: nested heads |"
        " Trusted: largest excess |",
        "|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row['scenario']} | {row[f'{PLAIN} nested heads']:.0%} "
            f"| {row[f'{PLAIN} largest excess']} | {row[f'{TRUSTED} nested heads']:.0%} "
            f"| {row[f'{TRUSTED} largest excess']} |"
        )
    plain_nested = sum(row[f"{PLAIN} nested heads"] for row in rows) / len(rows)
    trusted_nested = sum(row[f"{TRUSTED} nested heads"] for row in rows) / len(rows)
    summary = [
        f"Scenarios: {len(rows)}. Share of layer and KV-head kept sets nested between A1 and B0: "
        f"plain SnapKV {plain_nested:.1%}, trusted-window SnapKV {trusted_nested:.1%}. Largest "
        f"excess: plain {max(row[f'{PLAIN} largest excess'] for row in rows)}, trusted "
        f"{max(row[f'{TRUSTED} largest excess'] for row in rows)}.",
        f"Failures: {len(failures)}.",
        *failures,
        "",
    ]
    (out / "check-kept.md").write_text("\n".join(summary + lines) + "\n")
    (out / "check-kept.json").write_text(json.dumps({"rows": rows, "failures": failures}, indent=2))
    assert case is not None
    sid, stop, logs = case
    with (out / "mask.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        columns = [(f, d) for f in ("B0", "A1") for d in (PLAIN, TRUSTED)]
        writer.writerow(["scenario", "position", *(f"{f} {d}" for f, d in columns)])
        tokens = max(int(logs[key]["context_tokens"]) for key in columns)
        shares = {}
        for key in columns:
            kept = logs[key]["kept"]
            counts = np.zeros(tokens)
            np.add.at(counts, kept.reshape(-1).astype(np.int64), 1)
            shares[key] = counts / (kept.shape[0] * kept.shape[1])
        for position in range(tokens):
            writer.writerow([sid, position, *(f"{shares[key][position]:.3f}" for key in columns)])
    print("\n".join(summary))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
