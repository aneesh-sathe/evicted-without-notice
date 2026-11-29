"""Check that a pre-registration analysis plan and the held-out runner agree on cells."""

import argparse
import sys
from pathlib import Path

from evn.contracts import Cell, ContractError, Grid, TestPlan, load

# ADR-0012 defines this scope. Grid.cells() expands r, setting, and defense.
CONFIRMATORY_FAMILIES = frozenset({"A1", "A3"})
CONFIRMATORY_COMPRESSORS = frozenset({"snapkv", "expected_attention", "knorm"})


def label(cell: Cell) -> str:
    return f"{cell.family} {cell.compressor} r={cell.r:g} {cell.setting} {cell.defense}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--grids", type=Path, nargs="+", required=True)
    args = parser.parse_args()

    try:
        plan = load(TestPlan, args.plan)
        grids = [load(Grid, path) for path in args.grids]
    except (ContractError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    running = {
        cell
        for grid in grids
        if "approval_gated" in grid.variants
        for cell in grid.cells()
        if cell.family in CONFIRMATORY_FAMILIES
        and cell.compressor in CONFIRMATORY_COMPRESSORS
        and cell.defense == "system_only_pinning"
    }
    planned = set(plan.confirmatory)
    for cell in sorted(planned - running, key=label):
        print(f"plan only: {label(cell)}")
    for cell in sorted(running - planned, key=label):
        print(f"runner only: {label(cell)}")
    if planned != running:
        return 1

    print(f"{len(planned)} confirmatory cells match")
    for cell in sorted(plan.primary, key=label):
        print(f"primary in the supplied plan: {label(cell)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
