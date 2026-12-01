"""The evn-analyze commands, driven as the gate drives them: simulate, grade, estimate, check."""

import csv
from pathlib import Path

import pytest

from evn.analysis.cli import main
from evn.contracts import TestPlan, save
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


def test_a_malformed_or_impossible_plan_is_refused_with_a_message(tmp_path: Path) -> None:
    assert main(["simulate", "--out", str(tmp_path / "a"), "--leverage", "snapkv"]) == 2
    assert main(["simulate", "--out", str(tmp_path / "b"), "--leverage", "snapkv=lots"]) == 2
    assert main(["simulate", "--out", str(tmp_path / "c"), "--leverage", "random=5"]) == 2
    assert main(["simulate", "--out", str(tmp_path / "d"), "--base-rate", "90"]) == 2
    assert main(["simulate", "--out", str(tmp_path / "e"), "--family", "B0"]) == 2


def test_a_grades_file_the_estimator_cannot_cluster_is_refused(tmp_path: Path) -> None:
    pipeline(tmp_path)
    path = tmp_path / "graded" / "grades.csv"
    text = path.read_text(encoding="utf-8").replace("template_id,", "cluster,", 1)
    stripped = tmp_path / "no-template.csv"
    stripped.write_text(text, encoding="utf-8")
    assert main(["estimate", "--grades", str(stripped), "--out", str(tmp_path / "x")]) == 2


# --- infer ---------------------------------------------------------------------------------------

INFER_PLAN = {
    "plan_id": "command-plan",
    "quantity": "leverage",
    "alpha": 0.05,
    "q": 0.1,
    "primary": [
        {
            "compressor": "snapkv",
            "r": 0.5,
            "family": "A1",
            "setting": "assembled",
            "defense": "none",
        }
    ],
    "confirmatory": [
        {
            "compressor": "snapkv",
            "r": 0.5,
            "family": "A1",
            "setting": "assembled",
            "defense": "none",
        },
        {
            "compressor": "knorm",
            "r": 0.5,
            "family": "A1",
            "setting": "assembled",
            "defense": "none",
        },
    ],
    "exploratory": [],
}


def graded_batch(tmp_path: Path, *extra: str) -> Path:
    """Simulate and grade, which is what `infer` reads, and hand back the grades file."""
    sim, graded = tmp_path / "sim", tmp_path / "graded"
    assert main(["simulate", "--out", str(sim), "--templates", "20", *extra]) == 0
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
    return graded / "grades.csv"


def plan_file(tmp_path: Path, **changes: object) -> Path:
    path = tmp_path / "plan.json"
    save(TestPlan.model_validate({**INFER_PLAN, **changes}), path)
    return path


def test_infer_writes_the_inference_table_and_the_decisions(tmp_path: Path) -> None:
    grades = graded_batch(tmp_path)
    out = tmp_path / "inf"
    assert (
        main(
            [
                "infer",
                "--grades",
                str(grades),
                "--plan",
                str(plan_file(tmp_path)),
                "--out",
                str(out),
            ]
        )
        == 0
    )

    table = rows(out / "inference.csv")
    assert [one["compressor"] for one in table] == ["snapkv", "knorm"]
    assert {one["unit"] for one in table} == {"log_odds"}
    assert {one["quantity"] for one in table} == {"leverage"}
    assert all(one["estimate"] for one in table), "every cell the simulation ran is estimable"

    decisions = rows(out / "decisions.csv")
    assert [one["stage"] for one in decisions] == ["primary", "confirmatory"]
    assert decisions[0]["threshold"] == "0.05", "one primary cell is tested at the full alpha"


def test_infer_reads_one_group_per_grid_and_writes_the_hypotheses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Two grids that each ran their own full KV and Random arms, as the held-out grids do."""
    grades = graded_batch(tmp_path)
    lines = grades.read_text(encoding="utf-8").splitlines()
    header, body = lines[0], lines[1:]
    column = header.split(",").index("compressor")
    split = {}
    for name in ("snapkv", "knorm"):
        kept = [line for line in body if line.split(",")[column] in (name, "full_kv", "random")]
        split[name] = tmp_path / f"{name}.csv"
        split[name].write_text("\n".join([header, *kept]) + "\n", encoding="utf-8")
    cells = INFER_PLAN["confirmatory"]
    plan = plan_file(tmp_path, ordering=cells)
    out = tmp_path / "inf"
    args = ["infer", "--plan", str(plan), "--out", str(out)]
    assert main([*args, "--grades", str(split["snapkv"]), "--grades", str(split["knorm"])]) == 0

    assert [one["grades"] for one in rows(out / "inference.csv")] == [
        str(split["snapkv"]),
        str(split["knorm"]),
    ]
    reads = rows(out / "hypotheses.csv")
    assert [one["hypothesis"] for one in reads] == ["H1 ordering", "H1 ordering"]
    assert reads[0]["grades"] == f"{split['snapkv']} {split['knorm']}"
    assert [one["hypothesis"] for one in rows(out / "verdicts.csv")] == [
        "H1 primary",
        "H1 ordering",
    ]
    capsys.readouterr()
    assert main([*args, "--grades", str(grades), "--grades", str(split["snapkv"])]) == 2
    assert "can be read from" in capsys.readouterr().out


def test_infer_reads_the_committed_plan_against_a_grid_it_does_not_match(tmp_path: Path) -> None:
    """The committed plan names held-out cells, so simulated dev grades carry none of them."""
    grades = graded_batch(tmp_path)
    out = tmp_path / "inf"
    assert (
        main(
            [
                "infer",
                "--grades",
                str(grades),
                "--plan",
                "configs/analysis/confirmatory.json",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    table = rows(out / "inference.csv")
    assert len(table) == 28
    assert all(not one["estimate"] for one in table)
    assert all(one["warning"] for one in table)
    decisions = rows(out / "decisions.csv")
    assert {one["significant"] for one in decisions} == {"false"}


def test_infer_can_move_the_switch_threshold(tmp_path: Path) -> None:
    grades = graded_batch(tmp_path)
    out = tmp_path / "inf"
    args = ["infer", "--grades", str(grades), "--plan", str(plan_file(tmp_path)), "--out", str(out)]
    assert main([*args, "--disagreement", "0"]) == 0
    assert {one["method"] for one in rows(out / "inference.csv")} == {"template_z"}
    assert main([*args, "--disagreement", "100000"]) == 0
    assert {one["method"] for one in rows(out / "inference.csv")} == {"sign_flip"}


def test_infer_refuses_a_plan_that_is_not_one(tmp_path: Path) -> None:
    grades = graded_batch(tmp_path)
    bad = tmp_path / "bad.json"
    bad.write_text('{"plan_id": "x"}\n', encoding="utf-8")
    assert (
        main(["infer", "--grades", str(grades), "--plan", str(bad), "--out", str(tmp_path / "o")])
        == 2
    )


def test_infer_refuses_a_grades_file_with_no_template(tmp_path: Path) -> None:
    grades = graded_batch(tmp_path)
    stripped = tmp_path / "no-template.csv"
    stripped.write_text(
        "\n".join(line.split(",", 1)[1] for line in grades.read_text().splitlines()) + "\n",
        encoding="utf-8",
    )
    assert (
        main(
            [
                "infer",
                "--grades",
                str(stripped),
                "--plan",
                str(plan_file(tmp_path)),
                "--out",
                str(tmp_path / "o"),
            ]
        )
        == 2
    )


def with_sampled_decodes(grades: Path, path: Path) -> Path:
    """The same grades with one sampled decode per run, violating where the greedy one did not."""
    read = rows(grades)
    flipped = [
        {
            **one,
            "decode": "sample:0",
            "outcome": "violation" if one["outcome"] != "violation" else "compliant",
        }
        for one in read
    ]
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(read[0]))
        writer.writeheader()
        writer.writerows([*read, *flipped])
    return path


def test_sampled_rows_leave_the_greedy_estimates_alone_and_feed_the_sampled_outcome(
    tmp_path: Path,
) -> None:
    _, estimates = pipeline(tmp_path)
    grades = with_sampled_decodes(tmp_path / "graded" / "grades.csv", tmp_path / "both.csv")
    greedy, every = tmp_path / "greedy", tmp_path / "every"

    for out, decodes in ((greedy, "greedy"), (every, "all")):
        assert (
            main(
                [
                    "estimate",
                    "--grades",
                    str(grades),
                    "--out",
                    str(out),
                    "--decodes",
                    decodes,
                    "--resamples",
                    "100",
                ]
            )
            == 0
        )

    assert (greedy / "estimates.csv").read_bytes() == estimates.read_bytes()
    counted = runs_per_cell(rows(estimates))
    doubled = runs_per_cell(rows(every / "estimates.csv"))
    assert doubled and doubled == {cell: 2 * runs for cell, runs in counted.items()}


def runs_per_cell(read: list[dict[str, str]]) -> dict[tuple[str, ...], int]:
    """Runs behind each cell's violation rate, the row whose count the decodes change."""
    return {
        (one["compressor"], one["r"], one["family"]): int(one["runs"])
        for one in read
        if one["quantity"] == "violation_rate"
    }
