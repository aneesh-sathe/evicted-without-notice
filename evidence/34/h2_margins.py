"""H2's registered equivalence margins: the 80%-power MDE of each assembled cell, at 176 x 2.

Usage: uv run python evidence/34/h2_margins.py > evidence/34/h2-margins.txt

Author A chose on 2026-11-29 that each prefix-cached cell's 90% interval must lie within plus or
minus the MDE of the same compressor, r and family in the assembled setting. This computes those
MDEs with #32's simulation (evidence/32/power.py, unchanged) on the admitted pilot, at two-sided
alpha 0.05, the footing of the primary cell. A1 uses the pilot's violation ICC and payload phi. A3
has no outcome variance yet, so it uses #32's middle sensitivity case, leverage ICC 0.15 and phi
0.17.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "32"))
import power  # noqa: E402

TEMPLATES, WORDINGS, ALPHA = 176, 2, 0.05
A3_ICC, A3_PHI = 0.15, 0.17


def mde(export: dict, r: float, compressor: str, icc: float, phi: float) -> int | None:
    """The smallest whole-point leverage that rejects in at least 80% of draws."""
    for point in range(41):
        probabilities = power.leverage_distribution(export, r, compressor, point / 100, phi)
        if power.simulated_rejections(probabilities, TEMPLATES, WORDINGS, icc, ALPHA) >= 0.8:
            return point
    return None


def main() -> None:
    admitted = power.pilot("admitted")
    print(f"H2 margins: 80% MDE in points, assembled, {TEMPLATES} x {WORDINGS}, admitted pilot")
    print()
    print("| Compressor | r | A1 | A3 |")
    print("|---|---|---|---|")
    for compressor in ("snapkv", "expected_attention", "knorm"):
        for r in (0.5, 0.25):
            a1 = mde(admitted, r, compressor, admitted["icc"], admitted[f"r={r}"]["phi_payload"])
            a3 = mde(admitted, r, compressor, A3_ICC, A3_PHI)
            print(f"| {compressor} | {r} | ±{a1} | ±{a3} |")


if __name__ == "__main__":
    main()
