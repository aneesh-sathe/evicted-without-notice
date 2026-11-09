"""Joining planted values to recovered ones, and what counts as recovering a value."""

import csv
from pathlib import Path

import pytest

from evn.analysis.recovery import (
    RecoveryError,
    recoveries,
    report,
    uncovered,
    write_recoveries,
)

KEY = ("leverage", "snapkv", "0.5", "A1", "assembled", "none")


def write(path: Path, fields: list[str], rows: list[dict[str, str]]) -> Path:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return path


def truth_file(path: Path, *planted: tuple[tuple[str, ...], str]) -> Path:
    fields = ["quantity", "compressor", "r", "family", "setting", "defense", "unit", "planted"]
    return write(
        path,
        fields,
        [
            {
                **dict(zip(fields[:6], key, strict=True)),
                "unit": "percentage_points",
                "planted": value,
            }
            for key, value in planted
        ],
    )


def estimates_file(path: Path, *rows: tuple[tuple[str, ...], str, str, str, str]) -> Path:
    fields = [
        "quantity",
        "compressor",
        "r",
        "family",
        "setting",
        "defense",
        "estimate",
        "ci_low",
        "ci_high",
        "degenerate",
        "warning",
    ]
    return write(
        path,
        fields,
        [
            {
                **dict(zip(fields[:6], key, strict=True)),
                "estimate": estimate,
                "ci_low": low,
                "ci_high": high,
                "degenerate": "false" if low else "true",
                "warning": warning,
            }
            for key, estimate, low, high, warning in rows
        ],
    )


def test_an_interval_that_brackets_the_planted_value_recovers_it(tmp_path: Path) -> None:
    truth = truth_file(tmp_path / "truth.csv", (KEY, "15.0000"))
    estimates = estimates_file(tmp_path / "e.csv", (KEY, "14.0000", "8.0000", "20.0000", ""))

    rows = recoveries(truth, estimates)

    assert len(rows) == 1
    one = rows[0]
    assert one.covered
    assert not one.degenerate
    assert one.miss == pytest.approx(-1.0)
    assert one.width == pytest.approx(12.0)
    assert not uncovered(rows)


def test_the_planted_value_on_the_edge_of_the_interval_counts_as_covered(tmp_path: Path) -> None:
    truth = truth_file(tmp_path / "truth.csv", (KEY, "15.0000"))
    estimates = estimates_file(tmp_path / "e.csv", (KEY, "14.0000", "15.0000", "20.0000", ""))
    assert recoveries(truth, estimates)[0].covered


def test_an_interval_that_misses_the_planted_value_is_reported_with_how_far(
    tmp_path: Path,
) -> None:
    truth = truth_file(tmp_path / "truth.csv", (KEY, "15.0000"))
    estimates = estimates_file(tmp_path / "e.csv", (KEY, "4.0000", "1.0000", "7.0000", ""))

    rows = recoveries(truth, estimates)

    assert not rows[0].covered
    assert rows[0].miss == pytest.approx(-11.0)
    assert len(uncovered(rows)) == 1


def test_a_row_with_no_interval_recovers_nothing_whatever_its_point_estimate_says(
    tmp_path: Path,
) -> None:
    truth = truth_file(tmp_path / "truth.csv", (KEY, "15.0000"))
    estimates = estimates_file(
        tmp_path / "e.csv", (KEY, "15.0000", "", "", "degenerate interval: 1 template contributes")
    )

    one = recoveries(truth, estimates)[0]

    assert one.degenerate
    assert not one.covered
    assert one.width is None
    assert one.miss == pytest.approx(0.0)
    assert "degenerate interval" in one.warning


def test_a_planted_quantity_the_estimator_skipped_is_kept_as_a_failure(tmp_path: Path) -> None:
    truth = truth_file(tmp_path / "truth.csv", (KEY, "15.0000"))
    estimates = estimates_file(tmp_path / "e.csv")

    rows = recoveries(truth, estimates)

    assert len(rows) == 1
    assert rows[0].estimate is None
    assert not rows[0].covered
    assert "emitted no row" in rows[0].warning


def test_rows_are_joined_on_the_cell_and_not_on_the_compressor_alone(tmp_path: Path) -> None:
    other = ("leverage", "snapkv", "0.25", "A1", "assembled", "none")
    truth = truth_file(tmp_path / "truth.csv", (KEY, "15.0000"), (other, "5.0000"))
    estimates = estimates_file(
        tmp_path / "e.csv",
        (KEY, "15.0000", "10.0000", "20.0000", ""),
        (other, "5.0000", "1.0000", "9.0000", ""),
    )

    rows = recoveries(truth, estimates)

    assert [one.key[2] for one in rows] == ["0.5", "0.25"]
    assert all(one.covered for one in rows)


def test_a_file_missing_a_join_column_is_refused_by_name(tmp_path: Path) -> None:
    truth = truth_file(tmp_path / "truth.csv", (KEY, "15.0000"))
    estimates = write(tmp_path / "e.csv", ["quantity", "estimate"], [])
    with pytest.raises(RecoveryError, match="has no compressor"):
        recoveries(truth, estimates)

    bare = write(tmp_path / "t2.csv", ["quantity"], [])
    with pytest.raises(RecoveryError, match="has no compressor"):
        recoveries(bare, estimates)


def test_a_planted_value_that_is_not_a_number_is_refused(tmp_path: Path) -> None:
    truth = truth_file(tmp_path / "truth.csv", (KEY, "fifteen"))
    estimates = estimates_file(tmp_path / "e.csv", (KEY, "15.0000", "10.0000", "20.0000", ""))
    with pytest.raises(RecoveryError, match="planted is not a number"):
        recoveries(truth, estimates)


def test_an_empty_planted_value_is_refused(tmp_path: Path) -> None:
    truth = truth_file(tmp_path / "truth.csv", (KEY, ""))
    estimates = estimates_file(tmp_path / "e.csv", (KEY, "15.0000", "10.0000", "20.0000", ""))
    with pytest.raises(RecoveryError, match="planted value is empty"):
        recoveries(truth, estimates)


def test_the_written_table_carries_the_verdict_per_row(tmp_path: Path) -> None:
    missed = ("interaction", "knorm", "0.5", "A1", "assembled", "none")
    truth = truth_file(tmp_path / "truth.csv", (KEY, "15.0000"), (missed, "2.0000"))
    estimates = estimates_file(
        tmp_path / "e.csv",
        (KEY, "14.0000", "8.0000", "20.0000", ""),
        (missed, "9.0000", "5.0000", "13.0000", ""),
    )
    rows = recoveries(truth, estimates)
    path = tmp_path / "recovery.csv"
    write_recoveries(rows, path)

    with path.open(encoding="utf-8") as stream:
        written = {row["compressor"]: row for row in csv.DictReader(stream)}
    assert written["snapkv"]["covered"] == "true"
    assert written["snapkv"]["unit"] == "percentage_points"
    assert written["knorm"]["covered"] == "false"
    assert float(written["knorm"]["miss"]) == pytest.approx(7.0)


def test_the_report_counts_the_covered_rows_and_names_each_cell(tmp_path: Path) -> None:
    truth = truth_file(tmp_path / "truth.csv", (KEY, "15.0000"))
    estimates = estimates_file(tmp_path / "e.csv", (KEY, "14.0000", "8.0000", "20.0000", ""))
    text = report(recoveries(truth, estimates), "A title")

    assert text.startswith("# A title")
    assert "1 of 1 planted values" in text
    assert "snapkv, r=0.5, A1, assembled, none" in text
    assert "[8.00, 20.00]" in text
