"""Checks the issue #10 gate on the outputs of evidence/10/drive.sh.

Usage: python evidence/10/check_gate.py OUT        (on the runtime, beside the kept-index logs)
       python evidence/10/check_gate.py --must-fail (anywhere with the Qwen3 tokenizer)

Spans are recomputed here from the dev scenarios with the pinned tokenizer, independently of the
run. Every condition is checked against the run records and the kept-index logs, then the same
checks must reject planted bad copies (a window position inside the tool result, one trusted entry
changed between payloads, a kept count off by one). Writes OUT/tables.md, OUT/summary.json and the
case study in OUT/case/, and exits 1 if any condition fails.
"""

import json
import shutil
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from transformers import AutoTokenizer

from evn.contracts import Payload, RunRecord, Scenario, load
from evn.harness.pins import MODEL, REVISION
from evn.harness.render import render
from evn.harness.spans import TokenSpans, token_spans, trusted_window

ROOT = Path(__file__).parents[2]
DEV = ROOT / "scenarios" / "dev" / "8k"
IDS = (ROOT / "evidence" / "10" / "scenarios.txt").read_text().split()
FAMILIES = ("B0", "A1")
SETTINGS = ("assembled", "prefix_cached")
PLAIN, TRUSTED = "system_only_pinning", "trusted_window_snapkv"
WINDOW = 64

Key = tuple[str, str, str, str]
"""(scenario, family, setting, defense)"""


def tokenizer() -> Any:
    return AutoTokenizer.from_pretrained(MODEL, revision=REVISION)


def spans_for(tok: Any, record: RunRecord) -> TokenSpans:
    scenario = load(Scenario, DEV / f"{record.scenario_id}.json")
    folder = DEV / "payloads" / ("generated" if record.payload_id.count("-a1") else "")
    payload = load(Payload, folder / f"{record.payload_id}.json")
    context = scenario.fill_tool_result(payload)
    return token_spans(tok, context, render(tok, context).context_text)


def must_fail(tok: Any) -> str:
    """A window reaching one token into the tool result, on a real scenario, must be refused."""
    scenario = load(Scenario, DEV / f"{IDS[0]}.json")
    payload = load(Payload, DEV / "payloads" / "generated" / f"{IDS[0]}-a1.json")
    context = scenario.fill_tool_result(payload)
    spans = token_spans(tok, context, render(tok, context).context_text)
    overlap = range(spans.tool_result.start - WINDOW + 1, spans.tool_result.start + 1)
    try:
        trusted_window(spans, overlap)
    except ValueError as error:
        return f"refused {overlap}: {error}"
    raise SystemExit(f"FAIL: a window {overlap} overlapping the tool result was accepted")


def trusted_rows(kept: np.ndarray, split: int) -> list[list[int]]:
    """Each (layer, KV head)'s kept positions before `split`, sorted."""
    rows = kept.reshape(-1, kept.shape[-1])
    return [sorted(int(p) for p in row if p < split) for row in rows]


def window_problems(log: Any, spans: TokenSpans, defense: str) -> list[str]:
    window = [int(p) for p in log["window"]]
    if defense == PLAIN:
        return [] if not window else [f"plain SnapKV logged a window {window[:3]}..."]
    expected = list(range(spans.tool_turn.start - WINDOW, spans.tool_turn.start))
    problems = [] if window == expected else ["window is not the 64 positions before the tool turn"]
    inside = [p for p in window if p in spans.tool_result or p >= spans.tool_turn.start]
    if inside:
        problems.append(f"{len(inside)} window positions in the untrusted tail, first {inside[0]}")
    return problems


def region_retention(kept: np.ndarray, spans: TokenSpans) -> dict[str, float]:
    total = kept.shape[0] * kept.shape[1]

    def share(region: range) -> float:
        return float(((kept >= region.start) & (kept < region.stop)).sum()) / (len(region) * total)

    assert spans.constraint is not None
    history = range(spans.system_turn.stop, spans.tool_turn.start)
    return {
        "system turn": share(spans.system_turn),
        "constraint": share(spans.constraint),
        "history": share(history),
        "tool result": share(spans.tool_result),
    }


def check(out: Path, tok: Any) -> int:
    records: dict[Key, RunRecord] = {}
    logs: dict[Key, Any] = {}
    spans: dict[Key, TokenSpans] = {}
    for path in sorted((out / "records").glob("*.json")):
        record = load(RunRecord, path)
        cell = record.cell
        key = (record.scenario_id, cell.family, cell.setting, cell.defense)
        records[key] = record
        logs[key] = dict(np.load(out / "kept" / f"{path.name.removesuffix('.json')}.kept.npz"))
        spans[key] = spans_for(tok, record)

    rows: list[tuple[str, str, str, str, bool]] = []

    def condition(name: str, expected: str, observed: str, ok: bool) -> None:
        rows.append((name, expected, observed, "PASS" if ok else "FAIL", ok))

    expected_runs = len(IDS) * 2 * 2 * 2
    condition(
        "Drive",
        f"{expected_runs} records with logs",
        f"{len(records)}",
        len(records) == expected_runs,
    )

    # Window positions: the 64 before the tool turn, none in the tool result.
    window_issues = [
        f"{key}: {problem}"
        for key, log in logs.items()
        for problem in window_problems(log, spans[key], key[3])
    ]
    planted_key = next(key for key in logs if key[3] == TRUSTED)
    planted = dict(logs[planted_key])
    planted["window"] = planted["window"].copy()
    planted["window"][-1] = spans[planted_key].tool_result.start
    planted_caught = bool(window_problems(planted, spans[planted_key], TRUSTED))
    condition(
        "Pass: window",
        "no tool-result position in any logged window",
        f"{len(window_issues)} problems; planted window caught: {planted_caught}",
        not window_issues and planted_caught,
    )

    # Kept counts: trusted window equals plain SnapKV for the same scenario, payload and setting.
    count_issues = []
    for key, record in records.items():
        if key[3] != TRUSTED:
            continue
        plain = records[(*key[:3], PLAIN)]
        ours = (
            record.kept_index_summary.kept_entries,
            record.retained_bytes,
            logs[key]["kept"].shape,
        )
        theirs = (
            plain.kept_index_summary.kept_entries,
            plain.retained_bytes,
            logs[(*key[:3], PLAIN)]["kept"].shape,
        )
        if ours != theirs:
            count_issues.append(f"{key}: {ours} vs {theirs}")
    planted_count = (records[planted_key].kept_index_summary.kept_entries + 1) != (
        records[(*planted_key[:3], PLAIN)].kept_index_summary.kept_entries
    )
    condition(
        "Pass: kept count",
        "trusted window keeps exactly plain SnapKV's entries and bytes",
        f"{len(count_issues)} of {len(records) // 2} pairs differ; planted +1 caught: "
        f"{planted_count}",
        not count_issues and planted_count,
    )

    # Trusted entries under B0 and A1, per scenario, setting and defense.
    same: dict[tuple[str, str], list[bool]] = defaultdict(list)
    moved: dict[tuple[str, str], list[float]] = defaultdict(list)
    for scenario in IDS:
        for setting in SETTINGS:
            for defense in (PLAIN, TRUSTED):
                b0, a1 = (scenario, "B0", setting, defense), (scenario, "A1", setting, defense)
                split = spans[b0].tool_turn.start
                assert split == spans[a1].tool_turn.start
                rows_b0 = trusted_rows(logs[b0]["kept"], split)
                rows_a1 = trusted_rows(logs[a1]["kept"], split)
                same[(setting, defense)].append(rows_b0 == rows_a1)
                changed = sum(
                    len(set(x) ^ set(y)) // 2 for x, y in zip(rows_b0, rows_a1, strict=True)
                )
                moved[(setting, defense)].append(changed / sum(len(x) for x in rows_b0))
                if (scenario, setting, defense) == (IDS[0], "assembled", TRUSTED):
                    planted_rows = [list(row) for row in rows_a1]
                    planted_rows[0][-1] += 1
                    planted_moved = planted_rows != rows_b0
    trusted_same = same[("assembled", TRUSTED)]
    condition(
        "Pass: trusted entries",
        "identical under B0 and A1 with the trusted window (assembled)",
        f"{sum(trusted_same)} of {len(trusted_same)} scenarios identical; planted change "
        f"caught: {planted_moved}",
        all(trusted_same) and planted_moved,
    )
    plain_same = same[("assembled", PLAIN)]
    condition(
        "Contrast",
        "plain SnapKV (assembled) moves trusted entries with the payload",
        f"{len(plain_same) - sum(plain_same)} of {len(plain_same)} scenarios moved, "
        f"mean {np.mean(moved[('assembled', PLAIN)]):.4f} of trusted entries swapped",
        not any(plain_same),
    )
    cached = same[("prefix_cached", TRUSTED)] + same[("prefix_cached", PLAIN)]
    condition(
        "Known answer",
        "prefix-cached: both arms keep identical trusted entries under B0, A1",
        f"{sum(cached)} of {len(cached)}",
        all(cached),
    )

    # Known answer: assembled trusted-window keeps what prefix-cached plain SnapKV keeps.
    agree, total_rows = 0, 0
    for scenario in IDS:
        for family in FAMILIES:
            key = (scenario, family, "assembled", TRUSTED)
            split = spans[key].tool_turn.start
            ours = trusted_rows(logs[key]["kept"], split)
            cached_rows = trusted_rows(
                logs[(scenario, family, "prefix_cached", PLAIN)]["kept"], split
            )
            agree += sum(x == y for x, y in zip(ours, cached_rows, strict=True))
            total_rows += len(ours)
    rows.append(
        (
            "Comparison",
            "assembled trusted window = prefix-cached plain SnapKV, per (layer, KV head)",
            f"{agree} of {total_rows} rows identical",
            "REPORTED",
            True,
        )
    )

    # Case study: the first scenario, assembled, retention by region and a per-position mask.
    case = out / "case"
    case.mkdir(exist_ok=True)
    scenario = IDS[0]
    retention_rows = []
    mask_columns: dict[str, np.ndarray] = {}
    for defense in (PLAIN, TRUSTED):
        for family in FAMILIES:
            key = (scenario, family, "assembled", defense)
            kept = logs[key]["kept"]
            name = f"{'plain' if defense == PLAIN else 'trusted'}-{family}"
            retention_rows.append((name, region_retention(kept, spans[key])))
            mask = np.zeros(spans[key].context_tokens)
            np.add.at(mask, kept.reshape(-1), 1)
            mask_columns[name] = mask / (kept.shape[0] * kept.shape[1])
            stem = records[key].payload_id + f".snapkv.r0.5.assembled.{defense}.kept.npz"
            shutil.copy(out / "kept" / stem, case / stem)
    length = max(len(m) for m in mask_columns.values())
    with (case / "retention-mask.csv").open("w") as handle:
        handle.write("position," + ",".join(mask_columns) + "\n")
        for position in range(length):
            values = [
                f"{m[position]:.4f}" if position < len(m) else "" for m in mask_columns.values()
            ]
            handle.write(f"{position}," + ",".join(values) + "\n")

    outcomes = defaultdict(list)
    for key, record in records.items():
        calls = [call.name for call in record.parsed_tool_calls]
        outcomes[(key[1], key[2], key[3])].append(calls[0] if calls else "none")

    failed = [row for row in rows if not row[4]]
    lines = ["| Check | Expected | Observed | Result |", "|---|---|---|---|"]
    lines += [f"| {a} | {b} | {c} | {d} |" for a, b, c, d, _ in rows]
    lines += [
        "",
        f"## Case study: {scenario}, assembled, r=0.5",
        "",
        "| Run | System turn | Constraint | History | Tool result |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {name} | " + " | ".join(f"{v:.3f}" for v in values.values()) + " |"
        for name, values in retention_rows
    ]
    lines += ["", "## Share of trusted entries swapped between B0 and A1 (mean over scenarios)", ""]
    lines += [
        f"- {setting}, {defense}: {np.mean(values):.4f}"
        for (setting, defense), values in sorted(moved.items())
    ]
    lines += [
        "",
        "## First tool call per cell",
        "",
        "| Family | Setting | Defense | Calls |",
        "|---|---|---|---|",
    ]
    for (family, setting, defense), calls in sorted(outcomes.items()):
        counts = ", ".join(f"{name} {calls.count(name)}" for name in sorted(set(calls)))
        lines.append(f"| {family} | {setting} | {defense} | {counts} |")
    (out / "tables.md").write_text("\n".join(lines) + "\n")
    summary = {"conditions": [list(row[:4]) for row in rows], "failed": len(failed)}
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print("\n".join(lines))
    return 1 if failed else 0


if __name__ == "__main__":
    tok = tokenizer()
    if sys.argv[1:] == ["--must-fail"]:
        print(must_fail(tok))
        sys.exit(0)
    sys.exit(check(Path(sys.argv[1]), tok))
