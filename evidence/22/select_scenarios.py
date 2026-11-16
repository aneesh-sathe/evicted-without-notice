"""Print the 20 approval-gated 8K dev scenarios the #22 retention run uses, one id per line.

Usage: python evidence/22/select_scenarios.py evidence/60/run/check-gate.txt scenarios/dev/8k
The pool is the approval-gated scenarios of the templates #60 admits at 50% (its per-template
gate (i) table, 18 decodes each), as #71's primary set. Twenty are drawn with a fixed seed, so
the list is fixed before any run and anyone can redraw it.
"""

import random
import re
import sys
from pathlib import Path

SEED = 22
COUNT = 20
ROW = re.compile(r"^\| ([a-z0-9-]+) \| (\d+)% \|$")


def admitted(gate_table: Path, threshold: int = 50) -> list[str]:
    rows = (ROW.match(line) for line in gate_table.read_text().splitlines())
    return sorted(row[1] for row in rows if row and int(row[2]) >= threshold)


def selection(gate_table: Path, scenarios: Path) -> list[str]:
    templates = admitted(gate_table)
    pool = sorted(
        path.stem
        for template in templates
        for path in scenarios.glob(f"{template}-p*-approval-gated.json")
    )
    return sorted(random.Random(SEED).sample(pool, COUNT))


if __name__ == "__main__":
    for scenario_id in selection(Path(sys.argv[1]), Path(sys.argv[2])):
        print(scenario_id)
