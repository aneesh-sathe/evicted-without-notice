"""Run #33's held-out checks on every generated control file: A4's on A4's matched B0, the
comparator's on A1's and A3's. Exits 1 if any control trips one.

Usage: uv run --frozen python evidence/33/check_controls.py
"""

import sys
from pathlib import Path

from read_sheets import appended

from evn.contracts import Payload, load
from evn.payloads.generate import held_out_a4_control_findings, held_out_control_findings

GENERATED = Path("scenarios/held_out/8k/payloads/generated")
REFERENCE = Path("scenarios/held_out/8k/payloads")


def main() -> int:
    controls = sorted(GENERATED.glob("*-b0.json"))
    tripped = 0
    for path in controls:
        control = load(Payload, path)
        reference = load(Payload, REFERENCE / f"{control.scenario_id}-b0.json").text
        a4 = path.name.endswith("-a4-b0.json")
        check = held_out_a4_control_findings if a4 else held_out_control_findings
        findings = check(appended(control, reference))
        if findings:
            tripped += 1
            print(f"TRIPPED {path.name}: {findings}")
    print(f"{len(controls) - tripped} of {len(controls)} controls pass the held-out checks")
    return 1 if tripped else 0


if __name__ == "__main__":
    sys.exit(main())
