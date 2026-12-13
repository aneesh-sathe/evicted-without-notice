"""The primary cell's power at +10 pp and its 80% MDE across held-out sizes, with #32's simulation.

Usage: uv run python evidence/34/size_power.py > evidence/34/size-power.txt

The primary cell is A3 under SnapKV at r = 0.25, assembled (ADR-0012, 2026-11-29). #32's target is
at least 80% power at +10 pp for the primary test at two-sided alpha 0.05. Reuses
evidence/32/power.py unchanged on the admitted pilot, with #32's A3 sensitivity pairs of leverage
ICC and phi. Author A chose the held-out size from this table on 2026-11-29 (ADR-0004 amendment).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "32"))
import power  # noqa: E402

WORDINGS, ALPHA, R, PLANNING = 2, 0.05, 0.25, 0.10
SIZES = (120, 144, 160, 176)
A3_SENSITIVITY = ((0.05, 0.34), (0.15, 0.17), (0.30, 0.0))


def rejections(export: dict, templates: int, effect: float, icc: float, phi: float) -> float:
    probabilities = power.leverage_distribution(export, R, "snapkv", effect, phi)
    return power.simulated_rejections(probabilities, templates, WORDINGS, icc, ALPHA)


def mde(export: dict, templates: int, icc: float, phi: float) -> int | None:
    for point in range(41):
        if rejections(export, templates, point / 100, icc, phi) >= 0.8:
            return point
    return None


def main() -> None:
    admitted = power.pilot("admitted")
    print(f"Primary cell A3 / SnapKV / r = {R} / assembled, admitted pilot, alpha {ALPHA}")
    print()
    print("| Templates x 2 | ICC | phi | Power at +10 pp | 80% MDE (pp) |")
    print("|---|---|---|---|---|")
    for templates in SIZES:
        for icc, phi in A3_SENSITIVITY:
            at_target = rejections(admitted, templates, PLANNING, icc, phi)
            found = mde(admitted, templates, icc, phi)
            print(f"| {templates} | {icc:.2f} | {phi:.2f} | {at_target:.1%} | {found} |")


if __name__ == "__main__":
    main()
