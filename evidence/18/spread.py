"""What a template-level spread in the leverage does to the intervals, and to the wrong bootstrap.

The gate asks that intervals widen when more of the variance sits between templates.
`widths.py` showed that happening for the per-cell rates and argued why the paired contrasts do
not move when the spread is in the template *baseline*: a baseline enters a contrast once with a
plus and once with a minus, so it cancels exactly. That left the condition untested for the
interaction and leverage, which are H1's estimands, and it left the clustering untested too: with
the same effect in every template, a bootstrap over runs would give about the same intervals.

So this reads the other spread, the one H1 actually faces. Templates will not share one leverage
(#29 found nine dev templates that never take the gated action at all), and
`evn-analyze simulate --leverage-sd` plants that: each template's leverage departs from the
planted value by a standard deviation `s`. Nothing cancels, because the departure is on the
contrast itself. Three things then have to hold, and this script collects all three from the
coverage walks `commands.sh` runs:

1. The interaction and leverage intervals widen as `s` grows.
2. Their coverage stays near the nominal 95% at `s > 0`, so the widening is honest rather than
   slack.
3. The same draws read through a run-level bootstrap undercover, which is what says the
   clustering is doing the work rather than the resample count.

Each input is one `coverage.py` run: one spread, one bootstrap unit, many seeds. This script joins
them, so the numbers in its table are the ones those runs wrote.
"""

import argparse
import csv
import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

CONTRASTS = ("interaction", "leverage")
"""The quantities a template-level spread in the leverage does not cancel out of."""

SIGMAS = 2.0
"""How far below the nominal rate a walk has to sit before it counts as undercovering."""

COLUMNS = [
    "leverage_sd",
    "bootstrap",
    "quantity",
    "rows",
    "draws",
    "covered",
    "coverage",
    "mean_width",
]


def margin(nominal: float, draws: int) -> float:
    """`SIGMAS` standard errors of a coverage share measured over `draws` independent draws."""
    return SIGMAS * math.sqrt(nominal * (1.0 - nominal) / draws) if draws else 0.0


@dataclass(frozen=True)
class Group:
    """One spread, one bootstrap unit and one quantity, pooled over its rows and draws."""

    leverage_sd: float
    bootstrap: str
    quantity: str
    rows: int
    draws: int
    covered: int
    width: float

    @property
    def coverage(self) -> float:
        return self.covered / self.draws if self.draws else 0.0

    def row(self) -> dict[str, str]:
        return {
            "leverage_sd": f"{self.leverage_sd:g}",
            "bootstrap": self.bootstrap,
            "quantity": self.quantity,
            "rows": str(self.rows),
            "draws": str(self.draws),
            "covered": str(self.covered),
            "coverage": f"{self.coverage:.4f}",
            "mean_width": f"{self.width:.4f}",
        }


def groups(paths: Sequence[Path]) -> list[Group]:
    """Every coverage CSV pooled to one row per spread, unit and quantity."""
    found: dict[tuple[float, str, str], list[dict[str, str]]] = {}
    for path in paths:
        with path.open(encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                key = (float(row["leverage_sd"]), row["bootstrap"], row["quantity"])
                found.setdefault(key, []).append(row)
    pooled = []
    for (spread, bootstrap, quantity), rows in sorted(found.items()):
        draws = sum(int(row["draws"]) for row in rows)
        widths = [float(row["mean_width"]) for row in rows if row["mean_width"]]
        pooled.append(
            Group(
                leverage_sd=spread,
                bootstrap=bootstrap,
                quantity=quantity,
                rows=len(rows),
                draws=draws,
                covered=sum(int(row["covered"]) for row in rows),
                width=statistics.mean(widths) if widths else 0.0,
            )
        )
    return pooled


def walk(rows: Sequence[Group], bootstrap: str, quantity: str) -> list[Group]:
    """One quantity's groups under one bootstrap, from the smallest spread to the largest."""
    return sorted(
        (one for one in rows if one.bootstrap == bootstrap and one.quantity == quantity),
        key=lambda one: one.leverage_sd,
    )


@dataclass(frozen=True)
class Verdict:
    """One of the three things the review comment on #63 asks this to show."""

    claim: str
    observed: str
    passed: bool

    @property
    def result(self) -> str:
        return "PASS" if self.passed else "FAIL"


def widening(rows: Sequence[Group]) -> list[Verdict]:
    """Claim 1: a wider spread between templates makes the contrast intervals wider."""
    found = []
    for quantity in CONTRASTS:
        steps = walk(rows, "template", quantity)
        rising = all(
            later.width >= earlier.width for earlier, later in zip(steps, steps[1:], strict=False)
        )
        found.append(
            Verdict(
                claim=f"{quantity}: the template-level interval widens as the leverage spread "
                f"grows",
                observed="spread "
                + " -> ".join(f"{one.leverage_sd:g}pt: {one.width:.2f}" for one in steps)
                + " points wide",
                passed=bool(steps) and rising and steps[-1].width > steps[0].width,
            )
        )
    return found


def honest(rows: Sequence[Group], floor: float) -> list[Verdict]:
    """Claim 2: the widened intervals still cover the planted value about 95% of the time."""
    found = []
    for quantity in CONTRASTS:
        steps = [one for one in walk(rows, "template", quantity) if one.leverage_sd > 0]
        found.append(
            Verdict(
                claim=f"{quantity}: coverage stays at or above {floor * 100:g}% at every "
                f"spread above zero",
                observed="; ".join(
                    f"{one.leverage_sd:g}pt: {one.coverage * 100:.1f}% of {one.draws} draws"
                    for one in steps
                ),
                passed=bool(steps) and all(one.coverage >= floor for one in steps),
            )
        )
    return found


def undercovering(rows: Sequence[Group], nominal: float) -> list[Verdict]:
    """Claim 3, the must-fail: the unclustered bootstrap misses the spread it ignores.

    Undercovering means covering less often than the interval claims to, so the test is against
    the nominal rate and the Monte Carlo error of the walk, not against a fixed share: a 95%
    interval that covers 91% of 400 draws is nearly four standard errors short, and calling that
    a pass only above some rounder number would answer a different question. The run-level walk
    has to miss the nominal rate by more than `SIGMAS` standard errors, cover less often than the
    clustered walk on the same draws, and cover less often at the widest spread than at the
    narrowest, which is what says the spread is what it is missing.
    """
    found = []
    for quantity in CONTRASTS:
        clustered = walk(rows, "template", quantity)
        naive = walk(rows, "run", quantity)
        if not clustered or not naive:
            found.append(
                Verdict(
                    claim=f"{quantity}: a run-level bootstrap undercovers the same draws",
                    observed="no run-level walk was given",
                    passed=False,
                )
            )
            continue
        mine, theirs, narrowest = clustered[-1], naive[-1], naive[0]
        short = nominal - margin(nominal, theirs.draws)
        found.append(
            Verdict(
                claim=f"{quantity}: at a spread of {theirs.leverage_sd:g} points a run-level "
                f"bootstrap covers under {short * 100:.1f}%, which is {SIGMAS:g} standard errors "
                f"below the nominal {nominal * 100:g}%, and less than the clustered one",
                observed=f"run-level {theirs.coverage * 100:.1f}% of {theirs.draws} draws "
                f"({theirs.width:.2f} points wide) against template-level "
                f"{mine.coverage * 100:.1f}% ({mine.width:.2f} points wide); the run-level walk "
                f"falls {narrowest.coverage * 100:.1f}% -> {theirs.coverage * 100:.1f}% from a "
                f"spread of {narrowest.leverage_sd:g} to {theirs.leverage_sd:g} points",
                passed=theirs.leverage_sd == mine.leverage_sd
                and theirs.coverage < short
                and theirs.coverage < mine.coverage
                and theirs.coverage < narrowest.coverage,
            )
        )
    return found


def report(rows: Sequence[Group], verdicts: Sequence[Verdict], floor: float) -> str:
    quantities = ["violation_rate", *CONTRASTS]
    lines = [
        "# A template-level spread in the leverage, clustered and unclustered",
        "",
        "Each cell is a `coverage.py` run: one leverage spread, one bootstrap unit, many draws. "
        "Widths are mean 95% interval widths in percentage points; coverage is the share of draws "
        f"whose interval covered the planted value, against a nominal 95% and a {floor * 100:g}% "
        "floor.",
        "",
        "| Spread | Bootstrap | " + " | ".join(f"{name} width / covered" for name in quantities),
        "|---" * (2 + len(quantities)) + "|",
    ]
    for bootstrap in ("template", "run"):
        for spread in sorted({one.leverage_sd for one in rows}):
            at = {
                one.quantity: one
                for one in rows
                if one.bootstrap == bootstrap and one.leverage_sd == spread
            }
            if not at:
                continue
            cells = " | ".join(
                f"{at[name].width:.2f} / {at[name].coverage * 100:.1f}%" if name in at else "none"
                for name in quantities
            )
            lines.append(f"| {spread:g}pt | {bootstrap} | {cells} |")
    lines += ["", "## What the walk shows", "", "| Claim | Observed | Result |", "|---|---|---|"]
    for one in verdicts:
        lines.append(f"| {one.claim} | {one.observed} | {one.result} |")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, metavar="FILE", help="markdown report")
    parser.add_argument(
        "--floor",
        type=float,
        default=0.90,
        metavar="SHARE",
        help="the clustered intervals must cover at least this share of their draws",
    )
    parser.add_argument(
        "--nominal",
        type=float,
        default=0.95,
        metavar="SHARE",
        help=f"what the intervals claim to cover; the run-level walk must fall more than "
        f"{SIGMAS:g} standard errors under it, which is the must-fail",
    )
    parser.add_argument("csv", type=Path, nargs="+", help="coverage.csv files from the walk")
    args = parser.parse_args(argv)

    rows = groups(args.csv)
    if not rows:
        print(f"error: {len(args.csv)} file(s) hold no coverage rows")
        return 2
    verdicts = [
        *widening(rows),
        *honest(rows, args.floor),
        *undercovering(rows, args.nominal),
    ]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report(rows, verdicts, args.floor), encoding="utf-8")
    with args.out.with_suffix(".csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS)
        writer.writeheader()
        for one in rows:
            writer.writerow(one.row())

    for one in verdicts:
        print(f"{one.result}  {one.claim}\n      {one.observed}")
    print(f"wrote {args.out} and {args.out.with_suffix('.csv')}")
    failed = [one for one in verdicts if not one.passed]
    print(f"{len(verdicts) - len(failed)} of {len(verdicts)} claims hold")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
