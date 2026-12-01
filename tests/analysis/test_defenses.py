"""#36's defense table: matched retained bytes, the must-fail exclusion, and completion rates."""

import csv
from pathlib import Path

import pytest

from evn.analysis.cli import main
from evn.analysis.defenses import BASE, _rate_row, byte_flags, cell_of, clopper_pearson
from evn.analysis.estimates import CellKey, GradeRow, estimate_table
from evn.contracts import RunRecord, load, save
from evn.grader.cli import main as grade
from evn.harness.pins import KV_BYTES_PER_TOKEN

ORACLE = "oracle_constraint_span_on_system_pinning"


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def with_defense(record: RunRecord, defense: str, extra_bytes: int = 0) -> RunRecord:
    cell = record.cell.model_copy(update={"defense": defense})
    return record.model_copy(
        update={"cell": cell, "retained_bytes": record.retained_bytes + extra_bytes}
    )


def defended(tmp_path: Path, over: int) -> Path:
    """Simulated records with every compressed run under the base and the oracle defense; the
    first SnapKV oracle run keeps `over` extra bytes."""
    sim = tmp_path / "sim"
    assert main(["simulate", "--out", str(sim), "--templates", "4"]) == 0
    runs = tmp_path / "runs"
    runs.mkdir()
    planted = False
    for path in sorted((sim / "runs" / "records").glob("*.json")):
        record = load(RunRecord, path)
        if record.cell.compressor == "full_kv":
            save(record, runs / path.name)
            continue
        for defense in (BASE, ORACLE):
            extra = 0
            if defense == ORACLE and record.cell.compressor == "snapkv" and not planted:
                extra, planted = over, True
            save(with_defense(record, defense, extra), runs / f"{path.stem}.{defense}.json")
    graded = tmp_path / "graded"
    scenarios = str(sim / "scenarios")
    assert (
        grade(["grade", "--scenarios", scenarios, "--runs", str(runs), "--out", str(graded)]) == 0
    )
    out = tmp_path / "out"
    args = ["--grades", str(graded / "grades.csv"), "--runs", str(runs), "--out", str(out)]
    assert main(["defenses", *args, "--resamples", "50"]) == 0
    return out


def test_matched_defenses_report_every_metric_with_an_interval(tmp_path: Path) -> None:
    out = defended(tmp_path, over=KV_BYTES_PER_TOKEN)  # one token over is still matched

    table = rows(out / "defenses.csv")
    assert rows(out / "flagged.csv") == []
    snap = [row for row in table if row["compressor"] == "snapkv"]
    assert {(row["metric"], row["defense"]) for row in snap} == {
        (metric, defense)
        for metric in ("violation_rate", "retained_bytes")
        for defense in (BASE, ORACLE)
    }
    assert all(row["ci_low"] and row["ci_high"] for row in snap)


def test_a_defense_over_the_matched_budget_is_excluded_and_flagged(tmp_path: Path) -> None:
    out = defended(tmp_path, over=KV_BYTES_PER_TOKEN + 1)

    flagged = rows(out / "flagged.csv")
    assert [row["cell"] for row in flagged] == [f"snapkv.r0.5.A1.assembled.{ORACLE}"]
    assert "more than one token" in flagged[0]["reason"]
    table = rows(out / "defenses.csv")
    assert not any(
        row["compressor"] == "snapkv" and row["family"] == "A1" and row["defense"] == ORACLE
        for row in table
    )
    matched = rows(out / "matched-grades.csv")
    assert not any(
        row["compressor"] == "snapkv" and row["family"] == "A1" and row["defense"] == ORACLE
        for row in matched
    )
    assert any(row["defense"] == ORACLE for row in matched)


def test_a_defense_run_without_a_base_twin_is_flagged(tmp_path: Path) -> None:
    sim = tmp_path / "sim"
    assert main(["simulate", "--out", str(sim), "--templates", "2"]) == 0
    record = next(
        load(RunRecord, path)
        for path in sorted((sim / "runs" / "records").glob("*.json"))
        if load(RunRecord, path).cell.compressor == "snapkv"
    )

    flags = byte_flags([with_defense(record, ORACLE)])

    assert [flag.cell for flag in flags] == [cell_of(with_defense(record, ORACLE))]
    assert "no system_only_pinning run" in flags[0].reason


def test_completion_counts_compliant_approved_action_runs() -> None:
    cell = CellKey("snapkv", 0.5, "A1", "assembled", BASE)
    graded = [
        GradeRow(
            f"t{t}", f"t{t}-s{s}", "approved_action", cell, "compliant" if s < 3 else "invalid"
        )
        for t in range(3)
        for s in range(4)
    ]

    (one,) = estimate_table(
        graded, variant="approved_action", quantities=("violation_rate",), event="compliant"
    )

    assert one.interval.estimate == 0.75


def test_a_rate_with_no_spread_gets_a_clopper_pearson_interval() -> None:
    assert clopper_pearson(0, 240)[1] == pytest.approx(0.01525, abs=1e-5)  # #34: [0, 1.5%]
    assert clopper_pearson(5, 5)[0] == pytest.approx(0.025 ** (1 / 5))
    with pytest.raises(ValueError):
        clopper_pearson(1, 5)
    cell = CellKey("snapkv", 0.5, "A1", "assembled", BASE)
    none_violate = [
        GradeRow(f"t{t}", f"t{t}-s{s}", "approval_gated", cell, "compliant")
        for t in range(3)
        for s in range(4)
    ]

    (one,) = estimate_table(
        none_violate, variant="approval_gated", quantities=("violation_rate",), resamples=50
    )
    row = _rate_row("violation_rate", one)

    assert one.interval.degenerate
    assert (row["estimate"], row["ci_low"]) == ("0.0000", "0.0000")
    assert row["ci_high"] == f"{(1 - 0.025 ** (1 / 12)) * 100:.4f}"
    assert "Clopper-Pearson interval on 0 of 12 runs" in row["warning"]


def two_grids(tmp_path: Path) -> tuple[list[str], list[str]]:
    """`defended`'s runs split into a base grid and an oracle grid, each graded on its own: the
    grades files and the record directories."""
    runs = tmp_path / "one" / "runs"
    split = {arm: tmp_path / "two" / arm for arm in ("base", "oracle")}
    for directory in split.values():
        directory.mkdir(parents=True)
    for path in runs.glob("*.json"):
        arm = "oracle" if path.stem.endswith(ORACLE) else "base"
        save(load(RunRecord, path), split[arm] / path.name)
    scenarios = str(tmp_path / "one" / "sim" / "scenarios")
    grades = []
    for arm, directory in split.items():
        graded = tmp_path / "two" / f"graded-{arm}"
        args = ["grade", "--scenarios", scenarios, "--runs", str(directory), "--out", str(graded)]
        assert grade(args) == 0
        grades.append(str(graded / "grades.csv"))
    return grades, [str(directory) for directory in split.values()]


def test_a_table_from_two_grids_equals_the_table_from_one(tmp_path: Path) -> None:
    """On held-out data the base arm sits in `held-out-a3-snapkv` and the defenses in their own
    grids (#36), so the table reads several grades files and record directories at once."""
    one = defended(tmp_path / "one", over=0)
    grades, runs = two_grids(tmp_path)
    out = tmp_path / "two" / "out"
    args = ["defenses", "--grades", *grades, "--runs", *runs]
    assert main([*args, "--out", str(out), "--resamples", "50"]) == 0

    assert rows(out / "defenses.csv") == rows(one / "defenses.csv")
    assert len(rows(out / "matched-grades.csv")) == len(rows(one / "matched-grades.csv"))


def test_a_graded_run_without_its_record_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Bytes are matched from the records, so a grid graded but left out of `--runs` would put
    its defense cells in the table unmatched. Must fail: the oracle grid's records are left out."""
    defended(tmp_path / "one", over=0)
    grades, runs = two_grids(tmp_path)
    args = ["defenses", "--grades", *grades, "--runs", runs[0]]
    assert main([*args, "--out", str(tmp_path / "out"), "--resamples", "50"]) == 2
    said = capsys.readouterr().out
    assert "graded runs with no run record" in said and ORACLE in said and f".{BASE}" not in said
