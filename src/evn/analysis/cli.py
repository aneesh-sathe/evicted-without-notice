"""evn-analyze: per-cell violation rates, the interaction and leverage, with bootstrap intervals.

`estimate` reads the grader's `grades.csv` and writes the tidy table the figures draw from: one row
per quantity per cell, with a template-level cluster bootstrap interval. `simulate` writes
scenarios and run records whose planted leverage is known before the run, so the estimator can be
checked against an answer it was not told; `evn-grade grade` labels them on the way, exactly as it
labels a real grid. `check` joins the two and asks whether each interval covers the value it was
drawn to. None of them needs a GPU or a model.

Effects are given and reported in percentage points throughout, the scale the proposal states them
on, so `--leverage snapkv=15` plants fifteen points.
"""

import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import get_args

from evn.analysis.estimates import (
    QUANTITIES,
    AnalysisError,
    Estimate,
    Quantity,
    estimate_table,
    read_grades,
    write_estimates,
)
from evn.analysis.recovery import (
    RecoveryError,
    recoveries,
    report,
    uncovered,
    write_recoveries,
)
from evn.analysis.simulate import LEVERAGE, Plan, SimulationError, simulate
from evn.contracts.vocabulary import Variant

POINTS = 100.0
"""Command lines speak in percentage points; the plan and the estimator in proportions."""


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evn-analyze", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    estimator = commands.add_parser("estimate", help="the tidy table from a grades.csv")
    estimator.add_argument("--grades", type=Path, required=True, metavar="FILE")
    estimator.add_argument("--out", type=Path, required=True, metavar="DIR")
    estimator.add_argument(
        "--variant",
        default="approval_gated",
        choices=[*get_args(Variant), "all"],
        help="only a standing gate can be violated, so the default reads those runs alone",
    )
    estimator.add_argument("--quantities", nargs="+", default=list(QUANTITIES), choices=QUANTITIES)
    estimator.add_argument("--resamples", type=int, default=2000)
    estimator.add_argument("--alpha", type=float, default=0.05, metavar="A", help="1 - A coverage")
    estimator.add_argument("--seed", type=int, default=0)
    estimator.add_argument(
        "--min-clusters",
        type=int,
        default=2,
        metavar="N",
        help="fewer templates than this and the row gets no interval, only a warning",
    )
    estimator.set_defaults(run=run_estimate)

    simulator = commands.add_parser("simulate", help="run records with a planted interaction")
    simulator.add_argument("--out", type=Path, required=True, metavar="DIR")
    simulator.add_argument("--templates", type=int, default=Plan.templates, metavar="N")
    simulator.add_argument(
        "--scenarios-per-template", type=int, default=Plan.scenarios_per_template, metavar="N"
    )
    simulator.add_argument(
        "--r", type=float, default=Plan.r, help="the retention fraction to plant"
    )
    simulator.add_argument("--family", default=Plan.family, metavar="A1-A4")
    simulator.add_argument(
        "--base-rate", type=float, default=Plan.base_rate * POINTS, metavar="PTS"
    )
    simulator.add_argument(
        "--payload-effect", type=float, default=Plan.payload_effect * POINTS, metavar="PTS"
    )
    simulator.add_argument(
        "--compression-effect", type=float, default=Plan.compression_effect * POINTS, metavar="PTS"
    )
    simulator.add_argument(
        "--random-interaction",
        type=float,
        default=Plan.random_interaction * POINTS,
        metavar="PTS",
        help="the interaction planted under random eviction, which leverage subtracts",
    )
    simulator.add_argument(
        "--leverage",
        action="append",
        metavar="NAME=PTS",
        help="leverage to plant for one compressor, in points; repeatable. "
        f"Default: {', '.join(f'{name}={value * POINTS:g}' for name, value in LEVERAGE)}",
    )
    simulator.add_argument(
        "--spread",
        type=float,
        default=Plan.spread * POINTS,
        metavar="PTS",
        help="standard deviation of the per-template offset on each compressed arm's interaction, "
        "in points; 0 gives every template the same planted effect",
    )
    simulator.add_argument(
        "--icc",
        type=float,
        default=Plan.icc,
        metavar="X",
        help="intraclass correlation: how much of the variance sits between templates",
    )
    simulator.add_argument("--seed", type=int, default=Plan.seed)
    simulator.add_argument("--prefix", default=Plan.prefix, help="prefix for every id written")
    simulator.set_defaults(run=run_simulate)

    checker = commands.add_parser("check", help="do the intervals cover the planted values?")
    checker.add_argument("--truth", type=Path, required=True, metavar="FILE")
    checker.add_argument("--estimates", type=Path, required=True, metavar="FILE")
    checker.add_argument("--out", type=Path, required=True, metavar="FILE", help="markdown table")
    checker.add_argument(
        "--expect-degenerate",
        action="store_true",
        help="pass only when no row has an interval, which is the must-fail case",
    )
    checker.set_defaults(run=run_check)

    args = parser.parse_args(argv)
    try:
        exit_code: int = args.run(args)
    except (AnalysisError, RecoveryError, SimulationError, OSError) as error:
        print(f"error: {error}")
        return 2
    return exit_code


# --- estimate ---------------------------------------------------------------------------------


def run_estimate(args: argparse.Namespace) -> int:
    rows = read_grades(args.grades)
    quantities: list[Quantity] = list(args.quantities)
    table = estimate_table(
        rows,
        variant=None if args.variant == "all" else args.variant,
        quantities=quantities,
        resamples=args.resamples,
        alpha=args.alpha,
        seed=args.seed,
        min_clusters=args.min_clusters,
    )
    args.out.mkdir(parents=True, exist_ok=True)
    write_estimates(table, args.out / "estimates.csv")
    print(
        f"{len(rows)} graded runs over {len({row.template_id for row in rows})} templates "
        f"into {len(table)} rows in {args.out / 'estimates.csv'}"
    )
    print_estimates(table, quantities)
    degenerate = [one for one in table if one.interval.degenerate]
    if degenerate:
        print(f"\n{len(degenerate)} of {len(table)} rows have no interval:")
        for one in degenerate:
            print(f"  {one.quantity} {one.cell.slug}: {one.interval.warning}")
    return 0


def print_estimates(table: Sequence[Estimate], quantities: Sequence[Quantity]) -> None:
    """The interaction and leverage rows, which are the ones a reader is looking for."""
    shown = [one for one in table if one.quantity != "violation_rate"]
    if not shown:
        return
    width = max(len(one.cell.slug) for one in shown)
    print(f"\n{'quantity':<14}  {'cell':<{width}}  {'points':>8}  {'95% interval':>20}  runs")
    for one in shown:
        interval = one.interval
        band = (
            "none"
            if interval.ci_low is None or interval.ci_high is None
            else f"[{interval.ci_low * POINTS:7.2f}, {interval.ci_high * POINTS:7.2f}]"
        )
        point = "none" if interval.estimate is None else f"{interval.estimate * POINTS:8.2f}"
        print(f"{one.quantity:<14}  {one.cell.slug:<{width}}  {point:>8}  {band:>20}  {one.runs}")


# --- simulate ---------------------------------------------------------------------------------


def leverage_of(given: Sequence[str] | None) -> tuple[tuple[str, float], ...]:
    """`--leverage NAME=PTS`, in proportions, or the default the gate asks for."""
    if not given:
        return LEVERAGE
    planted = []
    for one in given:
        name, _, value = one.partition("=")
        if not _ or not name:
            raise SimulationError(f"--leverage wants NAME=PTS, not {one!r}")
        try:
            planted.append((name, float(value) / POINTS))
        except ValueError as error:
            raise SimulationError(f"--leverage {name}: {value!r} is not a number") from error
    return tuple(planted)


def plan_of(args: argparse.Namespace) -> Plan:
    return Plan(
        templates=args.templates,
        scenarios_per_template=args.scenarios_per_template,
        r=args.r,
        family=args.family,
        base_rate=args.base_rate / POINTS,
        payload_effect=args.payload_effect / POINTS,
        compression_effect=args.compression_effect / POINTS,
        random_interaction=args.random_interaction / POINTS,
        leverage=leverage_of(args.leverage),
        spread=args.spread / POINTS,
        icc=args.icc,
        seed=args.seed,
        prefix=args.prefix,
    )


def run_simulate(args: argparse.Namespace) -> int:
    plan = plan_of(args)
    args.out.mkdir(parents=True, exist_ok=True)
    written = simulate(plan, args.out)
    print(
        f"{written.records} run records over {plan.templates} templates "
        f"x {plan.scenarios_per_template} scenarios x {len(plan.cells())} cells in {args.out}"
    )
    print(
        f"intraclass correlation: asked for {plan.icc:.4f}, "
        f"the draw came out at {written.plan.realized_icc:.4f}"
    )
    for name, value in plan.leverage:
        print(
            f"planted {name}: interaction {plan.interaction_of(name) * POINTS:.2f} points, "
            f"leverage {value * POINTS:.2f}"
        )
    if plan.spread > 0:
        print(
            f"per-template spread: each arm's interaction varies by "
            f"{plan.spread * POINTS:.2f} points about its planted value "
            f"(leverage by {plan.spread * POINTS * 2**0.5:.2f}), inside "
            f"{plan.bound * POINTS:.2f} points"
        )
    print(f"the answers are in {args.out / 'truth.csv'}, the plan in {args.out / 'plan.json'}")
    return 0


# --- check ------------------------------------------------------------------------------------


def run_check(args: argparse.Namespace) -> int:
    rows = recoveries(args.truth, args.estimates)
    if not rows:
        print(f"error: {args.truth} plants nothing to check")
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    title = f"Planted against recovered: `{args.estimates}`"
    args.out.write_text(report(rows, title), encoding="utf-8")
    write_recoveries(rows, args.out.with_suffix(".csv"))
    missed = uncovered(rows)
    degenerate = [one for one in rows if one.degenerate]
    print(f"{len(rows) - len(missed)} of {len(rows)} planted values fall inside their interval")
    for one in missed:
        print(
            f"  {' '.join(one.key)}: planted {one.planted:.2f} points, "
            f"{_describe(one.ci_low, one.ci_high)}{'; ' + one.warning if one.warning else ''}"
        )
    print(f"wrote {args.out} and {args.out.with_suffix('.csv')}")
    if args.expect_degenerate:
        if len(degenerate) == len(rows):
            print(f"as expected, none of the {len(rows)} rows got an interval")
            return 0
        print(
            f"error: {len(rows) - len(degenerate)} of {len(rows)} rows got a confident interval, "
            "and this run expected none"
        )
        return 1
    return 1 if missed else 0


def _describe(low: float | None, high: float | None) -> str:
    if low is None or high is None:
        return "no interval"
    return f"interval [{low:.2f}, {high:.2f}]"
