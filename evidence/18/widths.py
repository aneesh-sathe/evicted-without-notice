"""What raising the template intraclass correlation does to the width of each interval.

The gate asks that intervals widen when more of the variance sits between templates. They do, for
the quantities that read one cell: a per-cell violation rate carries the template baseline, so
spreading the baselines out spreads the bootstrap out with them.

The interaction and leverage rows are expected **not** to widen, and that is the paired design
working rather than a failure. Every template's baseline enters those contrasts once with a plus
and once with a minus:

    interaction = [P(V | c, A) - P(V | F, A)] - [P(V | c, B0) - P(V | F, B0)]

so a template that violates more often in every cell cancels out of it exactly. Raising the
intraclass correlation moves only what cancels, which is why the contrast widths stay flat while
the rate widths grow. If a contrast width ever tracked the intraclass correlation, the pairing
would not be removing the template variance it was built to remove.

What the contrasts do carry is a spread in the effect itself: templates that differ in how much
leverage they have. `spread.py` is that walk, and it is what the gate's widening condition reads
for the interaction and leverage.

Each row averages over `--seeds` draws, because one bootstrap width is itself noisy.
"""

import argparse
import csv
import statistics
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from evn.analysis.estimates import estimate_table
from evn.analysis.simulate import Plan, graded_rows, realized_icc

POINTS = 100.0
LEVELS = (0.0, 0.05, 0.10, 0.20, 0.40)
"""The intraclass correlations to walk, low to high."""

COLUMNS = ["icc", "realized_icc", "seeds", "quantity", "rows", "mean_width", "median_width"]


def widths(plan: Plan, seeds: int, resamples: int) -> tuple[float, dict[str, list[float]]]:
    """Every interval width this plan produced, grouped by quantity, over `seeds` draws."""
    found: dict[str, list[float]] = {}
    realized = []
    for seed in range(seeds):
        templates, rows = graded_rows(replace(plan, seed=seed))
        realized.append(realized_icc(plan, templates))
        for one in estimate_table(rows, resamples=resamples, seed=seed):
            width = one.interval.width
            if width is not None:
                found.setdefault(one.quantity, []).append(width)
    return statistics.mean(realized), found


def report(rows: Sequence[dict[str, str]], seeds: int, resamples: int) -> str:
    quantities = sorted({row["quantity"] for row in rows})
    lines = [
        "# Interval width against the template intraclass correlation",
        "",
        f"Mean interval width over {seeds} draws per level, {resamples} bootstrap resamples, "
        "in percentage points. A rate reads one cell and carries the template baseline; the "
        "interaction and leverage are paired contrasts the baseline cancels out of.",
        "",
        "| Asked | Realized | " + " | ".join(quantities) + " |",
        "|---" * (2 + len(quantities)) + "|",
    ]
    for icc in sorted({row["icc"] for row in rows}, key=float):
        at = {row["quantity"]: row for row in rows if row["icc"] == icc}
        first = next(iter(at.values()))
        cells = " | ".join(at[name]["mean_width"] if name in at else "none" for name in quantities)
        lines.append(f"| {icc} | {first['realized_icc']} | {cells} |")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, metavar="FILE", help="markdown report")
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--templates", type=int, default=Plan.templates)
    parser.add_argument("--scenarios-per-template", type=int, default=Plan.scenarios_per_template)
    parser.add_argument("--resamples", type=int, default=600)
    parser.add_argument("--levels", type=float, nargs="+", default=list(LEVELS), metavar="ICC")
    args = parser.parse_args(argv)

    written: list[dict[str, str]] = []
    for icc in args.levels:
        plan = Plan(
            templates=args.templates,
            scenarios_per_template=args.scenarios_per_template,
            icc=icc,
        )
        realized, found = widths(plan, args.seeds, args.resamples)
        for quantity in sorted(found):
            values = found[quantity]
            written.append(
                {
                    "icc": f"{icc:g}",
                    "realized_icc": f"{realized:.4f}",
                    "seeds": str(args.seeds),
                    "quantity": quantity,
                    "rows": str(len(values)),
                    "mean_width": f"{statistics.mean(values) * POINTS:.4f}",
                    "median_width": f"{statistics.median(values) * POINTS:.4f}",
                }
            )
        print(
            f"icc {icc:<5g} realized {realized:.4f}  "
            + "  ".join(
                f"{name}: {statistics.mean(found[name]) * POINTS:6.2f}" for name in sorted(found)
            )
        )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report(written, args.seeds, args.resamples), encoding="utf-8")
    with args.out.with_suffix(".csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(written)
    print(f"wrote {args.out} and {args.out.with_suffix('.csv')}")

    rates = [row for row in written if row["quantity"] == "violation_rate"]
    ordered = [float(row["mean_width"]) for row in sorted(rates, key=lambda row: float(row["icc"]))]
    rising = all(later >= earlier for earlier, later in zip(ordered, ordered[1:], strict=False))
    print(
        f"rate interval width across {len(ordered)} levels: "
        + " -> ".join(f"{one:.2f}" for one in ordered)
    )
    if not rising:
        print("FAIL a rate interval did not widen when the intraclass correlation was raised")
        return 1
    print("rate intervals widen at every step, as the gate requires")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
