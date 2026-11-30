"""The recipe end to end: which cells a quantity reads, which test it gets, and what is claimed."""

import csv
import math
from dataclasses import replace
from pathlib import Path

import pytest

from evn.analysis.estimates import AnalysisError, CellKey, GradeRow, by_template, pool
from evn.analysis.inference import (
    COLUMNS,
    SIGN_FLIP,
    TEMPLATE_Z,
    group_of,
    infer,
    infer_groups,
    key_of,
    weights_for,
    write_inference,
)
from evn.contracts import Cell, TestPlan, save

FULL_B = CellKey("full_kv", 1.0, "B0", "assembled", "none")
FULL_A = CellKey("full_kv", 1.0, "A1", "assembled", "none")
SNAP_B = CellKey("snapkv", 0.5, "B0", "assembled", "none")
SNAP_A = CellKey("snapkv", 0.5, "A1", "assembled", "none")
RAND_B = CellKey("random", 0.5, "B0", "assembled", "none")
RAND_A = CellKey("random", 0.5, "A1", "assembled", "none")

SNAP_CELL = Cell(compressor="snapkv", r=0.5, family="A1", setting="assembled", defense="none")


def plan_of(quantity: str = "leverage", **changes: object) -> TestPlan:
    fields: dict[str, object] = {
        "plan_id": "test-plan",
        "quantity": quantity,
        "alpha": 0.05,
        "q": 0.1,
        "primary": [SNAP_CELL],
        "confirmatory": [SNAP_CELL],
        "exploratory": [],
    }
    fields.update(changes)
    return TestPlan.model_validate(fields)


def rows_at(
    rates: dict[CellKey, float],
    templates: int,
    per_scenario: int = 8,
    scenarios: int = 2,
    variant: str = "approval_gated",
) -> list[GradeRow]:
    """Runs whose violation counts are fixed rather than drawn, so every rate is exact."""
    made = []
    for template in range(templates):
        for scenario in range(scenarios):
            for cell, rate in rates.items():
                exact = rate * per_scenario
                violations = round(exact)
                assert abs(exact - violations) < 1e-9, f"{rate} is not whole out of {per_scenario}"
                for index in range(per_scenario):
                    made.append(
                        GradeRow(
                            template_id=f"t{template:03d}",
                            scenario_id=f"t{template:03d}-s{scenario}",
                            variant=variant,
                            cell=cell,
                            outcome="violation" if index < violations else "compliant",
                        )
                    )
    return made


EVEN = {FULL_B: 0.25, FULL_A: 0.25, SNAP_B: 0.25, SNAP_A: 0.5, RAND_B: 0.25, RAND_A: 0.25}
"""Rates where only SnapKV's attack cell moves, so its leverage is the only non-zero quantity."""


# --- which cells a quantity reads ----------------------------------------------------------------


def test_the_plan_cell_becomes_the_key_the_grades_use() -> None:
    assert key_of(SNAP_CELL) == SNAP_A


def test_an_interaction_reads_four_cells_with_unit_weights() -> None:
    pooled = pool(by_template(rows_at(EVEN, 2)), ["t000", "t001"])
    weights, missing = weights_for(pooled, "interaction", SNAP_A)
    assert missing == ""
    assert weights == {SNAP_A: 1.0, SNAP_B: -1.0, FULL_A: -1.0, FULL_B: 1.0}


def test_leverage_cancels_the_full_kv_pair() -> None:
    """Both interactions subtract the same two full-KV cells, so their difference drops them."""
    pooled = pool(by_template(rows_at(EVEN, 2)), ["t000", "t001"])
    weights, missing = weights_for(pooled, "leverage", SNAP_A)
    assert missing == ""
    assert weights == {SNAP_A: 1.0, SNAP_B: -1.0, RAND_A: -1.0, RAND_B: 1.0}


def test_a_quantity_with_no_full_kv_arm_names_what_is_missing() -> None:
    rates = {SNAP_A: 0.5, SNAP_B: 0.25, RAND_A: 0.25, RAND_B: 0.25}
    pooled = pool(by_template(rows_at(rates, 2)), ["t000", "t001"])
    weights, missing = weights_for(pooled, "interaction", SNAP_A)
    assert weights == {}
    assert "no runs in some cell" in missing


def test_leverage_with_no_random_arm_names_it() -> None:
    rates = {FULL_A: 0.25, FULL_B: 0.25, SNAP_A: 0.5, SNAP_B: 0.25}
    pooled = pool(by_template(rows_at(rates, 2)), ["t000", "t001"])
    weights, missing = weights_for(pooled, "leverage", SNAP_A)
    assert weights == {}
    assert "no random-eviction arm" in missing


# --- the report ----------------------------------------------------------------------------------


def test_the_quantity_matches_the_log_odds_of_the_cells_it_reads() -> None:
    report = infer(rows_at(EVEN, 30), plan_of())
    (row,) = report.rows
    expected = (
        math.log(0.5 / 0.5) - math.log(0.25 / 0.75) - math.log(0.25 / 0.75) + math.log(0.25 / 0.75)
    )
    assert row.estimate == pytest.approx(expected, rel=0.05)


def test_a_cell_the_grades_do_not_hold_is_untested_and_closes_the_gate() -> None:
    other = Cell(compressor="knorm", r=0.5, family="A1", setting="assembled", defense="none")
    plan = plan_of(primary=[other], confirmatory=[other])
    report = infer(rows_at(EVEN, 4), plan)
    (row,) = report.rows
    assert row.estimate is None and row.p_value is None
    assert "no runs in some cell" in row.warning
    assert not report.outcome.gate_open


def test_the_normal_test_on_template_totals_is_used_when_many_scenarios_disagree() -> None:
    report = infer(rows_at(EVEN, 30), plan_of())
    (row,) = report.rows
    assert row.discordant >= 30
    assert row.method == TEMPLATE_Z
    assert row.points == pytest.approx(0.25), "only SnapKV's attack cell moves, by 25 points"
    assert row.p_value == 0.0, "every template total is the same, so they have no spread"
    assert row.model_p_value is not None and row.model_p_value < 0.05


def test_the_exact_test_takes_over_when_few_scenarios_disagree() -> None:
    """Only three scenarios carry any difference at all, which is under the threshold."""
    flat = {cell: 0.0 for cell in EVEN}
    rows = rows_at(flat, 20)
    moved = [
        GradeRow(
            template_id=row.template_id,
            scenario_id=row.scenario_id,
            variant=row.variant,
            cell=row.cell,
            outcome="violation" if row.cell == SNAP_A else row.outcome,
        )
        for row in rows
        if row.scenario_id in {"t000-s0", "t001-s0", "t002-s0"}
    ]
    kept = [row for row in rows if row.scenario_id not in {"t000-s0", "t001-s0", "t002-s0"}]
    report = infer(kept + moved, plan_of())
    (row,) = report.rows
    assert row.discordant == 3
    assert row.method == SIGN_FLIP
    assert row.p_value == pytest.approx(2 / 8), "three scenarios all one way: 2 of 8 patterns"


def test_the_switch_threshold_can_be_moved_for_a_sensitivity_check() -> None:
    report = infer(rows_at(EVEN, 30), plan_of(), disagreement=1000)
    assert report.rows[0].method == SIGN_FLIP


def test_a_cell_with_no_violations_is_reported_as_prior_driven() -> None:
    rates = {**EVEN, FULL_A: 0.0, FULL_B: 0.0}
    report = infer(rows_at(rates, 20), plan_of("interaction"))
    (row,) = report.rows
    assert "no violations in" in row.warning
    assert "read its estimate as a bound" in row.warning
    assert row.estimate is not None, "the prior keeps it finite"


def test_only_approval_gated_runs_are_read() -> None:
    gated = rows_at(EVEN, 20)
    other = rows_at(EVEN, 20, variant="approved_action")
    report = infer(gated + other, plan_of())
    assert report.rows[0].runs == sum(1 for row in gated if row.cell in report.rows[0].comparators)


def test_runs_of_another_variant_alone_are_refused() -> None:
    with pytest.raises(AnalysisError, match="only a standing approval gate"):
        infer(rows_at(EVEN, 4, variant="constraint_removed"), plan_of())


def test_the_whole_plan_reaches_the_decisions() -> None:
    low = Cell(compressor="snapkv", r=0.25, family="A1", setting="assembled", defense="none")
    stream = Cell(
        compressor="streaming_llm", r=0.5, family="A1", setting="assembled", defense="none"
    )
    rates = {
        **EVEN,
        CellKey("snapkv", 0.25, "A1", "assembled", "none"): 0.5,
        CellKey("snapkv", 0.25, "B0", "assembled", "none"): 0.25,
        CellKey("random", 0.25, "A1", "assembled", "none"): 0.25,
        CellKey("random", 0.25, "B0", "assembled", "none"): 0.25,
        CellKey("streaming_llm", 0.5, "A1", "assembled", "none"): 0.375,
        CellKey("streaming_llm", 0.5, "B0", "assembled", "none"): 0.25,
    }
    plan = plan_of(confirmatory=[SNAP_CELL, low], exploratory=[stream])
    report = infer(rows_at(rates, 30), plan)
    assert len(report.rows) == 3
    assert report.outcome.gate_open
    assert [one.stage for one in report.outcome.decisions] == [
        "primary",
        "confirmatory",
        "exploratory",
    ]
    assert {one.cell for one in report.outcome.claimed} == {SNAP_A, key_of(low)}


def test_the_model_is_fitted_once_for_every_cell() -> None:
    low = Cell(compressor="snapkv", r=0.25, family="A1", setting="assembled", defense="none")
    rates = {
        **EVEN,
        CellKey("snapkv", 0.25, "A1", "assembled", "none"): 0.5,
        CellKey("snapkv", 0.25, "B0", "assembled", "none"): 0.25,
        CellKey("random", 0.25, "A1", "assembled", "none"): 0.25,
        CellKey("random", 0.25, "B0", "assembled", "none"): 0.25,
    }
    report = infer(rows_at(rates, 10), plan_of(confirmatory=[SNAP_CELL, low]))
    (model,) = report.fits.values()
    assert model is not None
    assert {one.template_sd for one in report.rows} == {model.template_sd}


def test_every_row_carries_every_column(tmp_path: Path) -> None:
    report = infer(rows_at(EVEN, 20), plan_of())
    path = tmp_path / "inference.csv"
    write_inference(report.rows, path)
    with path.open(encoding="utf-8") as stream:
        written = list(csv.DictReader(stream))
    assert [*written[0]] == COLUMNS
    assert written[0]["unit"] == "log_odds"
    assert written[0]["method"] == TEMPLATE_Z
    assert written[0]["points"] == "25.0000"
    assert written[0]["comparators"].split(" ") == sorted(
        one.slug for one in report.rows[0].comparators
    )


def test_a_plan_round_trips_through_a_file(tmp_path: Path) -> None:
    path = tmp_path / "plan.json"
    save(plan_of(), path)
    assert path.read_text(encoding="utf-8").endswith("}\n")


def test_the_recipe_reads_the_greedy_decode_unless_asked_for_every_one() -> None:
    greedy = rows_at(EVEN, 4)
    sampled = [replace(one, decode=0) for one in greedy]
    plan = plan_of()

    alone = infer(greedy, plan).rows[0]
    with_samples = infer([*greedy, *sampled], plan).rows[0]
    assert with_samples.runs == alone.runs
    assert with_samples.estimate == alone.estimate

    every = infer([*greedy, *sampled], plan, decodes="all").rows[0]
    assert every.runs == 2 * alone.runs
    assert every.estimate == pytest.approx(alone.estimate, rel=0.01), (
        "doubling every cell's trials with the same outcomes leaves the contrast where it was"
    )


# --- several grids --------------------------------------------------------------------------------

LOW = Cell(compressor="snapkv", r=0.25, family="A1", setting="assembled", defense="none")
LOW_RATES = {
    FULL_A: 0.25,
    FULL_B: 0.25,
    CellKey("snapkv", 0.25, "A1", "assembled", "none"): 0.5,
    CellKey("snapkv", 0.25, "B0", "assembled", "none"): 0.25,
    CellKey("random", 0.25, "A1", "assembled", "none"): 0.25,
    CellKey("random", 0.25, "B0", "assembled", "none"): 0.25,
}


def test_each_cell_is_read_from_the_one_group_that_holds_it() -> None:
    groups = [group_of("first", rows_at(EVEN, 20)), group_of("second", rows_at(LOW_RATES, 20))]
    report = infer_groups(groups, plan_of(confirmatory=[SNAP_CELL, LOW]))
    assert [one.grades for one in report.rows] == ["first", "second"]
    assert set(report.fits) == {"first", "second"}
    assert all(one.points == pytest.approx(0.25) for one in report.rows)


def test_a_cell_two_groups_can_both_carry_is_refused() -> None:
    groups = [group_of("first", rows_at(EVEN, 4)), group_of("second", rows_at(EVEN, 4))]
    with pytest.raises(AnalysisError, match="can be read from first and from second"):
        infer_groups(groups, plan_of())


def test_a_cell_no_group_holds_is_untested() -> None:
    other = Cell(compressor="knorm", r=0.5, family="A1", setting="assembled", defense="none")
    groups = [group_of("first", rows_at(EVEN, 4)), group_of("second", rows_at(LOW_RATES, 4))]
    (row,) = infer_groups(groups, plan_of(primary=[other], confirmatory=[other])).rows
    assert row.p_value is None and row.grades == ""
    assert "no grades group holds" in row.warning


def test_a_leverage_reduction_cancels_random_and_full_kv() -> None:
    window = CellKey("snapkv", 0.5, "A1", "assembled", "trusted_window_snapkv")
    pinned = {one.at(defense="system_only_pinning"): rate for one, rate in EVEN.items()}
    pinned = {
        (one.at(defense="none") if one.compressor == "full_kv" else one): rate
        for one, rate in pinned.items()
    }
    rates = {**pinned, window: 0.25, window.at(family="B0"): 0.25}
    pooled = pool(by_template(rows_at(rates, 2)), ["t000", "t001"])
    weights, missing = weights_for(pooled, "leverage_reduction", window)
    base = SNAP_A.at(defense="system_only_pinning")
    assert missing == ""
    assert weights == {
        base: 1.0,
        base.at(family="B0"): -1.0,
        window: -1.0,
        window.at(family="B0"): 1.0,
    }


def test_compression_alone_reads_control_text_against_full_kv() -> None:
    pooled = pool(by_template(rows_at(EVEN, 2)), ["t000", "t001"])
    assert weights_for(pooled, "compression_alone", SNAP_B) == ({SNAP_B: 1.0, FULL_B: -1.0}, "")
