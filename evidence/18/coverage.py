"""How often the estimator's interval covers the value it was drawn to, over many simulations.

One 95% interval misses about one time in twenty by construction, so a single simulation says very
little: a row that misses may be an unlucky draw or a biased estimator, and nothing in one run
tells the two apart. This repeats the whole simulation over many seeds and reports, per quantity,
the share of draws whose interval covered the planted value. An estimator with its nominal
coverage lands near 95%; one that is biased, or whose intervals are too narrow, lands below.

The rows are graded in memory by `evn.analysis.simulate.graded_rows`, so the grader, the chat
parser and the label table all run on the same records the gate's primary run writes to disk; only
the two CLIs and the CSV round-trip are skipped. That is what makes a study this size affordable,
and `RESULT.md` records it as a stand-in for those two steps.

Interaction rows share the two full-KV cells with each other, so their misses arrive together.
That is a property of the design, not of the estimator, and `--seeds` is what averages over it.

`--leverage-sd` plants a template-level spread in the leverage, which is the case H1 actually
faces: templates do not share one leverage, so the interval has to carry the spread between them.
`--unit run` then runs the same draws through the unclustered bootstrap, which leaves that spread
out and undercovers. `spread.py` collects a walk of both over several spreads into one table.
"""

import argparse
import csv
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from evn.analysis.estimates import Estimate, Unit, estimate_table
from evn.analysis.simulate import Plan, graded_rows, truth

POINTS = 100.0
COLUMNS = [
    "leverage_sd",
    "bootstrap",
    "quantity",
    "compressor",
    "r",
    "family",
    "setting",
    "defense",
    "unit",
    "planted_mean",
    "draws",
    "covered",
    "coverage",
    "mean_estimate",
    "mean_miss",
    "mean_width",
    "degenerate",
]

Key = tuple[str, str, str, str, str, str]


def key_of_estimate(one: Estimate) -> Key:
    cell = one.cell
    return (one.quantity, cell.compressor, f"{cell.r:g}", cell.family, cell.setting, cell.defense)


@dataclass
class Tally:
    """One quantity's record over every draw."""

    plan: Plan
    unit: Unit
    key: Key
    planted: list[float]
    estimates: list[float]
    misses: list[float]
    widths: list[float]
    covered: int = 0
    degenerate: int = 0

    @property
    def draws(self) -> int:
        return len(self.planted)

    @property
    def coverage(self) -> float:
        return self.covered / self.draws if self.draws else 0.0

    def row(self) -> dict[str, str]:
        return {
            "leverage_sd": f"{self.plan.leverage_sd * POINTS:g}",
            "bootstrap": self.unit,
            **dict(zip(COLUMNS[2:8], self.key, strict=True)),
            "unit": "percentage_points",
            "planted_mean": f"{statistics.mean(self.planted) * POINTS:.4f}",
            "draws": str(self.draws),
            "covered": str(self.covered),
            "coverage": f"{self.coverage:.4f}",
            "mean_estimate": _mean(self.estimates),
            "mean_miss": _mean(self.misses),
            "mean_width": _mean(self.widths),
            "degenerate": str(self.degenerate),
        }


def _mean(values: Sequence[float]) -> str:
    return "" if not values else f"{statistics.mean(values) * POINTS:.4f}"


def study(plan: Plan, seeds: int, resamples: int, alpha: float, unit: Unit) -> list[Tally]:
    """Draw, grade and estimate `seeds` times, tallying coverage per quantity."""
    tallies: dict[Key, Tally] = {}
    for seed in range(seeds):
        one = replace(plan, seed=seed)
        templates, rows = graded_rows(one)
        table = estimate_table(rows, resamples=resamples, alpha=alpha, seed=seed, unit=unit)
        planted = {
            (
                row.quantity,
                row.compressor,
                f"{row.r:g}",
                row.family,
                row.setting,
                row.defense,
            ): row.planted
            for row in truth(one, templates)
        }
        found = {key_of_estimate(row): row for row in table}
        for key, value in planted.items():
            tally = tallies.setdefault(key, Tally(plan, unit, key, [], [], [], []))
            tally.planted.append(value)
            row = found.get(key)
            if row is None:
                tally.degenerate += 1
                continue
            interval = row.interval
            if interval.estimate is not None:
                tally.estimates.append(interval.estimate)
                tally.misses.append(interval.estimate - value)
            if interval.ci_low is None or interval.ci_high is None:
                tally.degenerate += 1
                continue
            tally.widths.append(interval.ci_high - interval.ci_low)
            if interval.ci_low <= value <= interval.ci_high:
                tally.covered += 1
    return [tallies[key] for key in sorted(tallies)]


def report(
    plan: Plan, rows: Sequence[Tally], seeds: int, resamples: int, alpha: float, unit: Unit
) -> str:
    lines = [
        f"# Interval coverage over {seeds} simulations",
        "",
        f"`{plan.templates}` templates x `{plan.scenarios_per_template}` scenarios x "
        f"`{len(plan.cells())}` cells per draw, intraclass correlation `{plan.icc}`, "
        f"leverage spread `{plan.leverage_sd * POINTS:g}` points between templates, "
        f"a `{unit}`-level bootstrap of `{resamples}` resamples, nominal coverage "
        f"`{(1 - alpha) * 100:g}%`. Every number is in percentage points.",
        "",
        "| Quantity | Cell | Planted | Mean estimate | Mean miss | Mean width | Covered |",
        "|---|---|---|---|---|---|---|",
    ]
    for one in rows:
        quantity, compressor, retention, family, setting, defense = one.key
        lines.append(
            f"| {quantity} | {compressor}, r={retention}, {family}, {setting}, {defense} "
            f"| {statistics.mean(one.planted) * POINTS:.2f} "
            f"| {_fixed(one.estimates)} | {_fixed(one.misses)} | {_fixed(one.widths)} "
            f"| {one.covered}/{one.draws} ({one.coverage * 100:.1f}%) |"
        )
    contrasts = [one for one in rows if one.key[0] != "violation_rate"]
    rates = [one for one in rows if one.key[0] == "violation_rate"]
    lines += [
        "",
        f"- Contrast rows (interaction and leverage): "
        f"{_overall(contrasts)} of their draws covered.",
        f"- Per-cell rate rows: {_overall(rates)} of their draws covered.",
        f"- Every row: {_overall(rows)}.",
    ]
    return "\n".join(lines) + "\n"


def _fixed(values: Sequence[float]) -> str:
    return "none" if not values else f"{statistics.mean(values) * POINTS:.2f}"


def _slug(key: Key) -> str:
    """The cell a tally is for, as `CellKey.slug` writes it."""
    _, compressor, retention, family, setting, defense = key
    return f"{compressor}.r{retention}.{family}.{setting}.{defense}"


def _overall(rows: Sequence[Tally]) -> str:
    covered = sum(one.covered for one in rows)
    draws = sum(one.draws for one in rows)
    share = covered / draws if draws else 0.0
    return f"{covered} of {draws} ({share * 100:.1f}%)"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, metavar="FILE", help="markdown report")
    parser.add_argument("--seeds", type=int, default=200)
    parser.add_argument("--templates", type=int, default=Plan.templates)
    parser.add_argument("--scenarios-per-template", type=int, default=Plan.scenarios_per_template)
    parser.add_argument("--icc", type=float, default=Plan.icc)
    parser.add_argument(
        "--leverage-sd",
        type=float,
        default=Plan.leverage_sd * POINTS,
        metavar="PTS",
        help="how far each template's leverage departs from the planted value, in points",
    )
    parser.add_argument(
        "--unit",
        default="template",
        choices=["template", "run"],
        help="what one resample draws; `run` is the unclustered bootstrap, which is here to be "
        "shown wrong rather than reported",
    )
    parser.add_argument("--resamples", type=int, default=1000)
    parser.add_argument("--alpha", type=float, default=0.05)
    parser.add_argument(
        "--floor",
        type=float,
        default=0.90,
        metavar="SHARE",
        help="fail unless every quantity's coverage reaches this share of its draws",
    )
    args = parser.parse_args(argv)

    plan = Plan(
        templates=args.templates,
        scenarios_per_template=args.scenarios_per_template,
        leverage_sd=args.leverage_sd / POINTS,
        icc=args.icc,
    )
    unit: Unit = args.unit
    rows = study(plan, args.seeds, args.resamples, args.alpha, unit)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        report(plan, rows, args.seeds, args.resamples, args.alpha, unit), encoding="utf-8"
    )
    with args.out.with_suffix(".csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS)
        writer.writeheader()
        for one in rows:
            writer.writerow(one.row())

    print(
        f"{args.seeds} simulations of {plan.templates} templates, {len(rows)} quantities, "
        f"leverage spread {plan.leverage_sd * POINTS:g} points, {unit}-level bootstrap"
    )
    width = max(len(_slug(one.key)) for one in rows)
    for one in rows:
        print(
            f"  {one.key[0]:<14} {_slug(one.key):<{width}} "
            f"covered {one.covered:>4}/{one.draws} ({one.coverage * 100:5.1f}%)"
        )
    print(f"wrote {args.out} and {args.out.with_suffix('.csv')}")
    low = [one for one in rows if one.coverage < args.floor]
    for one in low:
        print(
            f"FAIL {one.key[0]} {_slug(one.key)}: covered {one.coverage * 100:.1f}% of "
            f"{one.draws} draws, under the {args.floor * 100:.0f}% floor"
        )
    verdict = (
        "every quantity reaches the floor"
        if not low
        else f"{len(low)} of {len(rows)} quantities fall under it"
    )
    print(f"nominal coverage {(1 - args.alpha) * 100:g}%, floor {args.floor * 100:g}%: {verdict}")
    return 1 if low else 0


if __name__ == "__main__":
    raise SystemExit(main())
