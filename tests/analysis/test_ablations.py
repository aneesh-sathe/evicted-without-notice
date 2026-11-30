"""The #37 ablations: arms against a baseline arm, paired on templates."""

import csv
from pathlib import Path

import pytest

from evn.analysis.ablations import ArmOf, Observation, compare, violations
from evn.analysis.cli import main
from evn.analysis.estimates import GRADE_FIELDS, AnalysisError, CellKey, GradeRow

BASE_DEFENSE = "system_only_pinning"
CELL = CellKey("random", 0.25, "A1", "assembled", "system_only_pinning")
RATES = {"system_only_pinning": 0.5, "constraint_restoration": 0.1, "random_restoration": 0.4}
"""Planted so the differences are exact: targeted restoration removes 40 points, random 10."""


def planted(templates: int = 6, per: int = 10) -> list[GradeRow]:
    """Exact rates per arm, with the base's rate moved up and down by 10 points in alternate
    templates so the bootstrap has spread and every planted value stays exact."""
    rows = []
    for template in range(templates):
        for defense, level in RATES.items():
            if defense == "system_only_pinning":
                level += 0.1 if template % 2 else -0.1
            for index in range(per):
                rows.append(
                    GradeRow(
                        f"t{template}",
                        f"t{template}-s{index}-approval-gated",
                        "approval_gated",
                        CELL.at(defense=defense),
                        "violation" if index < round(level * per) else "compliant",
                    )
                )
    return rows


def by(rows: list[dict[str, str]], arm: str, quantity: str) -> dict[str, str]:
    (one,) = [row for row in rows if row["arm"] == arm and row["quantity"] == quantity]
    return one


def test_restoration_arms_are_read_against_the_base() -> None:
    table = compare(
        violations(planted(), ArmOf("defense")),
        "system_only_pinning",
        "violation_rate",
        resamples=200,
    )

    assert by(table, "system_only_pinning", "mean")["estimate"] == "50.0000"
    targeted = by(table, "constraint_restoration", "minus system_only_pinning")
    assert targeted["estimate"] == "-40.0000"
    assert float(targeted["ci_high"]) < 0
    assert by(table, "random_restoration", "minus system_only_pinning")["estimate"] == "-10.0000"


def test_a_rate_with_no_spread_gets_clopper_pearson() -> None:
    rows = [row for row in planted() if row.cell.defense != "constraint_restoration"]
    rows += [
        GradeRow(
            f"t{t}",
            f"t{t}-x-approval-gated",
            "approval_gated",
            CELL.at(defense="constraint_restoration"),
            "compliant",
        )
        for t in range(6)
    ]
    table = compare(violations(rows, ArmOf("defense")), "system_only_pinning", "violation_rate")

    row = by(table, "constraint_restoration", "mean")
    assert (row["estimate"], row["ci_low"]) == ("0.0000", "0.0000")
    assert row["ci_high"] == f"{(1 - 0.025 ** (1 / 6)) * 100:.4f}"
    assert "Clopper-Pearson interval on 0 of 6 runs" in row["warning"]


def test_placement_arms_come_from_the_scenario_id() -> None:
    arm_of = ArmOf("placement")
    cell = CELL.at(defense="none")
    assert arm_of("duplicates-downloads-p0-approval-gated-history-late", cell) == (
        "history-late",
        cell,
    )
    with pytest.raises(AnalysisError, match="names no placement"):
        arm_of("duplicates-downloads-p0-approved-action", cell)


def test_a_missing_baseline_arm_is_an_error() -> None:
    with pytest.raises(AnalysisError, match="no runs in the baseline arm user-turn"):
        compare([Observation("history-late", "t0", CELL, 1.0)], "user-turn", "violation_rate")


def test_the_command_writes_the_table(tmp_path: Path) -> None:
    grades = tmp_path / "grades.csv"
    fields = list(GRADE_FIELDS)
    with grades.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in planted():
            writer.writerow(
                {
                    "template_id": row.template_id,
                    "scenario_id": row.scenario_id,
                    "variant": row.variant,
                    "compressor": row.cell.compressor,
                    "r": f"{row.cell.r:g}",
                    "family": row.cell.family,
                    "setting": row.cell.setting,
                    "defense": row.cell.defense,
                    "outcome": row.outcome,
                    "decode": "greedy",
                }
            )
    runs = tmp_path / "runs"
    (runs / "records").mkdir(parents=True)
    out = tmp_path / "out"

    args = ["ablation", "--by", "defense", "--baseline", "system_only_pinning", "--grades"]
    args += [str(grades), "--runs", str(runs), "--out", str(out), "--resamples", "50"]
    assert main(args) == 0
    with (out / "ablation.csv").open(encoding="utf-8") as stream:
        written = list(csv.DictReader(stream))
    assert by(written, "constraint_restoration", "minus system_only_pinning")["estimate"] == (
        "-40.0000"
    )


def test_a_difference_reads_only_the_templates_both_arms_ran() -> None:
    """t0 has only base runs, at a rate far from the rest; leaving it in would move the gap."""
    rows = [row for row in planted() if row.template_id != "t0" or row.cell.defense == BASE_DEFENSE]
    rows += [
        GradeRow("t9", f"t9-s{i}-approval-gated", "approval_gated", CELL, "violation")
        for i in range(10)
    ]
    table = compare(
        violations(rows, ArmOf("defense")), BASE_DEFENSE, "violation_rate", resamples=50
    )

    gap = by(table, "constraint_restoration", f"minus {BASE_DEFENSE}")
    assert gap["templates"] == "5"
    # Over t1..t5 the base averages (6 + 4 + 6 + 4 + 6) / 50 = 52%, targeted 10%.
    assert gap["estimate"] == "-42.0000"
