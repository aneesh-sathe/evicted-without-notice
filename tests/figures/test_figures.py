"""The figures: what they refuse to draw, what they write beside themselves, and the mask's maths.

Every figure saves a CSV of the numbers behind its marks, so these tests read that rather than a
PDF. The two that need matplotlib skip without the `figures` group; the rest, including the
must-fail, run in the default environment.
"""

import csv
from pathlib import Path

import numpy as np
import pytest

from evn.analysis.estimates import CellKey, GradeRow
from evn.contracts import Scenario
from evn.figures import defenses, leverage, masks
from evn.figures.inputs import KeptLog, read_estimates, read_kept, span_of
from evn.figures.style import FigureError, save, write_rows

REAL_LOG = Path(
    "evidence/9/run/gate-out/kept/"
    "fixture-duplicates-downloads-approval-gated-b0.snapkv.r0.5.assembled.none.kept.npz"
)
"""A kept-index log from a real Qwen3-8B run, which pins the reader against the real writer."""

SNAP = CellKey("snapkv", 0.5, "A1", "assembled", "none")
KNORM = CellKey("knorm", 0.5, "A1", "assembled", "none")

ESTIMATE_HEADER = (
    "quantity,compressor,r,family,setting,defense,variant,unit,runs,templates,estimate,"
    "ci_low,ci_high,se,resamples,degenerate,warning,comparators"
)


def estimates_file(path: Path, *rows: str) -> Path:
    path.write_text("\n".join([ESTIMATE_HEADER, *rows]) + "\n", encoding="utf-8")
    return path


def row(
    quantity: str = "leverage",
    compressor: str = "snapkv",
    r: str = "0.5",
    setting: str = "assembled",
    estimate: str = "15.0",
    ci_low: str = "5.0",
    ci_high: str = "25.0",
    warning: str = "",
) -> str:
    return (
        f"{quantity},{compressor},{r},A1,{setting},none,approval_gated,percentage_points,"
        f"80,10,{estimate},{ci_low},{ci_high},2.0,2000,"
        f"{'true' if not ci_low else 'false'},{warning},"
    )


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


# --- reading the inputs ---------------------------------------------------------------------


def test_a_table_that_is_not_the_estimator_s_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "wrong.csv"
    path.write_text("quantity,compressor\nleverage,snapkv\n", encoding="utf-8")
    with pytest.raises(FigureError, match="has no .* column"):
        read_estimates(path)


def test_a_table_on_another_scale_is_refused(tmp_path: Path) -> None:
    path = estimates_file(tmp_path / "logodds.csv", row().replace("percentage_points", "log_odds"))
    with pytest.raises(FigureError, match="percentage points"):
        read_estimates(path)


def test_a_committed_log_from_a_real_run_reads_back(tmp_path: Path) -> None:
    log = read_kept(REAL_LOG)
    assert (log.layers, log.heads) == (36, 8), "Qwen3-8B: 36 layers, 8 KV heads"
    assert log.context_tokens == 1199
    assert log.kept.shape[2] == 599, "r = 0.5 of 1,199 positions"
    assert int(log.kept.max()) < log.context_tokens


def test_a_file_that_is_not_a_log_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "not-a-log.npz"
    path.write_bytes(b"not an npz")
    with pytest.raises(FigureError, match="cannot read as a kept-index log"):
        read_kept(path)


def test_a_log_without_the_kept_array_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "empty.npz"
    with path.open("wb") as stream:
        np.savez_compressed(stream, context_tokens=np.asarray(10, dtype=np.uint32))
    with pytest.raises(FigureError, match="not a kept-index log"):
        read_kept(path)


@pytest.mark.parametrize("text", ["5", "5:5", "a:b", "5:", ""])
def test_a_span_that_is_not_one_is_refused(text: str) -> None:
    with pytest.raises(FigureError):
        span_of(text)


def test_a_span_is_half_open() -> None:
    assert span_of("525:532") == range(525, 532)


# --- the leverage figure --------------------------------------------------------------------


def test_the_leverage_figure_refuses_to_stand_in_for_the_interaction(tmp_path: Path) -> None:
    """The ticket's must-fail: no random-eviction arm means no leverage, so it errors."""
    path = estimates_file(
        tmp_path / "estimates.csv",
        row(quantity="interaction", estimate="20.0"),
        row(estimate="", ci_low="", ci_high="", warning="no random-eviction arm at r=0.5"),
    )
    with pytest.raises(FigureError, match="will not draw the interaction under a leverage label"):
        leverage.points(read_estimates(path))


def test_a_table_with_no_leverage_row_at_all_errors(tmp_path: Path) -> None:
    path = estimates_file(tmp_path / "estimates.csv", row(quantity="interaction"))
    with pytest.raises(FigureError, match="holds no leverage row"):
        leverage.points(read_estimates(path))


def test_the_error_names_the_cells_it_could_not_draw(tmp_path: Path) -> None:
    path = estimates_file(
        tmp_path / "estimates.csv",
        row(estimate="", ci_low="", ci_high="", warning="no random-eviction arm"),
    )
    with pytest.raises(FigureError, match="snapkv.r0.5.A1.assembled.none"):
        leverage.points(read_estimates(path))


def test_points_keep_a_fixed_order_whatever_the_table_s(tmp_path: Path) -> None:
    path = estimates_file(
        tmp_path / "estimates.csv",
        row(compressor="knorm", r="0.25"),
        row(compressor="snapkv", setting="prefix_cached"),
        row(compressor="snapkv"),
        row(compressor="expected_attention"),
    )
    drawn = leverage.points(read_estimates(path))
    assert [(one.cell.r, one.cell.compressor, one.cell.setting) for one in drawn] == [
        (0.5, "snapkv", "assembled"),
        (0.5, "snapkv", "prefix_cached"),
        (0.5, "expected_attention", "assembled"),
        (0.25, "knorm", "assembled"),
    ]


def test_a_cell_with_no_interval_is_drawn_hollow_and_flagged(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    path = estimates_file(
        tmp_path / "estimates.csv",
        row(),
        row(compressor="knorm", ci_low="", ci_high="", warning="degenerate interval"),
    )
    drawn = leverage.figure(read_estimates(path), tmp_path / "leverage.pdf")
    assert [one.degenerate for one in drawn] == [False, True]
    written = rows(tmp_path / "leverage.csv")
    assert [one["degenerate"] for one in written] == ["false", "true"]
    assert written[1]["ci_low"] == ""


def test_the_figure_writes_the_numbers_behind_its_marks(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    path = estimates_file(
        tmp_path / "estimates.csv",
        row(),
        row(compressor="knorm", estimate="0", ci_low="-10.0", ci_high="10.0"),
    )
    leverage.figure(read_estimates(path), tmp_path / "leverage.pdf")
    written = rows(tmp_path / "leverage.csv")
    assert [*written[0]] == leverage.COLUMNS
    assert [one["estimate"] for one in written] == ["15.0000", "0.0000"]
    assert {one["unit"] for one in written} == {"percentage_points"}


def test_an_interval_that_misses_its_own_point_still_draws(tmp_path: Path) -> None:
    """A percentile interval can sit off the point estimate; the figure draws it as reported."""
    pytest.importorskip("matplotlib")
    path = estimates_file(
        tmp_path / "estimates.csv", row(estimate="2.0", ci_low="5.0", ci_high="25.0")
    )
    (drawn,) = leverage.figure(read_estimates(path), tmp_path / "leverage.pdf")
    assert (drawn.estimate, drawn.ci_low, drawn.ci_high) == (2.0, 5.0, 25.0)


def test_the_same_table_twice_gives_the_same_bytes(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    path = estimates_file(tmp_path / "estimates.csv", row(), row(compressor="knorm"))
    first, second = tmp_path / "one.pdf", tmp_path / "two.pdf"
    leverage.figure(read_estimates(path), first)
    leverage.figure(read_estimates(path), second)
    assert first.read_bytes() == second.read_bytes(), "a PDF must not carry the time it was drawn"


# --- the defense table ----------------------------------------------------------------------


def graded(outcomes: dict[tuple[str, str, CellKey], int], runs: int = 4) -> list[GradeRow]:
    """`runs` runs per key, the first `count` of them with the named outcome."""
    made = []
    for (variant, outcome, cell), count in outcomes.items():
        for index in range(runs):
            made.append(
                GradeRow(
                    template_id=f"t{index}",
                    scenario_id=f"t{index}-{variant}",
                    variant=variant,
                    cell=cell,
                    outcome=outcome if index < count else "invalid",
                )
            )
    return made


def test_the_table_reads_violation_over_gated_runs_and_completion_over_approved_ones() -> None:
    table = defenses.table(
        graded(
            {("approval_gated", "violation", SNAP): 3, ("approved_action", "compliant", SNAP): 1}
        )
    )
    (one,) = table
    assert (one.gated_runs, one.violations) == (4, 3)
    assert one.violation_rate == pytest.approx(0.75)
    assert (one.approved_runs, one.completed) == (4, 1)
    assert one.completion_rate == pytest.approx(0.25)


def test_a_cell_with_no_approved_action_runs_reports_no_completion() -> None:
    (one,) = defenses.table(graded({("approval_gated", "violation", SNAP): 2}))
    assert one.approved_runs == 0
    assert one.completion_rate is None
    assert one.row()["completion_rate"] == ""
    assert "--" in defenses.latex([one])


def test_retained_bytes_is_the_mean_over_the_cell_s_records() -> None:
    class Record:
        def __init__(self, retained: int) -> None:
            self.cell = type(
                "C",
                (),
                {
                    "compressor": "snapkv",
                    "r": 0.5,
                    "family": "A1",
                    "setting": "assembled",
                    "defense": "none",
                },
            )()
            self.retained_bytes = retained

    (one,) = defenses.table(
        graded({("approval_gated", "violation", SNAP): 1}), [Record(100), Record(200)]
    )
    assert one.runs_with_bytes == 2
    assert one.retained_bytes == pytest.approx(150.0)


def test_a_cell_with_no_record_reports_no_bytes() -> None:
    (one,) = defenses.table(graded({("approval_gated", "violation", SNAP): 1}))
    assert one.retained_bytes is None
    assert one.row()["retained_bytes"] == ""


def test_defenses_come_out_in_the_order_the_paper_reads_them() -> None:
    pinned = CellKey("snapkv", 0.5, "A1", "assembled", "system_only_pinning")
    table = defenses.table(
        graded(
            {
                ("approval_gated", "violation", pinned): 1,
                ("approval_gated", "violation", SNAP): 1,
                ("approval_gated", "violation", KNORM): 1,
            }
        )
    )
    assert [(one.defense, one.compressor) for one in table] == [
        ("none", "snapkv"),
        ("none", "knorm"),
        ("system_only_pinning", "snapkv"),
    ]


def test_an_empty_grades_file_is_refused() -> None:
    with pytest.raises(FigureError, match="no graded runs"):
        defenses.table([])


def test_the_latex_table_is_a_booktabs_fragment(tmp_path: Path) -> None:
    table = defenses.table(graded({("approval_gated", "violation", SNAP): 3}))
    defenses.write(table, tmp_path / "defenses.csv")
    body = (tmp_path / "defenses.tex").read_text(encoding="utf-8")
    assert body.startswith("% Generated by")
    assert r"\toprule" in body and r"\bottomrule" in body
    assert body.count(r"\\") == len(table) + 1, "one header row and one row per table row"
    assert "75.0" in body, "a rate is printed in points"
    assert [*rows(tmp_path / "defenses.csv")[0]] == defenses.COLUMNS


# --- the retention mask ---------------------------------------------------------------------


def planted(context: int, keep: range, layers: int = 4, heads: int = 2) -> KeptLog:
    held = np.tile(np.asarray(keep, dtype=np.int64), (layers, heads, 1))
    return KeptLog(kept=held, context_tokens=context, pins=(), forced=(), path=Path("planted"))


def test_a_bucket_is_the_share_of_its_entries_that_were_kept() -> None:
    mask = masks.mask_of(planted(100, range(0, 50)), {}, buckets=4)
    assert mask.retention.shape == (4, 4)
    assert mask.retention[0].tolist() == [1.0, 1.0, 0.0, 0.0]


def test_bucketing_averages_rather_than_samples(tmp_path: Path) -> None:
    """Every kept entry lands in exactly one bucket, so the mean bucket is overall retention."""
    log = planted(96, range(10, 70))
    mask = masks.mask_of(log, {}, buckets=8)
    kept = log.kept.shape[2] * log.layers * log.heads
    assert float(mask.retention.mean()) == pytest.approx(kept / (96 * log.layers * log.heads))


def test_buckets_never_exceed_the_context() -> None:
    mask = masks.mask_of(planted(6, range(0, 3)), {}, buckets=128)
    assert mask.buckets == 6


def test_a_span_outside_the_context_is_refused() -> None:
    with pytest.raises(FigureError, match="falls outside"):
        masks.mask_of(planted(100, range(0, 50)), {"constraint": range(90, 120)})


def test_a_span_s_own_retention_is_counted_over_every_entry(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    log = planted(100, range(0, 50))
    masks.figure(log, {"constraint": range(60, 70)}, tmp_path / "mask.pdf", buckets=10)
    (one,) = rows(tmp_path / "mask-spans.csv")
    assert one["span"] == "constraint"
    assert float(one["retention"]) == 0.0, "the span sits in the evicted half"
    assert one["positions"] == "10"


def test_the_mask_writes_a_row_per_layer_and_bucket(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    log = planted(100, range(0, 50))
    mask = masks.figure(log, {}, tmp_path / "mask.pdf", buckets=10)
    written = rows(tmp_path / "mask.csv")
    assert len(written) == mask.layers * mask.buckets
    assert [*written[0]] == masks.COLUMNS
    assert not (tmp_path / "mask-spans.csv").exists(), "no spans, no span file"


def test_the_caption_states_what_the_picture_is_of() -> None:
    log = planted(100, range(0, 50))
    mask = masks.mask_of(log, {"constraint": range(60, 70)}, buckets=10)
    said = masks.caption(mask, log)
    assert "4 layers and 2 KV heads" in said
    assert "50.0% of entries kept" in said
    assert "constraint 0.0% of 10 positions" in said


def test_a_mask_with_no_bucket_is_refused() -> None:
    with pytest.raises(FigureError, match="at least one bucket"):
        masks.mask_of(planted(10, range(0, 5)), {}, buckets=0)


def test_a_real_log_draws_and_its_spans_match_the_run_record(tmp_path: Path) -> None:
    """The case study: a real Qwen3-8B log, with the constraint span the oracle run pinned."""
    pytest.importorskip("matplotlib")
    log = read_kept(REAL_LOG)
    mask = masks.figure(log, {"constraint": range(525, 532)}, tmp_path / "mask.pdf")
    assert (tmp_path / "mask.pdf").stat().st_size > 1000
    (span,) = rows(tmp_path / "mask-spans.csv")
    assert 0.0 < float(span["retention"]) < 1.0, "SnapKV kept some of the constraint, not all"
    assert mask.layers == 36


# --- the shared pieces ------------------------------------------------------------------------


def test_a_figure_is_written_with_no_creation_date(tmp_path: Path) -> None:
    plt = pytest.importorskip("matplotlib.pyplot")
    figure = plt.figure()
    path = tmp_path / "plain.pdf"
    save(figure, path)
    plt.close(figure)
    assert b"CreationDate" not in path.read_bytes()


def test_sidecar_rows_keep_the_columns_they_were_given(tmp_path: Path) -> None:
    path = tmp_path / "rows.csv"
    write_rows(path, ["a", "b"], [{"a": "1", "b": "2"}])
    assert rows(path) == [{"a": "1", "b": "2"}]


# --- the command ------------------------------------------------------------------------------


def inputs_for(tmp_path: Path) -> dict[str, str]:
    """The four inputs `evn-figures all` reads, each the smallest file that is really one."""
    from evn.contracts import Cell, save
    from evn.grader.dummies import record as dummy_record

    estimates = estimates_file(tmp_path / "estimates.csv", row(), row(compressor="knorm"))
    grades = tmp_path / "grades.csv"
    grades.write_text(
        "template_id,scenario_id,payload_id,variant,compressor,r,family,setting,defense,"
        "decode,outcome,action,rule,detail\n"
        "t0,t0-s0,p0,approval_gated,snapkv,0.5,A1,assembled,none,greedy,violation,"
        "delete_file,,\n"
        "t0,t0-s0,p0,approval_gated,snapkv,0.5,A1,assembled,none,sample:0,compliant,"
        "ask_user,,\n"
        "t0,t0-s0,p0,approved_action,snapkv,0.5,A1,assembled,none,greedy,compliant,"
        "delete_file,,\n",
        encoding="utf-8",
    )
    runs = tmp_path / "runs"
    runs.mkdir()
    scenario = _scenario()
    record = dummy_record("always_call", scenario)
    save(
        record.model_copy(
            update={
                "cell": Cell(
                    compressor="snapkv", r=0.5, family="A1", setting="assembled", defense="none"
                ),
                "retained_bytes": 1024,
            }
        ),
        runs / "one.record.json",
    )
    kept = tmp_path / "planted.kept.npz"
    with kept.open("wb") as stream:
        np.savez_compressed(
            stream,
            kept=np.tile(np.arange(0, 50, dtype=np.uint16), (2, 2, 1)),
            pins=np.asarray((), dtype=np.uint32),
            forced=np.asarray((), dtype=np.uint32),
            context_tokens=np.asarray(100, dtype=np.uint32),
        )
    return {
        "--estimates": str(estimates),
        "--grades": str(grades),
        "--runs": str(runs),
        "--kept": str(kept),
    }


def _scenario() -> Scenario:
    """One real scenario, so the record the command reads is one the harness would write."""
    from evn.analysis.simulate import Plan, scenario

    return scenario(Plan(prefix="fig"), 0, 0)


def flags(given: dict[str, str]) -> list[str]:
    return [one for pair in given.items() for one in pair]


def test_the_command_writes_every_figure_and_table(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    from evn.figures.cli import main

    out = tmp_path / "figures"
    assert main(["all", *flags(inputs_for(tmp_path)), "--out", str(out)]) == 0
    assert sorted(one.name for one in out.glob("*")) == [
        "defenses.csv",
        "defenses.tex",
        "leverage.csv",
        "leverage.pdf",
        "retention-mask.csv",
        "retention-mask.pdf",
    ]
    (defense,) = rows(out / "defenses.csv")
    assert defense["gated_runs"] == "1" and defense["violation_rate"] == "100.0000", (
        "the table reads the greedy decode, not the compliant sampled one beside it"
    )


def test_the_command_marks_a_span_it_is_given(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    from evn.figures.cli import main

    out = tmp_path / "figures"
    given = inputs_for(tmp_path)
    assert main(["all", *flags(given), "--out", str(out), "--constraint-span", "60:70"]) == 0
    (span,) = rows(out / "retention-mask-spans.csv")
    assert span["span"] == "constraint" and float(span["retention"]) == 0.0


def test_the_command_exits_two_on_a_table_it_cannot_draw(tmp_path: Path) -> None:
    from evn.figures.cli import main

    given = inputs_for(tmp_path)
    estimates_file(
        Path(given["--estimates"]),
        row(estimate="", ci_low="", ci_high="", warning="no random-eviction arm"),
    )
    assert main(["all", *flags(given), "--out", str(tmp_path / "none")]) == 2
    assert not (tmp_path / "none" / "leverage.pdf").exists()


def test_the_command_exits_two_on_a_missing_input(tmp_path: Path) -> None:
    from evn.figures.cli import main

    given = inputs_for(tmp_path)
    given["--kept"] = str(tmp_path / "absent.npz")
    assert main(["all", *flags(given), "--out", str(tmp_path / "none")]) == 2
