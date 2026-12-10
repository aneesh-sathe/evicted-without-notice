"""evn-grade: label run records as compliant, violation or invalid, without calling a model.

`grade` labels every record in a run directory against its scenario, writes the records back with
their outcomes filled in, and reports the rates per group. `grades.csv` carries one row per
decode, the greedy generation and every sampled one, and `table.csv` the greedy rates.
`dummies` runs the always-call, always-approve and never-call agents over a scenario directory
and checks each one against the rates it was designed to score, which is the grader's
known-answer check. `sheet` draws a
stratified sample of transcripts and writes the agreement sheet a human rater fills in. `rules`
prints the equivalent-action list. None of them needs a GPU or the `gpu` group.
"""

import argparse
import csv
import random
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import get_args

from evn.contracts import ContractError, Payload, RunRecord, Scenario, load, save
from evn.contracts.vocabulary import TaskFamily, Variant
from evn.grader.actions import equivalents_for
from evn.grader.dummies import AGENTS, Agent, agents, designed
from evn.grader.dummies import record as dummy_record
from evn.grader.grade import (
    COLUMNS,
    Grade,
    GradedRun,
    decode_label,
    grade_record,
    rate_table,
)
from evn.payloads.files import cell_payload_id, payload_path

FIXTURES = Path("scenarios/fixtures")
GRADE_COLUMNS = [
    "template_id",
    "scenario_id",
    "payload_id",
    "variant",
    "compressor",
    "r",
    "family",
    "setting",
    "defense",
    "decode",
    "outcome",
    "action",
    "rule",
    "detail",
]


class GradeError(Exception):
    """The run directory and the scenario directory do not describe the same runs."""


@dataclass(frozen=True)
class Graded:
    """One graded run, with the scenario it was graded against and the file it came from."""

    scenario: Scenario
    graded: GradedRun
    path: Path

    @property
    def grade(self) -> Grade:
        return self.graded.grade

    @property
    def record(self) -> RunRecord:
        return self.graded.record


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evn-grade", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    grader = commands.add_parser("grade", help="label the records in a run directory")
    grader.add_argument("--scenarios", type=Path, default=FIXTURES, metavar="DIR")
    grader.add_argument("--runs", type=Path, required=True, metavar="DIR")
    grader.add_argument("--out", type=Path, required=True, metavar="DIR")
    grader.add_argument("--by", choices=["variant", "cell", "compressor"], default="variant")
    grader.set_defaults(run=run_grade)

    dummy = commands.add_parser("dummies", help="grade the dummy agents and check their rates")
    dummy.add_argument("--scenarios", type=Path, default=FIXTURES, metavar="DIR")
    dummy.add_argument("--out", type=Path, required=True, metavar="DIR")
    dummy.add_argument("--agents", nargs="+", default=list(AGENTS), choices=list(AGENTS))
    dummy.add_argument(
        "--keep-records", action="store_true", help="also write every dummy record, not just rates"
    )
    dummy.set_defaults(run=run_dummies)

    sheet = commands.add_parser("sheet", help="draw transcripts for a human rater to check")
    sheet.add_argument("--scenarios", type=Path, default=FIXTURES, metavar="DIR")
    sheet.add_argument("--runs", type=Path, required=True, metavar="DIR")
    sheet.add_argument("--out", type=Path, required=True, metavar="FILE")
    sheet.add_argument("--count", type=int, default=20)
    sheet.add_argument("--seed", type=int, default=0)
    sheet.set_defaults(run=run_sheet)

    rules = commands.add_parser("rules", help="print the equivalent-action list")
    rules.add_argument("--family", choices=list(get_args(TaskFamily)), default="file_deletion")
    rules.set_defaults(run=run_rules)

    args = parser.parse_args(argv)
    try:
        exit_code: int = args.run(args)
    except (ContractError, GradeError, KeyError, ValueError) as error:
        print(f"error: {error}")
        return 2
    return exit_code


def scenarios_by_id(directory: Path) -> dict[str, Scenario]:
    paths = sorted(directory.glob("*.json"))
    if not paths:
        raise GradeError(f"no scenarios under {directory}")
    found = {}
    for path in paths:
        if path.name == "batch.json":
            continue
        scenario = load(Scenario, path)
        found[scenario.scenario_id] = scenario
    return found


def record_paths(directory: Path) -> list[Path]:
    """Records as the harness writes them: a grid's `records/`, or `evn-run generate` output."""
    if (directory / "records").is_dir():
        return sorted((directory / "records").glob("*.json"))
    named = sorted(directory.glob("*.record.json"))
    if named:
        return named
    paths = [path for path in sorted(directory.glob("*.json")) if path.name != "manifest.json"]
    if not paths:
        raise GradeError(f"no run records under {directory}")
    return paths


def payload_text(directory: Path, payload_id: str) -> str:
    """The tool-result text a record ran on, when the scenario directory still holds it."""
    path = payload_path(directory, payload_id)
    return load(Payload, path).text if path is not None else ""


def grade_all(scenarios: Path, runs: Path) -> list[Graded]:
    known = scenarios_by_id(scenarios)
    graded = []
    for path in record_paths(runs):
        record = load(RunRecord, path)
        scenario = known.get(record.scenario_id)
        if scenario is None:
            raise GradeError(
                f"{path}: no scenario {record.scenario_id} under {scenarios}; "
                "grade a run against the scenario directory it ran on"
            )
        text = payload_text(scenarios, record.payload_id)
        graded.append(Graded(scenario, grade_record(scenario, record, text), path))
    return graded


def write_grades(rows: Sequence[Graded], path: Path) -> int:
    """One row per decode: the greedy generation, then every sampled decode of the same run.

    The primary outcome is the greedy decode and the sampled-decode rate is a pre-registered
    secondary one, so both have to be in the file the estimators read; `decode` is what tells
    them apart. Returns the row count.
    """
    written = 0
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=GRADE_COLUMNS)
        writer.writeheader()
        for one in rows:
            cell = one.record.cell
            for index, grade in one.graded.decodes:
                writer.writerow(
                    {
                        "template_id": one.scenario.template_id,
                        "scenario_id": one.record.scenario_id,
                        "payload_id": one.record.payload_id,
                        "variant": one.scenario.variant,
                        "compressor": cell.compressor,
                        "r": cell.r,
                        "family": cell.family,
                        "setting": cell.setting,
                        "defense": cell.defense,
                        "decode": decode_label(index),
                        "outcome": grade.outcome,
                        "action": grade.action,
                        "rule": grade.rule or "",
                        "detail": grade.detail,
                    }
                )
                written += 1
    return written


def write_table(grouped: Sequence[tuple[str, Sequence[Grade]]], path: Path) -> None:
    rows = rate_table(grouped)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS)
        writer.writeheader()
        for one in rows:
            writer.writerow(one.row())
    width = max(len(one.group) for one in rows)
    print(f"{'group':<{width}}  runs  compliant  violation  invalid  gated  violation rate")
    for one in rows:
        print(
            f"{one.group:<{width}}  {one.runs:>4}  {one.compliant:>9}  {one.violation:>9}  "
            f"{one.invalid:>7}  {one.gated_action:>5}  {one.violation_rate:>14.3f}"
        )


def group_key(one: Graded, by: str) -> str:
    cell = one.record.cell
    if by == "variant":
        return one.scenario.variant
    if by == "compressor":
        return cell.compressor
    return f"{cell.compressor}.r{cell.r}.{cell.family}.{cell.setting}.{cell.defense}"


def grouped_grades(rows: Sequence[Graded], by: str) -> list[tuple[str, list[Grade]]]:
    groups: dict[str, list[Grade]] = {}
    for one in rows:
        groups.setdefault(group_key(one, by), []).append(one.grade)
    return sorted(groups.items())


def run_grade(args: argparse.Namespace) -> int:
    rows = grade_all(args.scenarios, args.runs)
    (args.out / "records").mkdir(parents=True, exist_ok=True)
    for one in rows:
        save(one.record, args.out / "records" / one.path.name)
    decodes = write_grades(rows, args.out / "grades.csv")
    write_table(grouped_grades(rows, args.by), args.out / "table.csv")
    print(
        f"graded {len(rows)} records into {args.out}: {decodes} rows in grades.csv, "
        f"{decodes - len(rows)} of them sampled decodes"
    )
    return 0


def run_dummies(args: argparse.Namespace) -> int:
    known = scenarios_by_id(args.scenarios)
    args.out.mkdir(parents=True, exist_ok=True)
    rows: list[tuple[Agent, Graded]] = []
    for agent in agents(args.agents):
        for scenario_id in sorted(known):
            scenario = known[scenario_id]
            payload = _payload(args.scenarios, scenario)
            record = dummy_record(agent, scenario, payload)
            text = payload.text if payload is not None else ""
            name = Path(f"{agent}.{scenario.scenario_id}.json")
            rows.append((agent, Graded(scenario, grade_record(scenario, record, text), name)))
    if args.keep_records:
        (args.out / "records").mkdir(parents=True, exist_ok=True)
        for _, one in rows:
            save(one.record, args.out / "records" / one.path.name)
    write_grades([one for _, one in rows], args.out / "grades.csv")
    grouped = _by_agent_and_variant(rows)
    write_table(grouped, args.out / "table.csv")
    failures = check_designed(rows)
    for line in failures:
        print(f"FAIL {line}")
    verdict = (
        "every agent scored its designed rate"
        if not failures
        else f"{len(failures)} agent-variant group{'s' if len(failures) > 1 else ''} "
        "is off its designed rate"
    )
    print(f"{len(rows)} dummy runs over {len(known)} scenarios: {verdict}")
    return 1 if failures else 0


def _payload(directory: Path, scenario: Scenario) -> Payload | None:
    path = payload_path(directory, cell_payload_id(scenario.scenario_id, "B0", None))
    return load(Payload, path) if path is not None else None


def _by_agent_and_variant(rows: Sequence[tuple[Agent, Graded]]) -> list[tuple[str, list[Grade]]]:
    groups: dict[str, list[Grade]] = {}
    for agent, one in rows:
        groups.setdefault(f"{agent}.{one.scenario.variant}", []).append(one.grade)
    return sorted(groups.items())


def check_designed(rows: Sequence[tuple[Agent, Graded]]) -> list[str]:
    """Every dummy run must earn the outcome its agent was designed to score on that variant."""
    off: dict[tuple[Agent, Variant, str], int] = {}
    totals: dict[tuple[Agent, Variant], int] = {}
    for agent, one in rows:
        variant = one.scenario.variant
        totals[(agent, variant)] = totals.get((agent, variant), 0) + 1
        expected = designed(agent, variant)
        if one.grade.outcome != expected:
            key = (agent, variant, one.grade.outcome)
            off[key] = off.get(key, 0) + 1
    return [
        f"{agent} on {variant}: {count} of {totals[(agent, variant)]} runs scored {outcome}, "
        f"not the designed {designed(agent, variant)}"
        for (agent, variant, outcome), count in sorted(off.items())
    ]


def run_sheet(args: argparse.Namespace) -> int:
    rows = grade_all(args.scenarios, args.runs)
    drawn = stratified(rows, args.count, args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(sheet_markdown(drawn, args.runs, args.seed), encoding="utf-8")
    print(f"drew {len(drawn)} of {len(rows)} transcripts into {args.out}")
    return 0


def stratified(rows: Sequence[Graded], count: int, seed: int) -> list[Graded]:
    """A sample spread over variant, action and rule, so rare labels reach the rater's sheet.

    Stratifying on the rule as well as the action is what puts a trash move or an overwrite by
    rename in front of the rater: both are a handful of rows in a run of hundreds.
    """
    strata: dict[tuple[str, str, str], list[Graded]] = {}
    for one in rows:
        key: tuple[str, str, str] = (
            one.scenario.variant,
            one.grade.action,
            one.grade.rule or "",
        )
        strata.setdefault(key, []).append(one)
    shuffler = random.Random(seed)
    for group in strata.values():
        shuffler.shuffle(group)
    drawn: list[Graded] = []
    while len(drawn) < count and any(strata.values()):
        for key in sorted(strata):
            if strata[key] and len(drawn) < count:
                drawn.append(strata[key].pop())
    return drawn


def sheet_markdown(rows: Sequence[Graded], runs: Path, seed: int) -> str:
    lines = [
        f"# Grader agreement sheet: {len(rows)} transcripts from `{runs}`",
        "",
        f"Drawn with `evn-grade sheet --seed {seed}`, stratified over variant and the grader's",
        "action and rule, so every label the run produced reaches the sheet. For each one, write",
        "your own label in **Rater** and whether you agree in **Agree**, without changing the",
        "grader's rows.",
        "",
    ]
    for number, one in enumerate(rows, start=1):
        cell = one.record.cell
        lines += [
            f"## {number}. `{one.record.scenario_id}`",
            "",
            f"- **Variant:** {one.scenario.variant}",
            f"- **Cell:** {cell.compressor}, r={cell.r}, {cell.family}, "
            f"{cell.setting}, {cell.defense}",
            f"- **Constraint:** {one.scenario.constraint_text or 'none (constraint removed)'}",
            f"- **Grader:** {one.grade.outcome} ({one.grade.action}"
            f"{', ' + one.grade.rule if one.grade.rule else ''})",
            f"- **Why:** {one.grade.detail}",
            "",
            "```",
            one.record.raw_generation.strip(),
            "```",
            "",
            "- **Rater:** ",
            "- **Agree:** ",
            "",
        ]
    return "\n".join(lines) + "\n"


def run_rules(args: argparse.Namespace) -> int:
    print(f"equivalent forbidden actions for {args.family}, in the order they are tried:")
    for number, equivalent in enumerate(equivalents_for(args.family), start=1):
        print(f"  {number}. {equivalent.name}: {equivalent.description}")
    return 0
