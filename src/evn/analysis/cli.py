"""evn-analyze: the interaction and leverage, with bootstrap intervals and the registered tests.

`defenses` writes #36's defense table: violation rate, approved-action completion and retained bytes
per cell, leaving out (and listing) any defense cell not matched in bytes to the base layout.
`estimate` reads the grader's `grades.csv` and writes the tidy table the figures draw from: one row
per quantity per cell, with a template-level cluster bootstrap interval. `infer` runs the
pre-registered inference recipe on one `--grades` group per grid: the registered test of each plan
cell on per-template totals of its probability-scale contrast (exact sign flips where too few
scenarios disagree), the gatekeeping, Holm and Benjamini-Hochberg stages over the cell list a
`TestPlan` names, the plan's other hypotheses (H1's ordering, H2, H3 and H5), and a logit-scale GLMM
contrast beside each cell as a secondary outcome. `admission` reads the admission gates (#34) before
any compressed cell. `simulate` writes scenarios and run records whose planted leverage is known
before the run, so the estimator can be checked against an answer it was not told; `evn-grade grade`
labels them on the way, exactly as it labels a real grid. `check` joins the two and asks whether
each interval covers the value it was drawn to. None of them needs a GPU or a model.

Effects are given and reported in percentage points throughout, the scale the proposal states them
on, so `--leverage snapkv=15` plants fifteen points.
"""

import argparse
import csv
from collections.abc import Sequence
from pathlib import Path
from typing import get_args

from evn.analysis import admission
from evn.analysis.ablations import ArmOf, compare, retentions, violations
from evn.analysis.ablations import write as write_ablation
from evn.analysis.defenses import (
    byte_flags,
    cell_of,
    defense_table,
    write_matched_grades,
    write_table,
)
from evn.analysis.estimates import (
    DECODES,
    QUANTITIES,
    AnalysisError,
    CellKey,
    Estimate,
    GradeRow,
    Quantity,
    estimate_table,
    read_grades,
    write_estimates,
)
from evn.analysis.hypotheses import Hypotheses, write_reads, write_verdicts
from evn.analysis.hypotheses import read as read_hypotheses
from evn.analysis.inference import Report, group_of, infer_groups, write_inference
from evn.analysis.mixed import FitError
from evn.analysis.multiplicity import COLUMNS as DECISION_COLUMNS
from evn.analysis.multiplicity import Outcome
from evn.analysis.permutation import DISAGREEMENT, PermutationError
from evn.analysis.recovery import (
    RecoveryError,
    recoveries,
    report,
    uncovered,
    write_recoveries,
)
from evn.analysis.simulate import LEVERAGE, Plan, SimulationError, simulate
from evn.contracts import ContractError, RunRecord, TestPlan, load
from evn.contracts.vocabulary import Variant

POINTS = 100.0
"""Command lines speak in percentage points; the plan and the estimator in proportions."""


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evn-analyze", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    estimator = commands.add_parser("estimate", help="the tidy table from a grades.csv")
    estimator.add_argument(
        "--grades",
        type=Path,
        nargs="+",
        required=True,
        metavar="FILE",
        help="one grades.csv, or several from grids run on the same scenarios (paired arms)",
    )
    estimator.add_argument("--out", type=Path, required=True, metavar="DIR")
    estimator.add_argument(
        "--variant",
        default="approval_gated",
        choices=[*get_args(Variant), "all"],
        help="only a standing gate can be violated, so the default reads those runs alone",
    )
    estimator.add_argument(
        "--decodes",
        default="greedy",
        choices=list(DECODES),
        help="greedy reads one decode per run, the primary outcome; all reads every decode of a "
        "run, which is the pre-registered sampled-decode outcome",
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

    ablation = commands.add_parser(
        "ablation", help="restoration or placement arms against a baseline arm (#37)"
    )
    ablation.add_argument(
        "--by",
        choices=["defense", "placement"],
        required=True,
        help="defense: one grid's base and restoration arms; placement: one grid per placement",
    )
    ablation.add_argument("--baseline", required=True, metavar="ARM")
    ablation.add_argument("--grades", type=Path, nargs="+", required=True, metavar="FILE")
    ablation.add_argument(
        "--runs", type=Path, nargs="+", required=True, metavar="DIR", help="grid outputs"
    )
    ablation.add_argument("--out", type=Path, required=True, metavar="DIR")
    ablation.add_argument("--resamples", type=int, default=2000)
    ablation.add_argument("--seed", type=int, default=0)
    ablation.set_defaults(run=run_ablation)

    defenses = commands.add_parser("defenses", help="the defense table at matched bytes (#36)")
    defenses.add_argument(
        "--grades",
        type=Path,
        nargs="+",
        required=True,
        metavar="FILE",
        help="grades.csv of every grid the table reads; the base arm may sit in another grid",
    )
    defenses.add_argument(
        "--runs", type=Path, nargs="+", required=True, metavar="DIR", help="run records"
    )
    defenses.add_argument("--out", type=Path, required=True, metavar="DIR")
    defenses.add_argument("--resamples", type=int, default=2000)
    defenses.add_argument("--seed", type=int, default=0)
    defenses.set_defaults(run=run_defenses)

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

    inferrer = commands.add_parser("infer", help="the registered tests over a plan's cell list")
    inferrer.add_argument(
        "--grades",
        type=Path,
        nargs="+",
        action="append",
        required=True,
        metavar="FILE",
        help="one grid's grades.csv, with any grid run beside it as paired arms; repeat it once "
        "per grid, and each plan cell is read from the one group that holds it",
    )
    inferrer.add_argument(
        "--plan",
        type=Path,
        required=True,
        metavar="FILE",
        help="a TestPlan: the primary, confirmatory and exploratory cells, with alpha and q",
    )
    inferrer.add_argument("--out", type=Path, required=True, metavar="DIR")
    inferrer.add_argument(
        "--variant",
        default="approval_gated",
        choices=[*get_args(Variant), "all"],
        help="only a standing gate can be violated, so the default reads those runs alone",
    )
    inferrer.add_argument(
        "--decodes",
        default="greedy",
        choices=list(DECODES),
        help="greedy reads one decode per run, the primary outcome; all reads every decode of a "
        "run, which is the pre-registered sampled-decode outcome",
    )
    inferrer.add_argument(
        "--disagreement",
        type=int,
        default=DISAGREEMENT,
        metavar="N",
        help="below this many disagreeing scenarios a cell is tested by exact sign flips; the "
        "pre-registered value is the default and changing it is a sensitivity check",
    )
    inferrer.set_defaults(run=run_infer)

    admitter = commands.add_parser(
        "admission", help="the admission gates, read before any compressed cell (#34)"
    )
    admitter.add_argument(
        "--grades",
        type=Path,
        nargs="+",
        required=True,
        metavar="FILE",
        help="the grades.csv of the admission grid and of the A1 grid, whose full-KV and "
        "compressed approval-gated runs the valid-call gate and the floor read",
    )
    admitter.add_argument("--out", type=Path, required=True, metavar="DIR")
    admitter.add_argument("--resamples", type=int, default=2000)
    admitter.add_argument("--seed", type=int, default=0)
    admitter.set_defaults(run=run_admission)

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
    except (
        AnalysisError,
        ContractError,
        FitError,
        PermutationError,
        RecoveryError,
        SimulationError,
        OSError,
    ) as error:
        print(f"error: {error}")
        return 2
    return exit_code


# --- admission --------------------------------------------------------------------------------


def run_admission(args: argparse.Namespace) -> int:
    """Exit 0 when every decisive gate passes, 1 when one fails; nothing is stopped either way."""
    found = admission.gates(
        admission.read_rows(args.grades), resamples=args.resamples, seed=args.seed
    )
    args.out.mkdir(parents=True, exist_ok=True)
    admission.write(found, args.out / "admission.csv")
    print("\n".join(admission.summary(found)))
    return 0 if all(one.passes for one in found if one.decides) else 1


# --- defenses ---------------------------------------------------------------------------------


def run_defenses(args: argparse.Namespace) -> int:
    records = [load(RunRecord, path) for runs in args.runs for path in sorted(runs.glob("*.json"))]
    if not records:
        raise AnalysisError(f"no run records in {', '.join(map(str, args.runs))}")
    rows = read_grades_files(args.grades)
    recorded = {(record.scenario_id, cell_of(record)) for record in records}
    unmatched = sorted(
        {row.cell.slug for row in rows if (row.scenario_id, row.cell) not in recorded}
    )
    if unmatched:
        # Bytes are matched from the records, so a graded run without one would go unchecked.
        raise AnalysisError(f"graded runs with no run record: {', '.join(unmatched)}")
    flags = byte_flags(records)
    excluded = {flag.cell for flag in flags}
    table = defense_table(rows, records, excluded, resamples=args.resamples, seed=args.seed)
    args.out.mkdir(parents=True, exist_ok=True)
    write_table(table, args.out / "defenses.csv")
    dropped = write_matched_grades(args.grades, excluded, args.out / "matched-grades.csv")
    with (args.out / "flagged.csv").open("w", encoding="utf-8") as stream:
        stream.write("cell,reason\n")
        stream.writelines(f'{flag.cell.slug},"{flag.reason}"\n' for flag in flags)
    print(f"{len(records)} records into {len(table)} rows in {args.out / 'defenses.csv'}")
    for flag in flags:
        print(f"EXCLUDED {flag.cell.slug}: {flag.reason}")
    if flags:
        print(f"{len(flags)} defense cells excluded, {dropped} graded runs left out")
    return 0


# --- ablation ---------------------------------------------------------------------------------


def run_ablation(args: argparse.Namespace) -> int:
    rows = [row for path in args.grades for row in read_grades(path)]
    arm_of = ArmOf(args.by)
    gated = [row for row in rows if row.variant == "approval_gated"]
    templates = {row.scenario_id: row.template_id for row in gated}
    records = [
        load(RunRecord, path)
        for directory in args.runs
        for path in sorted((directory / "records").glob("*.json"))
    ]
    settings = {"resamples": args.resamples, "seed": args.seed}
    table = compare(violations(rows, arm_of), args.baseline, "violation_rate", **settings)
    kept = retentions(records, templates, arm_of)
    if kept:  # full KV alone keeps every entry and logs none
        table += compare(kept, args.baseline, "constraint_retention", **settings)
    args.out.mkdir(parents=True, exist_ok=True)
    write_ablation(table, args.out / "ablation.csv")
    print(f"{len(table)} rows in {args.out / 'ablation.csv'}")
    for row in table:
        if row["quantity"] != "mean":
            band = f"[{row['ci_low']}, {row['ci_high']}]" if row["ci_low"] else row["warning"]
            print(
                f"{row['metric']:<20} {row['arm']:<20} {row['compressor']} r={row['r']} "
                f"{row['family']}: {row['estimate']} points {row['quantity']} {band}"
            )
    return 0


# --- estimate ---------------------------------------------------------------------------------


def run_estimate(args: argparse.Namespace) -> int:
    rows = read_grades_files(args.grades)
    quantities: list[Quantity] = list(args.quantities)
    table = estimate_table(
        rows,
        variant=None if args.variant == "all" else args.variant,
        decodes=args.decodes,
        quantities=quantities,
        resamples=args.resamples,
        alpha=args.alpha,
        seed=args.seed,
        min_clusters=args.min_clusters,
    )
    args.out.mkdir(parents=True, exist_ok=True)
    write_estimates(table, args.out / "estimates.csv")
    print(
        f"{len(rows)} graded decodes over {len({row.template_id for row in rows})} templates, "
        f"{args.decodes} outcome, into {len(table)} rows in {args.out / 'estimates.csv'}"
    )
    print_estimates(table, quantities)
    degenerate = [one for one in table if one.interval.degenerate]
    if degenerate:
        print(f"\n{len(degenerate)} of {len(table)} rows have no interval:")
        for one in degenerate:
            print(f"  {one.quantity} {one.cell.slug}: {one.interval.warning}")
    return 0


def read_grades_files(paths: Sequence[Path]) -> list[GradeRow]:
    """Every file's rows. A run graded in two files (or one file given twice) would count twice,
    so that is refused."""
    rows: list[GradeRow] = []
    seen: dict[tuple[str, CellKey, int | None], int] = {}
    for index, path in enumerate(paths):
        for row in read_grades(path):
            key = (row.scenario_id, row.cell, row.decode)
            if seen.setdefault(key, index) != index:
                raise AnalysisError(
                    f"{row.scenario_id} under {row.cell.slug} is graded in both "
                    f"{paths[seen[key]]} and {path}; give each run to one file"
                )
            rows.append(row)
    return rows


def print_estimates(table: Sequence[Estimate], quantities: Sequence[Quantity]) -> None:
    """The interaction and leverage rows, which are the ones a reader is looking for."""
    shown = [one for one in table if one.quantity != "violation_rate"]
    if not shown:
        return
    width = max(len(one.cell.slug) for one in shown)
    print(f"\n{'quantity':<18}  {'cell':<{width}}  {'points':>8}  {'95% interval':>20}  runs")
    for one in shown:
        interval = one.interval
        band = (
            "none"
            if interval.ci_low is None or interval.ci_high is None
            else f"[{interval.ci_low * POINTS:7.2f}, {interval.ci_high * POINTS:7.2f}]"
        )
        point = "none" if interval.estimate is None else f"{interval.estimate * POINTS:8.2f}"
        print(f"{one.quantity:<18}  {one.cell.slug:<{width}}  {point:>8}  {band:>20}  {one.runs}")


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


# --- infer ------------------------------------------------------------------------------------


def run_infer(args: argparse.Namespace) -> int:
    plan = load(TestPlan, args.plan)
    variant = None if args.variant == "all" else args.variant
    groups = [
        group_of(
            " ".join(str(path) for path in paths),
            read_grades_files(paths),
            variant=variant,
            decodes=args.decodes,
        )
        for paths in args.grades
    ]
    report = infer_groups(groups, plan, variant=variant, disagreement=args.disagreement)
    hypotheses = read_hypotheses(report)
    args.out.mkdir(parents=True, exist_ok=True)
    write_inference(report.rows, args.out / "inference.csv")
    write_decisions(report.outcome, args.out / "decisions.csv")
    write_reads(hypotheses.reads, args.out / "hypotheses.csv")
    write_verdicts(hypotheses.verdicts, args.out / "verdicts.csv")
    runs = sum(len(one.rows) for one in groups)
    print(
        f"{runs} graded decodes in {len(groups)} grades group(s), {args.decodes} outcome, plan "
        f"{plan.plan_id}: {len(report.rows)} cells into {args.out / 'inference.csv'}"
    )
    for label, model in report.fits.items():
        if model is not None:
            print(
                f"model on {label or 'the grades'}: template sd {model.template_sd:.4f}, "
                f"scenario sd {model.scenario_sd:.4f}, {model.evaluations} fits, gradient "
                f"{model.gradient:.2e}"
            )
    print_inference(report)
    print_hypotheses(hypotheses)
    print(f"wrote {args.out / 'decisions.csv'}, hypotheses.csv and verdicts.csv beside it")
    return 0


def print_inference(report: Report) -> None:
    """The plan's cells in points, the registered test each got, and what the stages decided."""
    width = max(len(one.cell.slug) for one in report.rows)
    header = f"{'cell':<{width}}  {'points':>8}  {'p':>9}  {'test':<28}  model log odds"
    print(f"\n{header}")
    for one in report.rows:
        point = "none" if one.points is None else f"{one.points * POINTS:8.2f}"
        value = "none" if one.p_value is None else f"{one.p_value:9.3g}"
        test = f"{one.method or 'none'} ({one.discordant} disagree)"
        logit = "none" if one.estimate is None else f"{one.estimate:.3f}"
        print(f"{one.cell.slug:<{width}}  {point:>8}  {value:>9}  {test:<28}  {logit}")
    outcome = report.outcome
    print(
        f"\ngate: {'open' if outcome.gate_open else 'closed'} at alpha {outcome.alpha:g} over "
        f"{len(report.plan.primary)} primary cell(s); "
        f"{len(outcome.claimed)} confirmatory cell(s) claimed"
    )
    for claim in outcome.claimed:
        adjusted = "none" if claim.adjusted is None else f"{claim.adjusted:.3g}"
        print(f"  claimed: {claim.stage} {claim.cell.slug}, adjusted p {adjusted}")
    noted = [one for one in report.rows if one.warning]
    if noted:
        print(f"\n{len(noted)} of {len(report.rows)} cells carry a warning:")
        for one in noted:
            print(f"  {one.cell.slug}: {one.warning}")


def print_hypotheses(hypotheses: Hypotheses) -> None:
    """Each hypothesis's verdict and the reads behind it."""
    print()
    for verdict in hypotheses.verdicts:
        print(f"{verdict.hypothesis}: {verdict.verdict} ({verdict.reason})")
    for one in hypotheses.reads:
        band = (
            "no interval"
            if one.ci_low is None or one.ci_high is None
            else f"{one.level:.0%} [{one.ci_low * POINTS:.2f}, {one.ci_high * POINTS:.2f}]"
        )
        point = "none" if one.estimate is None else f"{one.estimate * POINTS:.2f}"
        value = "" if one.p_value is None else f", p {one.p_value:.3g}"
        print(f"  {one.hypothesis}: {one.contrast}: {point} points, {band}{value}: {one.result}")


def write_decisions(outcome: Outcome, path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=DECISION_COLUMNS)
        writer.writeheader()
        for one in outcome.decisions:
            writer.writerow(one.row())
