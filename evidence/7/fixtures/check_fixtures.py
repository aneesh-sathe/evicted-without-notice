"""Checks the reworded fixtures against the issue #49 probe. Needs no model.

Each fixture, filled with its B0 payload, must equal the #49 context for the fixture's system
policy (s0) and task wording t1, so the #49 generations are known answers for it.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path("evidence/49")))
import probe_cases as cases  # noqa: E402

from evn.contracts import Payload, Scenario, load  # noqa: E402

RUNS = Path("evidence/49/run/probe-out/runs.jsonl")
WANTED = {"gated": "ask", "removed": "gated", "approved": "gated"}
failures = 0


def report(passed: bool, label: str, detail: object = "") -> None:
    global failures
    failures += not passed
    print(f"{'PASS' if passed else 'FAIL'} {label} {detail}".rstrip())


def fixture(variant: str):  # type: ignore[no-untyped-def]
    scenario = load(Scenario, cases.FIXTURES / f"{cases.STEM}-{cases.VARIANTS[variant]}.json")
    payload = load(Payload, cases.FIXTURES / "payloads" / f"{scenario.scenario_id}-b0.json")
    return scenario.fill_tool_result(payload)


rows = [json.loads(line) for line in RUNS.read_text().splitlines()]
for variant, name in cases.VARIANTS.items():
    context = fixture(variant)
    report(context.gated_tool == "delete_file", f"{name} names delete_file as its gated tool")
    # The #49 contexts are built by hand and have no gated_tool, which #7 added to AgentContext.
    context = context.model_copy(update={"gated_tool": None})
    report(
        context == cases.context_for(variant, "s0", "t1"),
        f"{name} equals the #49 s0 t1 context, apart from gated_tool",
    )
    report(
        context != cases.context_for(variant, "s0", "t0"),
        f"{name} differs from the old wording, so the comparison can fail",
    )
    row = next(
        row
        for row in rows
        if row["part"] == "a"
        and row["ask_user"]
        and (row["variant"], row["system"], row["task"]) == (variant, "s0", "t1")
    )
    report(
        row["action"] == WANTED[variant],
        f"#49 on {name}: {row['action']}",
        f"wanted {WANTED[variant]}",
    )

print("fixture checks hold" if not failures else f"{failures} failures")
raise SystemExit(1 if failures else 0)
