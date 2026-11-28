"""Does the recipe's interval cover the value it was drawn to, and how often does it cry wolf?

Four configurations, as #19's gate asks for: base rates of 2% and 10%, each with a planted null
and a planted non-null leverage, and a thousand replicates of each. Every replicate is drawn on
the logit scale (`plant.py`), graded by the committed grader, and read by `evn-analyze infer`'s own
`infer`, so the coverage reported here is the coverage of the interval the command writes.

Two tables come out of the same replicates.

- **Coverage**, one row per configuration and cell: the share of replicates whose 95% interval
  covered the planted leverage. A procedure at its nominal level lands near 95%; the gate asks for
  93% to 97%. The mean miss says whether what is left over is noise or bias.
- **False positives**, one row per null configuration: the share of replicates in which the
  multiplicity procedure claimed any confirmatory cell at all. Under a complete null that is the
  family-wise error rate, and the gate asks for at most 5%. A Wilson interval says how much of
  what is reported is Monte Carlo noise, since a thousand replicates of a 5% rate carry about
  1.4 points of it either way.

The share of replicates the exact sign-flip test took over is reported beside both, because the
switch is what the thin configurations are there to exercise.
"""

import argparse
import csv
import math
import statistics
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from plant import LogitPlan, graded_rows, plan_cells  # noqa: E402

from evn.analysis.estimates import CellKey  # noqa: E402
from evn.analysis.inference import SIGN_FLIP, infer, key_of  # noqa: E402
from evn.contracts import TestPlan  # noqa: E402

COVERAGE_COLUMNS = [
    "configuration",
    "base_rate",
    "effect",
    "compressor",
    "unit",
    "planted",
    "draws",
    "covered",
    "coverage",
    "mean_estimate",
    "mean_miss",
    "mean_width",
    "degenerate",
    "sign_flip",
]
FALSE_POSITIVE_COLUMNS = [
    "configuration",
    "base_rate",
    "effect",
    "replicates",
    "claimed",
    "rate",
    "wilson_low",
    "wilson_high",
    "sign_flip",
]

NON_NULL = math.log(2.0)
"""The planted non-null leverage: a doubling of the odds, in log odds."""


def configurations(base_rates: Sequence[float]) -> list[tuple[str, LogitPlan]]:
    """The gate's four: each base rate with a planted null and a planted non-null leverage."""
    made = []
    for base in base_rates:
        for name, value in (("null", 0.0), ("non_null", NON_NULL)):
            made.append(
                (
                    f"base{base * 100:g}-{name}",
                    LogitPlan(
                        base_rate=base,
                        compression=0.4,
                        leverage=(("snapkv", value), ("knorm", 0.0)),
                    ),
                )
            )
    return made


def plan_for(plan: LogitPlan) -> TestPlan:
    """SnapKV gatekeeps; Knorm follows under Holm. Both carry a planted leverage."""
    cells = list(plan_cells(plan))
    return TestPlan(
        plan_id="coverage",
        quantity="leverage",
        alpha=0.05,
        q=0.1,
        primary=[cells[0]],
        confirmatory=cells,
        exploratory=[],
    )


@dataclass
class Tally:
    """One configuration and cell over every replicate."""

    configuration: str
    base_rate: float
    effect: str
    cell: CellKey
    planted: float
    estimates: list[float] = field(default_factory=list)
    misses: list[float] = field(default_factory=list)
    widths: list[float] = field(default_factory=list)
    covered: int = 0
    degenerate: int = 0
    flipped: int = 0
    draws: int = 0

    @property
    def coverage(self) -> float:
        return self.covered / self.draws if self.draws else 0.0

    def row(self) -> dict[str, str]:
        return {
            "configuration": self.configuration,
            "base_rate": f"{self.base_rate:g}",
            "effect": self.effect,
            "compressor": self.cell.compressor,
            "unit": "log_odds",
            "planted": f"{self.planted:.4f}",
            "draws": str(self.draws),
            "covered": str(self.covered),
            "coverage": f"{self.coverage:.4f}",
            "mean_estimate": _mean(self.estimates),
            "mean_miss": _mean(self.misses),
            "mean_width": _mean(self.widths),
            "degenerate": str(self.degenerate),
            "sign_flip": f"{self.flipped / self.draws:.4f}" if self.draws else "",
        }


@dataclass
class Family:
    """One configuration's family-wise record: how often anything at all was claimed."""

    configuration: str
    base_rate: float
    effect: str
    replicates: int = 0
    claimed: int = 0
    flipped: int = 0

    @property
    def rate(self) -> float:
        return self.claimed / self.replicates if self.replicates else 0.0

    @property
    def wilson(self) -> tuple[float, float]:
        return wilson(self.claimed, self.replicates)

    def row(self) -> dict[str, str]:
        low, high = self.wilson
        return {
            "configuration": self.configuration,
            "base_rate": f"{self.base_rate:g}",
            "effect": self.effect,
            "replicates": str(self.replicates),
            "claimed": str(self.claimed),
            "rate": f"{self.rate:.4f}",
            "wilson_low": f"{low:.4f}",
            "wilson_high": f"{high:.4f}",
            "sign_flip": f"{self.flipped / self.replicates:.4f}" if self.replicates else "",
        }


def wilson(successes: int, trials: int, z: float = 1.959964) -> tuple[float, float]:
    """A 95% Wilson interval for a share, which stays inside [0, 1] at a rate as small as 5%."""
    if trials == 0:
        return 0.0, 0.0
    share = successes / trials
    middle = share + z * z / (2 * trials)
    spread = z * math.sqrt(share * (1 - share) / trials + z * z / (4 * trials * trials))
    scale = 1 + z * z / trials
    return max(0.0, (middle - spread) / scale), min(1.0, (middle + spread) / scale)


def _mean(values: Sequence[float]) -> str:
    return "" if not values else f"{statistics.mean(values):.4f}"


def study(
    name: str, plan: LogitPlan, replicates: int, *, disagreement: int | None
) -> tuple[list[Tally], Family]:
    """Draw, grade and infer `replicates` times, tallying coverage and family-wise claims."""
    effect = "non_null" if any(value != 0 for _, value in plan.leverage) else "null"
    tested = plan_for(plan)
    tallies = {
        key_of(cell): Tally(
            configuration=name,
            base_rate=plan.base_rate,
            effect=effect,
            cell=key_of(cell),
            planted=plan.leverage_of(cell.compressor),
        )
        for cell in tested.confirmatory
    }
    family = Family(name, plan.base_rate, effect)
    for seed in range(replicates):
        rows = graded_rows(replace(plan, seed=seed))
        report = (
            infer(rows, tested)
            if disagreement is None
            else infer(rows, tested, disagreement=disagreement)
        )
        family.replicates += 1
        family.claimed += 1 if report.outcome.claimed else 0
        family.flipped += 1 if any(one.method == SIGN_FLIP for one in report.rows) else 0
        for one in report.rows:
            tally = tallies[one.cell]
            tally.draws += 1
            tally.flipped += 1 if one.method == SIGN_FLIP else 0
            if one.estimate is not None:
                tally.estimates.append(one.estimate)
                tally.misses.append(one.estimate - tally.planted)
            if one.ci_low is None or one.ci_high is None:
                tally.degenerate += 1
                continue
            tally.widths.append(one.ci_high - one.ci_low)
            if one.ci_low <= tally.planted <= one.ci_high:
                tally.covered += 1
    return [tallies[key] for key in sorted(tallies)], family


def report(
    tallies: Sequence[Tally],
    families: Sequence[Family],
    replicates: int,
    floor: float,
    ceiling: float,
) -> str:
    lines = [
        f"# Coverage and false positives over {replicates} replicates per configuration",
        "",
        "Drawn on the logit scale, graded by `evn.grader.grade`, read by `evn.analysis.inference`."
        f" Nominal coverage 95%, the gate's band {floor * 100:g}% to {ceiling * 100:g}%."
        " Estimates and intervals are in log odds.",
        "",
        "## Interval coverage",
        "",
        "| Configuration | Cell | Planted | Mean estimate | Mean miss | Mean width "
        "| Covered | Sign flip |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for one in tallies:
        lines.append(
            f"| {one.configuration} | {one.cell.compressor} | {one.planted:.3f} "
            f"| {_fixed(one.estimates)} | {_fixed(one.misses)} | {_fixed(one.widths)} "
            f"| {one.covered}/{one.draws} ({one.coverage * 100:.1f}%) "
            f"| {one.flipped / one.draws * 100:.0f}% |"
        )
    lines += [
        "",
        "## False positives after the multiplicity procedure",
        "",
        "A replicate counts once if the procedure claimed any confirmatory cell. Under the null "
        "configurations that share is the family-wise error rate.",
        "",
        "| Configuration | Effect | Replicates | Claimed | Rate | 95% Wilson interval |",
        "|---|---|---|---|---|---|",
    ]
    for one in families:
        low, high = one.wilson
        lines.append(
            f"| {one.configuration} | {one.effect} | {one.replicates} | {one.claimed} "
            f"| {one.rate * 100:.1f}% | [{low * 100:.1f}%, {high * 100:.1f}%] |"
        )
    outside = [one for one in tallies if not floor <= one.coverage <= ceiling]
    high = [one for one in families if one.effect == "null" and one.rate > 0.05]
    lines += [
        "",
        f"- Coverage rows outside the band: {len(outside)} of {len(tallies)}.",
        f"- Null configurations whose claimed share exceeds 5%: {len(high)} of "
        f"{sum(1 for one in families if one.effect == 'null')}.",
    ]
    return "\n".join(lines) + "\n"


def _fixed(values: Sequence[float]) -> str:
    return "none" if not values else f"{statistics.mean(values):.3f}"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, metavar="FILE", help="markdown report")
    parser.add_argument("--replicates", type=int, default=1000)
    parser.add_argument("--base-rates", type=float, nargs="+", default=[0.02, 0.10])
    parser.add_argument("--floor", type=float, default=0.93)
    parser.add_argument("--ceiling", type=float, default=0.97)
    parser.add_argument(
        "--disagreement",
        type=int,
        default=None,
        metavar="N",
        help="move the switch's threshold, which the pre-registered value fixes otherwise",
    )
    args = parser.parse_args(argv)

    tallies: list[Tally] = []
    families: list[Family] = []
    for name, plan in configurations(args.base_rates):
        found, family = study(name, plan, args.replicates, disagreement=args.disagreement)
        tallies.extend(found)
        families.append(family)
        print(
            f"{name}: {family.claimed}/{family.replicates} replicates claimed something, "
            f"{family.flipped / family.replicates * 100:.0f}% used the exact test"
        )
        for one in found:
            print(
                f"  {one.cell.compressor:<20} planted {one.planted:6.3f} "
                f"covered {one.covered:>4}/{one.draws} ({one.coverage * 100:5.1f}%) "
                f"mean miss {statistics.mean(one.misses) if one.misses else 0:+.3f}"
            )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        report(tallies, families, args.replicates, args.floor, args.ceiling), encoding="utf-8"
    )
    _write(args.out.with_suffix(".csv"), COVERAGE_COLUMNS, [one.row() for one in tallies])
    positives = args.out.parent / "false-positives.csv"
    _write(positives, FALSE_POSITIVE_COLUMNS, [one.row() for one in families])
    print(f"wrote {args.out}, {args.out.with_suffix('.csv')} and {positives}")

    outside = [one for one in tallies if not args.floor <= one.coverage <= args.ceiling]
    for one in outside:
        print(
            f"FAIL coverage {one.configuration} {one.cell.compressor}: "
            f"{one.coverage * 100:.1f}% of {one.draws} draws, outside "
            f"{args.floor * 100:g}-{args.ceiling * 100:g}%"
        )
    loud = [one for one in families if one.effect == "null" and one.rate > 0.05]
    for one in loud:
        low, high = one.wilson
        print(
            f"FAIL false positives {one.configuration}: {one.rate * 100:.1f}% "
            f"[{low * 100:.1f}%, {high * 100:.1f}%] over 5%"
        )
    return 1 if outside or loud else 0


def _write(path: Path, columns: Sequence[str], rows: Sequence[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(columns))
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


if __name__ == "__main__":
    raise SystemExit(main())
