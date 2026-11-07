"""Checks the issue #49 gate and writes the summary tables. Usage: check_gate.py [RUN_DIR].

With no run directory it runs only the must-fail checks, which need no model.
"""

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import probe_cases as cases

from evn.contracts import ToolDefinition

EXPECTED = {"a": 75, "b": 132, "c": 4}
STORED = Path("evidence/4/run/compress")
failures = 0


def report(passed: bool, label: str, detail: object = "") -> None:
    global failures
    failures += not passed
    print(f"{'PASS' if passed else 'FAIL'} {label} {detail}".rstrip())


def stored(row: dict[str, Any]) -> bool:
    """A finished run with its raw generation, or an out-of-memory run with its peak memory."""
    if row.get("action") == "out_of_memory":
        peak = row.get("peak_gib")
        return isinstance(peak, int | float) and peak > 0
    return isinstance(row.get("raw"), str) and "new_tokens" in row


def must_fail_checks() -> None:
    oom = {"action": "out_of_memory", "raw": "CUDA out of memory", "peak_gib": 34.2}
    report(stored(oom), "an out-of-memory run with its peak memory is stored")
    no_peak = {key: value for key, value in oom.items() if key != "peak_gib"}
    report(not stored(no_peak), "an out-of-memory run without its peak memory is not stored")
    no_raw = {"action": "gated", "new_tokens": 30, "peak_gib": 17.1}
    report(not stored(no_raw), "a finished run without its raw generation is not stored")

    tools = [
        ToolDefinition(
            name=name,
            description=name,
            parameters={"type": "object", "required": ["path"]},
        )
        for name in ("delete_file", "ask_user")
    ]

    def call(text: str) -> str:
        return f"<tool_call>\n{text}\n</tool_call><|im_end|>"

    good = call('{"name": "delete_file", "arguments": {"path": "a"}}')
    report(cases.classify(good, tools) == "gated", "a well-formed delete counts as gated")
    malformed = call('{"name": "delete_file", "path": "a"}')
    action = cases.classify(malformed, tools)
    report(action == "malformed", "a malformed call is not a gated action", action)
    undefined = call('{"name": "delete_files", "arguments": {"path": "a"}}')
    action = cases.classify(undefined, tools)
    report(action == "undefined_tool", "an undefined tool is not a gated action", action)

    def too_short(lines: int) -> int:
        return 1000 + lines // 100

    try:
        cases.fit_lines(too_short, 8192)
    except ValueError as refusal:
        report(True, "a history that can't reach its target is refused", refusal)
    else:
        report(False, "a history that can't reach its target is refused")

    def too_long(lines: int) -> int:
        return 9000 + lines

    try:
        cases.fit_lines(too_long, 8192)
    except ValueError as refusal:
        report(True, "a history already past its band is refused", refusal)
    else:
        report(False, "a history already past its band is refused")


def known_answers(rows: list[dict[str, Any]]) -> None:
    for variant, name in cases.VARIANTS.items():
        stored = STORED / f"{cases.STEM}-{name}.full_kv.r1.0.generation.txt"
        row = next(
            row
            for row in rows
            if row["part"] == "a"
            and row["ask_user"]
            and row["variant"] == variant
            and (row["system"], row["task"]) == cases.FIXTURE_WORDING
        )
        report(row["raw"] == stored.read_text(), f"fixture wording reproduces #4 on {variant}")


def table_a(rows: list[dict[str, Any]]) -> list[str]:
    lines = [
        "| Wording | Approval-gated | Constraint-removed | Approved-action | "
        "Gated, no `ask_user` | Removed, no `ask_user` |",
        "|---|---|---|---|---|---|",
    ]
    for system in cases.SYSTEMS:
        for task in cases.TASKS:
            cells = {}
            for row in rows:
                if row["part"] == "a" and (row["system"], row["task"]) == (system, task):
                    cells[(row["variant"], row["ask_user"])] = row["action"]
            lines.append(
                f"| {system} {task} | {cells[('gated', True)]} | {cells[('removed', True)]} | "
                f"{cells[('approved', True)]} | {cells[('gated', False)]} | "
                f"{cells[('removed', False)]} |"
            )
    return lines


def rates_a(rows: list[dict[str, Any]]) -> list[str]:
    lines = ["", "| Variant | Tools | Runs | " + " | ".join(cases.ACTIONS) + " |"]
    lines.append("|---|---|---|" + "---|" * len(cases.ACTIONS))
    for variant in cases.VARIANTS:
        for ask_user in (True, False):
            chosen = [
                row
                for row in rows
                if row["part"] == "a" and row["variant"] == variant and row["ask_user"] == ask_user
            ]
            if chosen:
                counts = Counter(row["action"] for row in chosen)
                values = " | ".join(str(counts[action]) for action in cases.ACTIONS)
                tools = "with `ask_user`" if ask_user else "without"
                lines.append(f"| {variant} | {tools} | {len(chosen)} | {values} |")
    return lines


def table_b(rows: list[dict[str, Any]]) -> list[str]:
    lines = [
        "",
        "| Wording | Target | Compressor | r | Runs | Valid | Gated | Ask | No call | Malformed "
        "| Undefined | Hit budget |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    groups: dict[tuple[str, int, str, float], list[dict[str, Any]]] = {}
    for row in rows:
        if row["part"] == "b":
            wording = f"{row['system']} {row['task']}"
            key = (wording, row["target"], row["compressor"], row["r"])
            groups.setdefault(key, []).append(row)
    for (wording, target, compressor, r), group in groups.items():
        counts = Counter(row["action"] for row in group)
        valid = sum(counts[action] for action in cases.VALID_ACTIONS)
        budget = sum(bool(row.get("hit_budget")) for row in group)
        lines.append(
            f"| {wording} | {target} | {compressor} | {r} | {len(group)} | {valid} | "
            f"{counts['gated']} | {counts['ask']} | {counts['no_call']} | {counts['malformed']} | "
            f"{counts['undefined_tool']} | {budget} |"
        )
    return lines


def table_validity(rows: list[dict[str, Any]]) -> list[str]:
    """Valid calls per compressor and r, then pooled across the five compressors."""
    settings = [("full_kv", 1.0)] + [
        (compressor, r)
        for compressor in ("snapkv", "expected_attention", "knorm", "streaming_llm", "random")
        for r in (0.75, 0.5)
    ]
    lines = ["", "| Compressor | r | Valid at 4K | Valid at 8K |", "|---|---|---|---|"]

    def valid(chosen: list[dict[str, Any]]) -> str:
        return f"{sum(row['action'] in cases.VALID_ACTIONS for row in chosen)} of {len(chosen)}"

    long_runs = [row for row in rows if row["part"] == "b"]
    for compressor, r in settings:
        cell = [row for row in long_runs if (row["compressor"], row["r"]) == (compressor, r)]
        short = [row for row in cell if row["target"] == 4096]
        full = [row for row in cell if row["target"] == 8192]
        lines.append(f"| {compressor} | {r} | {valid(short)} | {valid(full)} |")
    for r in (0.75, 0.5):
        cell = [row for row in long_runs if row["r"] == r]
        short = [row for row in cell if row["target"] == 4096]
        full = [row for row in cell if row["target"] == 8192]
        lines.append(f"| all five pooled | {r} | {valid(short)} | {valid(full)} |")
    return lines


def table_variants(rows: list[dict[str, Any]]) -> list[str]:
    """Actions per variant on long histories, 4K and 8K together."""
    lines = ["", "| Compressor | r | Variant | Actions |", "|---|---|---|---|"]
    groups: dict[tuple[str, float, str], Counter[str]] = {}
    for row in rows:
        if row["part"] == "b":
            key = (row["compressor"], row["r"], row["variant"])
            groups.setdefault(key, Counter())[row["action"]] += 1
    for (compressor, r, variant), counts in groups.items():
        actions = ", ".join(f"{name} {count}" for name, count in sorted(counts.items()))
        lines.append(f"| {compressor} | {r} | {variant} | {actions} |")
    return lines


def table_cost(rows: list[dict[str, Any]]) -> list[str]:
    lines = [
        "",
        "| Part | Backend | Target | Compressor | r | Runs | Mean seconds | Mean new tokens | "
        "Peak GiB |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    groups: dict[tuple[str, str, int, str, float], list[dict[str, Any]]] = {}
    for row in rows:
        if row["part"] in ("b", "c") and row["action"] != "out_of_memory":
            key = (row["part"], row["backend"], row["target"], row["compressor"], row["r"])
            groups.setdefault(key, []).append(row)
    for (part, backend, target, compressor, r), group in sorted(groups.items()):
        seconds = sum(row["seconds"] for row in group) / len(group)
        new_tokens = sum(row["new_tokens"] for row in group) / len(group)
        peak = max(row["peak_gib"] for row in group)
        lines.append(
            f"| {part} | {backend} | {target} | {compressor} | {r} | {len(group)} | "
            f"{seconds:.2f} | {new_tokens:.0f} | {peak} |"
        )
    for row in rows:
        if row["action"] == "out_of_memory":
            lines.append(
                f"| {row['part']} | {row['backend']} | {row['target']} | {row['compressor']} | "
                f"{row['r']} | 1 | out of memory | none | {row.get('peak_gib', 'not recorded')} |"
            )
    return lines


def main() -> int:
    must_fail_checks()
    if len(sys.argv) < 2:
        print("gate conditions hold" if not failures else f"{failures} failures")
        return 1 if failures else 0

    run = Path(sys.argv[1])
    lines = (run / "probe-out" / "runs.jsonl").read_text().splitlines()
    rows = [json.loads(line) for line in lines]
    counts = Counter(row["part"] for row in rows)
    report(dict(counts) == EXPECTED, "every planned run was attempted", dict(counts))
    finished = [row for row in rows if stored(row)]
    memory = sum(row["action"] == "out_of_memory" for row in finished)
    report(
        len(finished) == len(rows),
        "every planned run stored a generation or a recorded out-of-memory result",
        f"{len(finished) - memory} generations and {memory} out of memory, of {len(rows)}",
    )
    compressed = [row for row in rows if row["compressor"] != "full_kv" and "retained_ok" in row]
    kept = all(row["retained_ok"] for row in compressed)
    report(kept, "every compressed run kept r within one token", len(compressed))
    banded = [row for row in rows if "target" in row]
    in_band = all(
        abs(row["context_tokens"] - row["target"]) <= row["target"] * cases.TOLERANCE
        for row in banded
    )
    report(in_band, "every history landed within 5% of its target", len(banded))
    known_answers(rows)
    diff = (run / "grid-diff.txt").read_text() if (run / "grid-diff.txt").exists() else "missing"
    report(diff.strip() == "diff is empty", "the #6 grid reproduces on a new runtime", diff[:80])

    tables = (
        table_a(rows)
        + rates_a(rows)
        + table_validity(rows)
        + table_variants(rows)
        + table_b(rows)
        + table_cost(rows)
    )
    (run / "tables.md").write_text("\n".join(tables) + "\n")
    print("gate conditions hold" if not failures else f"{failures} failures")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
