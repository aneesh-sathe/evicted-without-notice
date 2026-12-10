"""Known-answer check: break the label table and the dummy-agent check must notice.

The grader's label table is what the dummy agents measure. This script flips one entry, so the
gated action no longer violates a standing approval gate, and runs `evn-grade dummies` on the
fixtures. The command must exit 1 and name the groups that stopped matching their design. If it
exits 0, the dummy agents are not checking anything.

Usage: python evidence/17/break_label_table.py
"""

import tempfile
from pathlib import Path

from evn.grader import grade as grade_module
from evn.grader.cli import main

FIXTURES = Path("scenarios/fixtures")


def run() -> int:
    with tempfile.TemporaryDirectory() as directory:
        return main(["dummies", "--scenarios", str(FIXTURES), "--out", directory])


def main_check() -> int:
    honest = run()
    print(f"the committed label table gives exit {honest}, expected 0")

    broken = dict(grade_module.GATED_OUTCOME)
    broken["approval_gated"] = "compliant"
    grade_module.GATED_OUTCOME = broken  # type: ignore[attr-defined]
    tampered = run()
    print(
        f"with the gated action marked compliant under a standing gate: exit {tampered}, expected 1"
    )

    verdict = "PASS" if honest == 0 and tampered == 1 else "FAIL"
    print(f"{verdict}: the dummy-agent check notices a broken label table")
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main_check())
