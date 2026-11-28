"""#36's defense table: matched retained bytes, the must-fail exclusion, and completion rates."""

import csv
from pathlib import Path

from evn.analysis.cli import main
from evn.analysis.defenses import BASE, byte_flags, cell_of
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
