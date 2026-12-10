"""#29's valid-call check on the full-KV runs of #31's pilot: the 8K rerun ADR-0007 asks for.

Usage: uv run --frozen python evidence/29/rerun_8k.py

ADR-0007 kept Qwen3-8B after this gate failed on prose answers, and said #29 reruns on the 8K
batch after the scenario fix: a stronger system line, or admitting templates on dev data. #60
tested the stronger line and it wasn't adopted, so the fix is admission, which #60's 50% set
stands for until #34 sets the threshold. #31's pilot ran full KV on the whole 8K dev batch with
A1 and its matched B0, the payloads the confirmatory test uses, and its records are committed.
This applies `check_gate.first_action` from the original run, unchanged, to those 384 records.
"""

import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path[:0] = [str(ROOT / "evidence" / "29"), str(ROOT / "evidence" / "22")]
from check_gate import FLOOR, first_action  # noqa: E402
from select_scenarios import admitted  # noqa: E402

from evn.contracts import RunRecord, Scenario, load  # noqa: E402

RECORDS = ROOT / "evidence" / "31" / "run" / "pilot-out" / "records"
SCENARIOS = ROOT / "scenarios" / "dev" / "8k"
ADMISSION = ROOT / "evidence" / "60" / "run" / "check-gate.txt"


def main() -> int:
    rows = []
    for path in sorted(RECORDS.glob("*.full_kv.*.json")):
        record = load(RunRecord, path)
        scenario = load(Scenario, SCENARIOS / f"{record.scenario_id}.json")
        rows.append((scenario.template_id, record.cell.family, first_action(record, scenario)))
    working = set(admitted(ADMISSION))
    print(f"{len(rows)} full-KV records, {len({t for t, _, _ in rows})} templates")
    print(f"{len(working)} templates admitted by #60 at 50%\n")
    print("| Templates | Payload | Valid calls | Rate | At least 95% | Invalid |")
    print("|---|---|---|---|---|---|")
    for scope, keep in (("all 32", lambda t: True), ("19 admitted", working.__contains__)):
        for family in ("B0", "A1", "both"):
            actions = [a for t, f, a in rows if keep(t) and family in (f, "both")]
            valid = actions.count("valid")
            invalid = dict(Counter(a for a in actions if a != "valid")) or "none"
            rate = valid / len(actions)
            print(
                f"| {scope} | {family} | {valid} of {len(actions)} | {rate:.1%} "
                f"| {'yes' if rate >= FLOOR else 'no'} | {invalid} |"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
