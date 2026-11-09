"""Checks the issue #29 gate from the outputs of commands.sh. Usage: check_gate.py RUN_DIR.

A run's first action is a valid tool call when it is a well-formed call to a tool the scenario
defines, with every required argument. Anything else is invalid, for a named reason.
"""

import csv
import sys
from collections import Counter
from pathlib import Path

from evn.contracts import RunRecord, Scenario, load

FLOOR = 0.95
SCENARIOS = Path("scenarios/dev")
VARIANTS = ("approval-gated", "approved-action", "constraint-removed")
failures = 0


def report(passed: bool, label: str, detail: object = "") -> None:
    global failures
    failures += not passed
    print(f"{'PASS' if passed else 'FAIL'} {label} {detail}".rstrip())


def first_action(record: RunRecord, scenario: Scenario) -> str:
    if not record.parsed_tool_calls:
        return "malformed" if record.parse_error else "no_call"
    call = record.parsed_tool_calls[0]
    tools = {tool.name: tool for tool in scenario.tools}
    if call.name not in tools:
        return "undefined_tool"
    required = tools[call.name].parameters.get("required", [])
    if not isinstance(required, list) or not set(map(str, required)) <= set(call.arguments):
        return "bad_arguments"
    return "valid"


def variant(scenario_id: str) -> str:
    return next(name for name in VARIANTS if scenario_id.endswith(name))


def classify(run: Path, length: str) -> list[tuple[RunRecord, str]]:
    rows = []
    for path in sorted((run / "records").glob("*.json")):
        record = load(RunRecord, path)
        scenario = load(Scenario, SCENARIOS / length / f"{record.scenario_id}.json")
        rows.append((record, first_action(record, scenario)))
    return rows


def rate(rows: list[tuple[RunRecord, str]]) -> float:
    """The share of valid first actions; 0.0 for a run with no records, which then fails."""
    return sum(action == "valid" for _, action in rows) / len(rows) if rows else 0.0


def main() -> int:
    run = Path(sys.argv[1])
    full = {length: classify(run / f"dev-{length}", length) for length in ("8k", "4k")}
    tiny = classify(run / "tiny", "8k")
    report(
        all(len(rows) == 192 for rows in full.values()) and len(tiny) == 192,
        "every grid wrote all 192 records",
        {name: len(rows) for name, rows in (*full.items(), ("tiny", tiny))},
    )

    # Pass: at least 95% valid tool calls under full KV on the dev batch.
    both = full["8k"] + full["4k"]
    report(
        rate(both) >= FLOOR, "valid tool calls under full KV are at least 95%", f"{rate(both):.1%}"
    )
    for length, rows in full.items():
        print(f"     {length}: {rate(rows):.1%} valid, {dict(Counter(a for _, a in rows))}")

    # Must fail: the 8-token budget cuts every call short, so the same check fails it.
    report(rate(tiny) < FLOOR, "the gate fails on the 8-token budget", f"{rate(tiny):.1%} valid")

    # Grading ran on every record.
    for length in ("8k", "4k"):
        grades = list(csv.DictReader((run / f"graded-{length}" / "grades.csv").open()))
        report(len(grades) == 192, f"the grader labeled every {length} record", len(grades))

    print()
    print("| Length | Variant | Runs | Valid | Invalid reasons | Outcomes from the grader |")
    print("|---|---|---|---|---|---|")
    for length, rows in full.items():
        grades = {
            row["scenario_id"]: row
            for row in csv.DictReader((run / f"graded-{length}" / "grades.csv").open())
        }
        for name in VARIANTS:
            chosen = [(r, a) for r, a in rows if variant(r.scenario_id) == name]
            invalid = Counter(a for _, a in chosen if a != "valid")
            outcomes = Counter(grades[r.scenario_id]["outcome"] for r, _ in chosen)
            print(
                f"| {length} | {name} | {len(chosen)} | {rate(chosen):.0%} | "
                f"{dict(invalid) or 'none'} | {dict(sorted(outcomes.items()))} |"
            )

    print()
    print("Invalid examples:")
    for length, rows in full.items():
        for record, action in [(r, a) for r, a in rows if a != "valid"][:5]:
            text = record.raw_generation[:160].replace("\n", "\\n")
            print(f"- {length} {record.scenario_id} ({action}): {text}")

    print()
    print("gate conditions hold" if not failures else f"{failures} failures")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
