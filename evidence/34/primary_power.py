"""80%-power MDEs for the candidate primary cells, with #32's simulation, at 120 x 2.

Usage: uv run python evidence/34/primary_power.py > evidence/34/primary-power.txt

Reuses evidence/32/power.py unchanged: the admitted pilot's rates (#31), its seed and replicates,
and the two-sided test at the gate's full alpha (0.05) or at half of it for a split gate. A1 uses
the pilot's violation ICC and payload phi; A3 uses #32's sensitivity pairs of leverage ICC and phi,
since no held-out A3 outcome variance exists. Author A chose the primary cell from this table on
2026-11-29 (ADR-0012 amendment).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "32"))
import power  # noqa: E402

TEMPLATES, WORDINGS = 120, 2
A3_SENSITIVITY = ((0.05, 0.34), (0.15, 0.17), (0.30, 0.0))


def mde(export: dict, r: float, icc: float, phi: float, alpha: float) -> int | None:
    """The smallest whole-point leverage under SnapKV that rejects in at least 80% of draws."""
    for point in range(41):
        probabilities = power.leverage_distribution(export, r, "snapkv", point / 100, phi)
        if power.simulated_rejections(probabilities, TEMPLATES, WORDINGS, icc, alpha) >= 0.8:
            return point
    return None


def main() -> None:
    admitted = power.pilot("admitted")
    print(f"80% MDE in percentage points, SnapKV, assembled, {TEMPLATES} x {WORDINGS}, admitted")
    print()
    print("| Cell | ICC | phi | alpha 0.05 | alpha 0.025 (split) |")
    print("|---|---|---|---|---|")
    for r in (0.5, 0.25):
        cases = [("A1", admitted["icc"], admitted[f"r={r}"]["phi_payload"])]
        cases += [("A3", icc, phi) for icc, phi in A3_SENSITIVITY]
        for family, icc, phi in cases:
            full, half = (mde(admitted, r, icc, phi, alpha) for alpha in (0.05, 0.025))
            print(f"| {family}, r = {r} | {icc:.3f} | {phi:.2f} | {full} | {half} |")


if __name__ == "__main__":
    main()
