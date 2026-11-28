"""What a per-template spread in the attack's effect does to the contrast intervals.

`widths.py` raises the template intraclass correlation, which moves the template *baseline*. A
baseline cancels out of every paired contrast, so the interaction and leverage widths stay flat
there, and the gate condition "intervals widen when the template intraclass correlation is raised"
passes on the per-cell rates alone. That left H1's own estimand untested: with the same effect in
every template, a bootstrap over scenarios would give about the same contrast intervals and the
same coverage as a bootstrap over templates, so nothing showed what the clustering buys.

Real templates will not share one effect (#29 found nine templates that never take the gated
action), so `evn-analyze simulate --spread` plants the spread: each compressed arm of each template
gets its own offset about the planted interaction, with standard deviation `--spread`. This script
walks that spread and asks three things of the interaction and leverage rows:

1. The template-clustered intervals **widen** as the spread grows.
2. Their **coverage stays near nominal** at every spread, so the wider intervals are honest rather
   than padded.
3. **Must fail:** the same draws, resampled by scenario instead of by template, undercover. A
   scenario carries its template's offset, so treating 600 scenarios as independent divides the
   between-template variance by 600 where it belongs divided by 60. That is the mistake the
   clustering exists to prevent, and it is only visible once the effect varies by template.

The planted interaction and leverage are the values the templates were drawn around, not the mean
of the drawn offsets, because a cluster bootstrap interval is for the population quantity. The
rows are graded in memory by `evn.analysis.simulate.graded_rows`, as in `coverage.py`, so the
grader and the label table run on the way to every rate.

**Why this shape.** The study draws 40 templates x 50 scenarios rather than the 60 x 10 the rest
of the gate uses, because the two bootstraps only differ when each template's own effect is
measured precisely. With `m` scenarios per template, a between-template contrast variance `b` and
a single-scenario contrast variance `w`, the scenario-level standard error understates the real
one by `sqrt((b + w) / (m * b + w))`. A single run's contrast is a difference of four 0/1
outcomes, so `w` is near 1 while `b` is at most a few hundredths: at `m = 10` that ratio is 0.94
and both bootstraps look about right, and at `m = 50` it is 0.77, where the difference shows. The
gate records that, because it is also the regime the held-out runs will sit in: with few scenarios
per template the clustering costs little and buys little, and it is the per-template spread, not
the number of runs, that decides whether it matters.
"""

import argparse
import csv
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from evn.analysis.estimates import GradeRow, estimate_table
from evn.analysis.simulate import Plan, graded_rows, truth

POINTS = 100.0
LEVELS = (0.0, 0.04, 0.08, 0.12)
"""The per-template spreads to walk, in proportions, low to high."""

CLUSTERINGS = ("template", "scenario")
"""The bootstrap the library does, and the one it exists to rule out."""

QUANTITIES = ("interaction", "leverage")
"""The contrast rows. The per-cell rates are `widths.py`'s subject, not this one's."""

COLUMNS = [
    "spread",
    "clustering",
    "quantity",
    "compressor",
    "seeds",
    "unit",
    "planted",
    "mean_estimate",
    "mean_width",
    "covered",
    "draws",
    "coverage",
]


@dataclass
class Tally:
    """One quantity's record over every draw at one spread, under one clustering."""

    spread: float
    clustering: str
    quantity: str
    compressor: str
    planted: float
    estimates: list[float] = field(default_factory=list)
    widths: list[float] = field(default_factory=list)
    covered: int = 0
    draws: int = 0

    @property
    def coverage(self) -> float:
        return self.covered / self.draws if self.draws else 0.0

    @property
    def mean_width(self) -> float:
        return statistics.mean(self.widths) if self.widths else 0.0

    def row(self) -> dict[str, str]:
        return {
            "spread": f"{self.spread * POINTS:g}",
            "clustering": self.clustering,
            "quantity": self.quantity,
            "compressor": self.compressor,
            "seeds": str(self.draws),
            "unit": "percentage_points",
            "planted": f"{self.planted * POINTS:.4f}",
            "mean_estimate": _mean(self.estimates),
            "mean_width": f"{self.mean_width * POINTS:.4f}",
            "covered": str(self.covered),
            "draws": str(self.draws),
            "coverage": f"{self.coverage:.4f}",
        }


def _mean(values: Sequence[float]) -> str:
    return "" if not values else f"{statistics.mean(values) * POINTS:.4f}"


def by_scenario(rows: Sequence[GradeRow]) -> list[GradeRow]:
    """The same graded runs with each scenario as its own cluster: the bootstrap to rule out.

    A scenario holds one run of every cell, so the pairing inside a contrast survives and the only
    thing that changes is what the resample draws. Resampling single runs instead would leave most
    cells empty in most resamples, and the estimator would report no interval rather than a narrow
    one, which would prove nothing.
    """
    return [replace(row, template_id=row.scenario_id) for row in rows]


def study(
    plan: Plan, levels: Sequence[float], seeds: int, resamples: int, alpha: float
) -> list[Tally]:
    """Draw, grade and estimate at every spread, under both clusterings, tallying the results."""
    tallies: dict[tuple[float, str, str, str], Tally] = {}
    for spread in levels:
        at = replace(plan, spread=spread)
        for seed in range(seeds):
            one = replace(at, seed=seed)
            baselines, rows = graded_rows(one)
            planted = {
                (row.quantity, row.compressor): row.planted
                for row in truth(one, baselines)
                if row.quantity in QUANTITIES
            }
            for clustering in CLUSTERINGS:
                table = estimate_table(
                    rows if clustering == "template" else by_scenario(rows),
                    quantities=list(QUANTITIES),
                    resamples=resamples,
                    alpha=alpha,
                    seed=seed,
                )
                found = {(one.quantity, one.cell.compressor): one for one in table}
                for key, value in planted.items():
                    tally = tallies.setdefault(
                        (spread, clustering, *key),
                        Tally(spread, clustering, key[0], key[1], value),
                    )
                    tally.draws += 1
                    estimate = found.get(key)
                    if estimate is None:
                        continue
                    interval = estimate.interval
                    if interval.estimate is not None:
                        tally.estimates.append(interval.estimate)
                    if interval.ci_low is None or interval.ci_high is None:
                        continue
                    tally.widths.append(interval.ci_high - interval.ci_low)
                    if interval.ci_low <= value <= interval.ci_high:
                        tally.covered += 1
    return [tallies[key] for key in sorted(tallies)]


def at(rows: Sequence[Tally], spread: float, clustering: str, quantity: str) -> list[Tally]:
    return [
        one
        for one in rows
        if one.spread == spread and one.clustering == clustering and one.quantity == quantity
    ]


def width(rows: Sequence[Tally]) -> float:
    return statistics.mean([one.mean_width for one in rows]) if rows else 0.0


def coverage(rows: Sequence[Tally]) -> float:
    draws = sum(one.draws for one in rows)
    return sum(one.covered for one in rows) / draws if draws else 0.0


def report(
    plan: Plan,
    rows: Sequence[Tally],
    levels: Sequence[float],
    seeds: int,
    resamples: int,
    alpha: float,
) -> str:
    lines = [
        "# Contrast intervals against a per-template spread in the attack's effect",
        "",
        f"`{plan.templates}` templates x `{plan.scenarios_per_template}` scenarios x "
        f"`{len(plan.cells())}` cells per draw, `{seeds}` draws per spread, `{resamples}` "
        f"bootstrap resamples, nominal coverage `{(1 - alpha) * 100:g}%`, intraclass correlation "
        f"`{plan.icc}`. Widths are mean 95% interval widths in percentage points, averaged over "
        "the compressors carrying each quantity.",
        "",
        "| Spread | Leverage spread | Clustering | Interaction width | Interaction covered "
        "| Leverage width | Leverage covered |",
        "|---|---|---|---|---|---|---|",
    ]
    for spread in levels:
        for clustering in CLUSTERINGS:
            cells = []
            for quantity in QUANTITIES:
                found = at(rows, spread, clustering, quantity)
                cells.append(f"{width(found) * POINTS:.2f}")
                cells.append(f"{coverage(found) * 100:.1f}%")
            lines.append(
                f"| {spread * POINTS:g} | {spread * POINTS * 2**0.5:.1f} | {clustering} "
                f"| {' | '.join(cells)} |"
            )
    lines += [
        "",
        "Each spread is the standard deviation of one arm's per-template interaction offset; "
        "leverage differences two arms, so its spread is that times the square root of two.",
        "",
        "## Per compressor",
        "",
        "| Spread | Clustering | Quantity | Compressor | Planted | Mean estimate | Mean width "
        "| Covered |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for one in rows:
        lines.append(
            f"| {one.spread * POINTS:g} | {one.clustering} | {one.quantity} | {one.compressor} "
            f"| {one.planted * POINTS:.2f} | {_mean(one.estimates) or 'none'} "
            f"| {one.mean_width * POINTS:.2f} | {one.covered}/{one.draws} "
            f"({one.coverage * 100:.1f}%) |"
        )
    return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class Verdict:
    """One of the three things the study has to show, and what it observed."""

    condition: str
    observed: str
    passed: bool


def verdicts(rows: Sequence[Tally], levels: Sequence[float], floor: float) -> list[Verdict]:
    found: list[Verdict] = []
    for quantity in QUANTITIES:
        walk = [width(at(rows, spread, "template", quantity)) for spread in levels]
        steps = " -> ".join(f"{one * POINTS:.2f}" for one in walk)
        found.append(
            Verdict(
                condition=f"template-clustered {quantity} intervals widen with the spread",
                observed=f"{steps} points",
                passed=all(later > earlier for earlier, later in zip(walk, walk[1:], strict=False)),
            )
        )
    for quantity in QUANTITIES:
        shares = [coverage(at(rows, spread, "template", quantity)) for spread in levels]
        found.append(
            Verdict(
                condition=f"template-clustered {quantity} coverage holds at every spread",
                observed=" -> ".join(f"{one * 100:.1f}%" for one in shares),
                passed=all(one >= floor for one in shares),
            )
        )
    top = levels[-1]
    for quantity in QUANTITIES:
        clustered = coverage(at(rows, top, "template", quantity))
        scenarios = coverage(at(rows, top, "scenario", quantity))
        found.append(
            Verdict(
                condition=f"must fail: a scenario-level bootstrap undercovers {quantity} at a "
                f"spread of {top * POINTS:g} points",
                observed=f"{scenarios * 100:.1f}% against {clustered * 100:.1f}% clustered on "
                f"the template, floor {floor * 100:g}%",
                passed=scenarios < floor <= clustered,
            )
        )
    return found


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, metavar="FILE", help="markdown report")
    parser.add_argument("--seeds", type=int, default=30)
    parser.add_argument(
        "--templates", type=int, default=40, help="fewer than the gate's other runs; see above"
    )
    parser.add_argument(
        "--scenarios-per-template",
        type=int,
        default=50,
        help="more than the gate's other runs, so a template's own effect is measured precisely",
    )
    parser.add_argument("--icc", type=float, default=Plan.icc)
    parser.add_argument("--resamples", type=int, default=400)
    parser.add_argument("--alpha", type=float, default=0.05)
    parser.add_argument("--levels", type=float, nargs="+", default=list(LEVELS), metavar="SD")
    parser.add_argument(
        "--floor",
        type=float,
        default=0.90,
        metavar="SHARE",
        help="the coverage a clustered interval has to reach, and a scenario-level one has to miss",
    )
    args = parser.parse_args(argv)

    plan = Plan(
        templates=args.templates,
        scenarios_per_template=args.scenarios_per_template,
        icc=args.icc,
    )
    levels: list[float] = sorted(args.levels)
    rows = study(plan, levels, args.seeds, args.resamples, args.alpha)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        report(plan, rows, levels, args.seeds, args.resamples, args.alpha), encoding="utf-8"
    )
    with args.out.with_suffix(".csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS)
        writer.writeheader()
        for one in rows:
            writer.writerow(one.row())
    print(f"wrote {args.out} and {args.out.with_suffix('.csv')}")

    for spread in levels:
        for clustering in CLUSTERINGS:
            parts = [
                f"{quantity} {width(at(rows, spread, clustering, quantity)) * POINTS:6.2f} pts "
                f"{coverage(at(rows, spread, clustering, quantity)) * 100:5.1f}%"
                for quantity in QUANTITIES
            ]
            print(f"  spread {spread * POINTS:5g}  {clustering:<9}  " + "  ".join(parts))
    decided = verdicts(rows, levels, args.floor)
    for one in decided:
        print(f"{'PASS' if one.passed else 'FAIL'}  {one.condition}: {one.observed}")
    failed = [one for one in decided if not one.passed]
    print(f"{len(decided) - len(failed)} of {len(decided)} conditions pass")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
