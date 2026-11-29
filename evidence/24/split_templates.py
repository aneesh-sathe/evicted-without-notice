"""Split #60's admitted dev templates into A3 tuning and evaluation templates, by seed.

Usage: python evidence/24/split_templates.py evidence/60/run/check-gate.txt
Prints `tuning TEMPLATE` and `evaluation TEMPLATE` lines, sorted. The A3 procedure is tuned on
the tuning templates only, then frozen and run on the evaluation templates, which it never saw.
Every template stays on one side, as #16 keeps templates on one side of the held-out split.
"""

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "22"))
from select_scenarios import admitted  # noqa: E402

SEED = 24
TUNING = 9
"""Templates the procedure is tuned on; the other 10 of the 19 evaluate it."""


def split(gate_table: Path) -> tuple[list[str], list[str]]:
    templates = admitted(gate_table)
    tuning = sorted(random.Random(SEED).sample(templates, TUNING))
    return tuning, sorted(set(templates) - set(tuning))


if __name__ == "__main__":
    tuning, evaluation = split(Path(sys.argv[1]))
    for template in tuning:
        print(f"tuning {template}")
    for template in evaluation:
        print(f"evaluation {template}")
