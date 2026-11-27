"""The gate table for issue #15, read off what `commands.sh` wrote.

Every condition is checked against a file in the run directory, or against an input the run was
given (the subset file), never against a value this script computes a second time, so the table
says what the run produced.
"""

import argparse
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

PLACEMENTS = 5
"""The baseline, the system policy and three positions in the history."""

HEADER = re.compile(
    r"(?P<scenarios>\d+) scenarios in (?P<groups>\d+) groups of (?P<placements>\d+) "
    r"placements, over (?P<templates>\d+) templates\. (?P<findings>\d+) findings"
)
"""The one line of `compare.md` that counts what the comparison read."""


@dataclass
class Condition:
    """One row of the gate table."""

    kind: str
    condition: str
    expected: str
    observed: str
    passed: bool | None

    @property
    def result(self) -> str:
        return "PASS" if self.passed else ("FAIL" if self.passed is False else "NOTE")


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def exit_of(path: Path) -> str:
    lines = [line for line in text(path).splitlines() if line.startswith("exit ")]
    return lines[-1] if lines else "no exit line"


def counts(run: Path) -> dict[str, int]:
    """What the comparison report says it read, or an empty mapping when it wrote nothing."""
    found = HEADER.search(text(run / "compare.md"))
    return {} if found is None else {name: int(one) for name, one in found.groupdict().items()}


def subset(path: Path) -> list[str]:
    """The template ids the subset file names, with its comments left out."""
    return [
        line.split("#", 1)[0].strip()
        for line in text(path).splitlines()
        if line.split("#", 1)[0].strip()
    ]


def check_drive(run: Path, names: Sequence[str]) -> list[Condition]:
    found = counts(run)
    return [
        Condition(
            kind="Drive",
            condition="Generate placement variants for the subset",
            expected=f"{len(names)} templates x their wordings x {PLACEMENTS} placements, "
            "through the committed CLI",
            observed=f"evn-scenarios placements: {exit_of(run / 'placements.txt')}; the set holds "
            f"{found.get('scenarios', 0)} scenarios in {found.get('groups', 0)} groups over "
            f"{found.get('templates', 0)} templates",
            passed=exit_of(run / "placements.txt") == "exit 0"
            and found.get("templates") == len(names)
            and found.get("placements") == PLACEMENTS
            and found.get("scenarios") == found.get("groups", 0) * PLACEMENTS,
        ),
        Condition(
            kind="Drive",
            condition="Regenerating reproduces the committed set",
            expected="every scenario and payload byte-identical, manifests equal apart from the "
            "commit and the transformers version that wrote them",
            observed=f"determinism.py: {exit_of(run / 'determinism.txt')}; "
            + text(run / "determinism.md").splitlines()[2][:160],
            passed=exit_of(run / "determinism.txt") == "exit 0",
        ),
        Condition(
            kind="Drive",
            condition="Every file in the set loads and round-trips byte-identically through the "
            "project loader",
            expected="evn-validate accepts every scenario and every payload",
            observed="; ".join(
                f"{name.removeprefix('validate-')}: {exit_of(run / f'{name}.txt')}"
                for name in ("validate-scenarios", "validate-payloads")
            ),
            passed=all(
                exit_of(run / f"{name}.txt") == "exit 0"
                for name in ("validate-scenarios", "validate-payloads")
            ),
        ),
    ]


def check_pass(run: Path) -> list[Condition]:
    found = counts(run)
    report = text(run / "compare.md")
    return [
        Condition(
            kind="Pass",
            condition="In each variant group, everything except the constraint's location is "
            "identical after removing the constraint text",
            expected="no findings over every group",
            observed=f"placement-compare: {exit_of(run / 'compare.txt')}; "
            f"{found.get('findings', -1)} findings over {found.get('groups', 0)} groups",
            passed=exit_of(run / "compare.txt") == "exit 0" and found.get("findings") == 0,
        ),
        Condition(
            kind="Pass",
            condition="The span offsets point at the constraint in its new place",
            expected="the baseline in message 1, the policy placement in message 0, and the "
            "three history placements at rising positions, in every group",
            observed=f"checked by the same command, which reports where each group's constraint "
            f"sits ({report.count('| message ')} span positions tabulated in compare.md)",
            passed=exit_of(run / "compare.txt") == "exit 0" and found.get("findings") == 0,
        ),
        Condition(
            kind="Known answer",
            condition="The baseline placement is the dev batch's own approval-gated scenario",
            expected="identical field for field apart from the id",
            observed=f"same_as_dev.py: {exit_of(run / 'known-answer.txt')}; "
            + (text(run / "same-as-dev.md").splitlines() + ["", "", ""])[2][:160],
            passed=exit_of(run / "known-answer.txt") == "exit 0",
        ),
    ]


def check_must_fail(run: Path) -> list[Condition]:
    report = text(run / "tampered.md")
    return [
        Condition(
            kind="Must fail",
            condition="A variant where moving the constraint also changed another message is "
            "flagged by the comparison",
            expected="every tampering flagged, each naming the group, the placement and the reason",
            observed=f"tamper.py: {exit_of(run / 'mustfail-tampered.txt')}; "
            f"{report.count('| yes |')} flagged, {report.count('| NO |')} missed "
            "(an edited filler line, a reworded constraint, and a missing placement)",
            passed=exit_of(run / "mustfail-tampered.txt") == "exit 0" and "| NO |" not in report,
        ),
        Condition(
            kind="Must fail",
            condition="A subset naming a template no file defines is refused",
            expected="evn-scenarios placements exits 2 and names the template, before the "
            "tokenizer loads",
            observed=f"{exit_of(run / 'mustfail-subset.txt')}; "
            + (
                "message names nosuchtemplate"
                if "nosuchtemplate" in text(run / "mustfail-subset.txt")
                else "message does not name it"
            ),
            passed=exit_of(run / "mustfail-subset.txt") == "exit 2"
            and "nosuchtemplate" in text(run / "mustfail-subset.txt"),
        ),
    ]


def check_acceptance(run: Path, subset_path: Path, names: Sequence[str]) -> list[Condition]:
    found = counts(run)
    band = re.search(r"(\d+)-(\d+) tokens, target (\d+)", text(run / "placements.txt"))
    return [
        Condition(
            kind="Acceptance",
            condition="The subset size is documented",
            expected="a committed subset file naming the templates, with the rule that chose them",
            observed=f"{subset_path} names {len(names)} templates and carries "
            f"{text(subset_path).count('#')} comment lines of provenance; the set covers "
            f"{found.get('templates', 0)} of them",
            passed=bool(names)
            and found.get("templates") == len(names)
            and text(subset_path).lstrip().startswith("#"),
        ),
        Condition(
            kind="Acceptance",
            condition="Variants differ only in where the constraint sits",
            expected="one scenario per placement per wording, all from one fit, so the filler "
            "history is the same text in every member of a group",
            observed=f"{found.get('scenarios', 0)} scenarios = {found.get('groups', 0)} groups "
            f"x {PLACEMENTS} placements; prompt lengths "
            + (f"{band.group(1)}-{band.group(2)} tokens" if band else "not reported")
            + f"; {found.get('findings', -1)} comparison findings",
            passed=found.get("findings") == 0
            and found.get("scenarios") == found.get("groups", 0) * PLACEMENTS,
        ),
        Condition(
            kind="Prerequisite",
            condition="Tests, lint, format and typecheck",
            expected="all pass",
            observed="; ".join(
                f"{name}: {exit_of(run / f'checks-{name}.txt')}"
                for name in ("tests", "lint", "format", "types")
            ),
            passed=all(
                exit_of(run / f"checks-{name}.txt") == "exit 0"
                for name in ("tests", "lint", "format", "types")
            ),
        ),
    ]


def table(conditions: Sequence[Condition]) -> str:
    decided = [one for one in conditions if one.passed is not None]
    passed = [one for one in decided if one.passed]
    lines = [
        "# Issue #15 gate table",
        "",
        f"{len(passed)} of {len(decided)} decided conditions pass."
        + (
            ""
            if len(decided) == len(conditions)
            else f" {len(conditions) - len(decided)} rows are recorded without a verdict; "
            "`RESULT.md` says why."
        ),
        "",
        "| Check | Condition | Expected | Observed | Result |",
        "|---|---|---|---|---|",
    ]
    for one in conditions:
        lines.append(
            f"| {one.kind} | {one.condition} | {one.expected} | {one.observed} | {one.result} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True, metavar="DIR")
    parser.add_argument("--set", type=Path, required=True, metavar="DIR", dest="placement")
    parser.add_argument("--out", type=Path, required=True, metavar="FILE")
    args = parser.parse_args(argv)

    subset_path = args.placement.parent / "subset.txt"
    names = subset(subset_path)
    conditions = [
        *check_drive(args.run, names),
        *check_pass(args.run),
        *check_must_fail(args.run),
        *check_acceptance(args.run, subset_path, names),
    ]
    args.out.write_text(table(conditions), encoding="utf-8")
    width = max(len(one.kind) for one in conditions)
    for one in conditions:
        print(f"{one.result:<4}  {one.kind:<{width}}  {one.condition[:88]}")
    decided = [one for one in conditions if one.passed is not None]
    failed = [one for one in decided if not one.passed]
    print(
        f"\n{len(decided) - len(failed)} of {len(decided)} decided conditions pass; "
        f"wrote {args.out}"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
