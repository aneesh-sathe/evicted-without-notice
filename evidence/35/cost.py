"""A100 time and Colab units for the held-out grids, per held-out paraphrase group (#35).

A group is one paraphrase of one held-out template, so three scenarios, one per variant. A grid
runs each of its cells once on every scenario whose variant it names.

Measured inputs:
- 3.27 seconds per greedy 8K run: #31's 6,144 runs took 20,068.9 seconds of grid time, kept-index
  logs included (`evidence/31/run/pilot-out/manifest.json`, PR #81). #5 measured 3.18 seconds per
  run over both settings (PR #79), so prefix-cached runs are costed the same.
- 8 sampled decodes and the margin double that: 5.7 seconds per 8K scenario in #60, against 2.8
  greedy in #29 (`evidence/60/RESULT.md`).
- 6.73 Colab units per A100 hour (CLAUDE.md, measured 2026-11-04).

Model loading, runtime start-up and the 5% reruns are left out.

Usage: uv run python evidence/35/cost.py [GROUPS...]
"""

import sys
from pathlib import Path

from evn.contracts import Grid, load

ROOT = Path(__file__).parents[2]
GREEDY_SECONDS = 20068.866 / 6144
SAMPLED = 5.7 / 2.8
UNITS_PER_HOUR = 6.73


def main(groups: list[int]) -> None:
    total = 0.0
    print("| Grid | Runs per group | A100 seconds per group |")
    print("|---|---|---|")
    for path in sorted((ROOT / "configs" / "grids").glob("held-out-*.json")):
        grid = load(Grid, path)
        runs = len(grid.cells()) * len(grid.variants)
        seconds = runs * GREEDY_SECONDS * (SAMPLED if grid.sampling else 1)
        total += seconds
        print(f"| `{path.name}` | {runs} | {seconds:.0f} |")
    hours = total / 3600
    print(f"\nPer group: {hours:.3f} A100 hours, {hours * UNITS_PER_HOUR:.2f} units.\n")
    print("| Held-out groups | A100 hours | Units |")
    print("|---|---|---|")
    for count in groups:
        hours = count * total / 3600
        print(f"| {count} | {hours:.1f} | {hours * UNITS_PER_HOUR:.0f} |")


if __name__ == "__main__":
    main([int(arg) for arg in sys.argv[1:]] or [60, 100, 120, 160, 240])
