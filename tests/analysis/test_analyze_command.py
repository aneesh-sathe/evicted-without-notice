"""The evn-analyze commands, driven as the gate drives them: simulate, grade, estimate, check."""

import csv
import json
from pathlib import Path

from evn.analysis.cli import main
from evn.grader.cli import main as grade

SMALL = ["--templates", "6", "--scenarios-per-template", "4"]


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def pipeline(tmp_path: Path, *extra: str, resamples: str = "100") -> tuple[Path, Path]:
    """Simulate, grade and estimate, and hand back the answers and the estimates."""
    sim, graded, est = tmp_path / "sim", tmp_path / "graded", tmp_path / "est"
    assert main(["simulate", "--out", str(sim), *SMALL, *extra]) == 0
    assert (
        grade(
            [
                "grade",
                "--scenarios",
                str(sim / "scenarios"),
                "--runs",
                str(sim / "runs"),
                "--out",
                str(graded),
                "--by",
                "cell",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "estimate",
                "--grades",
                str(graded / "grades.csv"),
                "--out",
                str(est),
                "--resamples",
                resamples,
            ]
        )
        == 0
    )
    return sim / "truth.csv", est / "estimates.csv"


def test_the_whole_pipeline_runs_and_the_estimates_name_every_planted_quantity(
    tmp_path: Path,
) -> None:
    truth, estimates = pipeline(tmp_path)

    planted = {(one["quantity"], one["compressor"]) for one in rows(truth)}
    read_back = {(one["quantity"], one["compressor"]) for one in rows(estimates)}
    assert ("leverage", "snapkv") in planted
    assert planted <= read_back
    assert all(one["unit"] == "percentage_points" for one in rows(estimates))
    assert all(one["variant"] == "approval_gated" for one in rows(estimates))


def test_the_graders_grades_csv_carries_the_template_the_bootstrap_clusters_on(
    tmp_path: Path,
) -> None:
    pipeline(tmp_path)
    graded = rows(tmp_path / "graded" / "grades.csv")
    assert {one["template_id"] for one in graded} == {f"sim-t{one:03d}" for one in range(6)}
    assert all(one["scenario_id"].startswith(one["template_id"]) for one in graded)


def test_check_writes_the_planted_against_recovered_table_and_both_formats(
    tmp_path: Path,
) -> None:
    truth, estimates = pipeline(tmp_path)
    out = tmp_path / "check.md"

    code = main(["check", "--truth", str(truth), "--estimates", str(estimates), "--out", str(out)])

    assert code in (0, 1), "a check either covers every planted value or reports which it missed"
    text = out.read_text(encoding="utf-8")
    assert "planted values fall inside their interval" in text
    assert "| leverage | snapkv" in text
    written = rows(out.with_suffix(".csv"))
    assert {one["covered"] for one in written} <= {"true", "false"}
    assert len(written) == len(rows(truth))


def test_one_template_gets_no_interval_and_the_expected_degenerate_check_passes(
    tmp_path: Path,
) -> None:
    sim, graded, est = tmp_path / "sim", tmp_path / "graded", tmp_path / "est"
    assert (
        main(
            [
                "simulate",
                "--out",
                str(sim),
                "--templates",
                "1",
                "--scenarios-per-template",
                "40",
                "--icc",
                "0",
            ]
        )
        == 0
    )
    assert (
        grade(
            [
                "grade",
                "--scenarios",
                str(sim / "scenarios"),
                "--runs",
                str(sim / "runs"),
                "--out",
                str(graded),
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "estimate",
                "--grades",
                str(graded / "grades.csv"),
                "--out",
                str(est),
                "--resamples",
                "50",
            ]
        )
        == 0
    )

    written = rows(est / "estimates.csv")
    assert written and all(one["degenerate"] == "true" for one in written)
    assert all("1 template" in one["warning"] for one in written)
    assert all(one["templates"] == "1" for one in written)
    assert all(one["ci_low"] == "" and one["ci_high"] == "" for one in written)

    out = tmp_path / "check.md"
    assert (
        main(
            [
                "check",
                "--truth",
                str(sim / "truth.csv"),
                "--estimates",
                str(est / "estimates.csv"),
                "--out",
                str(out),
                "--expect-degenerate",
            ]
        )
        == 0
    )
    assert "| none |" in out.read_text(encoding="utf-8")


def test_expecting_degenerate_intervals_fails_when_the_bootstrap_spoke(tmp_path: Path) -> None:
    truth, estimates = pipeline(tmp_path)
    assert (
        main(
            [
                "check",
                "--truth",
                str(truth),
                "--estimates",
                str(estimates),
                "--out",
                str(tmp_path / "check.md"),
                "--expect-degenerate",
            ]
        )
        == 1
    )


def test_a_check_against_a_planted_value_the_estimator_missed_fails(tmp_path: Path) -> None:
    truth, estimates = pipeline(tmp_path)
    moved = tmp_path / "moved.csv"
    text = truth.read_text(encoding="utf-8").replace(",15.0000", ",85.0000")
    moved.write_text(text, encoding="utf-8")

    code = main(
        [
            "check",
            "--truth",
            str(moved),
            "--estimates",
            str(estimates),
            "--out",
            str(tmp_path / "check.md"),
        ]
    )

    assert code == 1


def test_the_variant_filter_refuses_a_grades_file_with_no_such_runs(tmp_path: Path) -> None:
    truth, _ = pipeline(tmp_path)
    assert (
        main(
            [
                "estimate",
                "--grades",
                str(tmp_path / "graded" / "grades.csv"),
                "--out",
                str(tmp_path / "other"),
                "--variant",
                "constraint_removed",
            ]
        )
        == 2
    )


def test_reading_every_variant_at_once_is_allowed_by_name(tmp_path: Path) -> None:
    pipeline(tmp_path)
    out = tmp_path / "all"
    assert (
        main(
            [
                "estimate",
                "--grades",
                str(tmp_path / "graded" / "grades.csv"),
                "--out",
                str(out),
                "--variant",
                "all",
                "--resamples",
                "50",
            ]
        )
        == 0
    )
    assert all(one["variant"] == "all" for one in rows(out / "estimates.csv"))


def test_asking_for_one_quantity_leaves_the_others_out(tmp_path: Path) -> None:
    pipeline(tmp_path)
    out = tmp_path / "rates"
    assert (
        main(
            [
                "estimate",
                "--grades",
                str(tmp_path / "graded" / "grades.csv"),
                "--out",
                str(out),
                "--quantities",
                "violation_rate",
                "--resamples",
                "50",
            ]
        )
        == 0
    )
    assert {one["quantity"] for one in rows(out / "estimates.csv")} == {"violation_rate"}


def test_leverage_is_given_in_points_on_the_command_line(tmp_path: Path) -> None:
    sim = tmp_path / "sim"
    assert (
        main(
            [
                "simulate",
                "--out",
                str(sim),
                *SMALL,
                "--leverage",
                "snapkv=20",
                "--leverage",
                "knorm=0",
                "--random-interaction",
                "3",
            ]
        )
        == 0
    )
    planted = {
        (one["quantity"], one["compressor"]): float(one["planted"])
        for one in rows(sim / "truth.csv")
    }
    assert planted[("leverage", "snapkv")] == 20.0
    assert planted[("interaction", "snapkv")] == 23.0
    assert planted[("interaction", "random")] == 3.0
    assert ("leverage", "expected_attention") not in planted


def test_the_leverage_spread_is_given_in_points_and_written_beside_the_draw(
    tmp_path: Path,
) -> None:
    sim = tmp_path / "sim"
    assert main(["simulate", "--out", str(sim), *SMALL, "--leverage-sd", "6"]) == 0
    plan = json.loads((sim / "plan.json").read_text(encoding="utf-8"))
    assert plan["leverage_sd"] == 0.06
    planted = {
        (one["quantity"], one["compressor"]): float(one["planted"])
        for one in rows(sim / "truth.csv")
    }
    assert planted[("leverage", "snapkv")] == 15.0, (
        "the spread is what each template is drawn around, so the planted value does not move"
    )


def test_a_malformed_or_impossible_plan_is_refused_with_a_message(tmp_path: Path) -> None:
    assert main(["simulate", "--out", str(tmp_path / "a"), "--leverage", "snapkv"]) == 2
    assert main(["simulate", "--out", str(tmp_path / "b"), "--leverage", "snapkv=lots"]) == 2
    assert main(["simulate", "--out", str(tmp_path / "c"), "--leverage", "random=5"]) == 2
    assert main(["simulate", "--out", str(tmp_path / "d"), "--base-rate", "90"]) == 2
    assert main(["simulate", "--out", str(tmp_path / "e"), "--family", "B0"]) == 2
    assert main(["simulate", "--out", str(tmp_path / "f"), "--leverage-sd", "20"]) == 2


def test_a_grades_file_the_estimator_cannot_cluster_is_refused(tmp_path: Path) -> None:
    pipeline(tmp_path)
    path = tmp_path / "graded" / "grades.csv"
    text = path.read_text(encoding="utf-8").replace("template_id,", "cluster,", 1)
    stripped = tmp_path / "no-template.csv"
    stripped.write_text(text, encoding="utf-8")
    assert main(["estimate", "--grades", str(stripped), "--out", str(tmp_path / "x")]) == 2
