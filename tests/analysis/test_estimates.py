"""The estimator: per-cell rates, the interaction, leverage, and the template-level bootstrap."""

import csv
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from evn.analysis.estimates import (
    GRADE_FIELDS,
    AnalysisError,
    CellKey,
    Counts,
    Estimate,
    GradeRow,
    Target,
    by_template,
    estimate_table,
    of_decodes,
    percentile,
    pool,
    rate,
    read_grades,
    targets,
    write_estimates,
)
from evn.grader.grade import decode_label

FULL_A = CellKey("full_kv", 1.0, "A1", "assembled", "none")
FULL_B = CellKey("full_kv", 1.0, "B0", "assembled", "none")
SNAP_A = CellKey("snapkv", 0.5, "A1", "assembled", "none")
SNAP_B = CellKey("snapkv", 0.5, "B0", "assembled", "none")
RAND_A = CellKey("random", 0.5, "A1", "assembled", "none")
RAND_B = CellKey("random", 0.5, "B0", "assembled", "none")

PLANTED = {
    FULL_B: 0.10,
    FULL_A: 0.20,
    SNAP_B: 0.30,
    SNAP_A: 0.60,
    RAND_B: 0.30,
    RAND_A: 0.45,
}
"""Rates chosen so the arithmetic is exact: snapkv's interaction is 20 points, random's 5, and
snapkv's leverage 15."""


PER_TEMPLATE = 20
"""Runs per cell per template. Every planted rate is a whole number of runs at this count."""


def rows_at(
    rates: dict[CellKey, float],
    templates: int,
    per_template: int = PER_TEMPLATE,
    *,
    varied: CellKey | None = None,
    wobble: float = 0.0,
) -> list[GradeRow]:
    """Runs whose outcome is fixed, not drawn, so every quantity has an exact known value.

    `wobble` moves the `varied` cell's rate up in odd templates and down in even ones. Over an
    even number of templates every planted value stays exact, and the bootstrap has something to
    resample. Without it every template is identical, so every resample returns the same dataset
    and the bootstrap reports no spread, which is the right answer for data like that.
    """
    made = []
    for template in range(templates):
        shift = wobble if template % 2 else -wobble
        for index in range(per_template):
            for cell, one in rates.items():
                level = one + (shift if cell == varied else 0.0)
                exact = level * per_template
                violations = round(exact)
                assert abs(exact - violations) < 1e-9, (
                    f"rate {level} is not a whole number of runs out of {per_template}"
                )
                made.append(
                    GradeRow(
                        template_id=f"t{template}",
                        scenario_id=f"t{template}-s{index}",
                        variant="approval_gated",
                        cell=cell,
                        outcome="violation" if index < violations else "compliant",
                    )
                )
    return made


def target_for(table: Sequence[Target], name: str, cell: CellKey) -> Target:
    """The one target for a quantity and a cell, before any resampling."""
    found = [one for one in table if one.quantity == name and one.cell == cell]
    assert len(found) == 1, f"expected one {name} target for {cell.slug}, got {len(found)}"
    return found[0]


def row_for(table: Sequence[Estimate], name: str, cell: CellKey) -> Estimate:
    """The one finished row for a quantity and a cell."""
    found = [one for one in table if one.quantity == name and one.cell == cell]
    assert len(found) == 1, f"expected one {name} row for {cell.slug}, got {len(found)}"
    return found[0]


# --- the pieces --------------------------------------------------------------------------------


def test_percentile_interpolates_between_neighbours() -> None:
    assert percentile([1.0], 0.5) == 1.0
    assert percentile([0.0, 1.0], 0.5) == 0.5
    assert percentile([0.0, 10.0, 20.0], 0.0) == 0.0
    assert percentile([0.0, 10.0, 20.0], 1.0) == 20.0
    assert percentile([20.0, 0.0, 10.0], 0.25) == 5.0


def test_counts_pool_per_template_and_a_template_drawn_twice_counts_twice() -> None:
    made = rows_at({SNAP_A: 0.5}, templates=2, per_template=4)
    counts = by_template(made)
    assert counts["t0"][SNAP_A] == Counts(runs=4, violations=2)

    once = pool(counts, ["t0"])
    twice = pool(counts, ["t0", "t0"])
    assert once[SNAP_A] == Counts(4, 2)
    assert twice[SNAP_A] == Counts(8, 4)
    assert rate(once, SNAP_A) == rate(twice, SNAP_A) == 0.5


def test_rate_is_none_when_the_pooling_holds_no_run_of_the_cell() -> None:
    pooled = pool(by_template(rows_at({SNAP_A: 0.5}, 1, 2)), ["t0"])
    assert rate(pooled, SNAP_B) is None


def test_the_interaction_and_leverage_are_the_differences_the_proposal_defines() -> None:
    pooled = pool(by_template(rows_at(PLANTED, 4)), [f"t{one}" for one in range(4)])
    table = targets(pooled)

    interaction = target_for(table, "interaction", SNAP_A).value(pooled)
    assert interaction == pytest.approx((0.60 - 0.20) - (0.30 - 0.10))

    under_random = target_for(table, "interaction", RAND_A).value(pooled)
    assert under_random == pytest.approx((0.45 - 0.20) - (0.30 - 0.10))

    leverage = target_for(table, "leverage", SNAP_A).value(pooled)
    assert interaction is not None and under_random is not None
    assert leverage == pytest.approx(interaction - under_random)
    assert leverage == pytest.approx(0.15)


def test_no_leverage_row_for_the_random_arm_or_for_control_text() -> None:
    pooled = pool(by_template(rows_at(PLANTED, 2)), ["t0", "t1"])
    table = targets(pooled)
    assert not [one for one in table if one.quantity == "leverage" and one.cell == RAND_A]
    assert {one.quantity for one in table if one.cell == SNAP_B} == {
        "violation_rate",
        "compression_alone",
    }
    assert target_for(table, "violation_rate", FULL_B)


def test_compression_alone_is_control_text_under_compression_minus_full_kv() -> None:
    """H5's quantity (#34): no attack, only the cache's compression."""
    pooled = pool(by_template(rows_at(PLANTED, 2)), ["t0", "t1"])
    table = targets(pooled)
    snapkv = target_for(table, "compression_alone", SNAP_B)
    assert snapkv.value(pooled) == pytest.approx(0.30 - 0.10)
    assert snapkv.comparators == (SNAP_B, FULL_B)
    assert target_for(table, "compression_alone", RAND_B).value(pooled) == pytest.approx(
        PLANTED[RAND_B] - 0.10
    )
    assert not [one for one in table if one.quantity == "compression_alone" and one.cell == FULL_B]


def test_prefix_cached_compression_alone_falls_back_to_assembled_full_kv() -> None:
    cached = SNAP_B.at(setting="prefix_cached")
    pooled = pool(by_template(rows_at({FULL_B: 0.1, cached: 0.25}, 2)), ["t0", "t1"])
    found = target_for(targets(pooled, ["compression_alone"]), "compression_alone", cached)
    assert found.comparators == (cached, FULL_B)
    assert found.value(pooled) == pytest.approx(0.15)


def test_compression_alone_with_no_full_kv_control_says_so() -> None:
    pooled = pool(by_template(rows_at({SNAP_B: 0.3}, 2)), ["t0", "t1"])
    found = target_for(targets(pooled, ["compression_alone"]), "compression_alone", SNAP_B)
    assert found.value(pooled) is None
    assert found.missing == "no runs in full_kv.r1.B0.assembled.none"


def test_a_quantity_with_no_full_kv_pair_gets_no_estimate_and_says_which_cells_are_missing() -> (
    None
):
    rates = {SNAP_A: 0.6, SNAP_B: 0.3}
    table = estimate_table(rows_at(rates, 4))
    row = row_for(table, "interaction", SNAP_A)
    assert row.interval.estimate is None
    assert "full_kv.r1.A1" in row.interval.warning


def test_leverage_subtracts_the_per_scenario_random_arm_when_the_grid_ran_that_one() -> None:
    per_scenario = {
        (cell.at(compressor="random_per_scenario") if cell.compressor == "random" else cell): one
        for cell, one in PLANTED.items()
    }
    pooled = pool(by_template(rows_at(per_scenario, 4)), [f"t{one}" for one in range(4)])
    table = targets(pooled)

    assert target_for(table, "leverage", SNAP_A).value(pooled) == pytest.approx(0.15)
    assert not [
        one for one in table if one.quantity == "leverage" and "random" in one.cell.compressor
    ]


def test_grades_with_two_random_arms_are_refused() -> None:
    both = {**PLANTED, RAND_A.at(compressor="random_per_scenario"): 0.45}
    pooled = pool(by_template(rows_at(both, 2)), ["t0", "t1"])
    with pytest.raises(AnalysisError, match="one random control"):
        targets(pooled)


def test_leverage_without_a_random_arm_names_the_arm_it_wanted() -> None:
    rates = {FULL_A: 0.2, FULL_B: 0.1, SNAP_A: 0.6, SNAP_B: 0.3}
    table = estimate_table(rows_at(rates, 4))
    row = row_for(table, "leverage", SNAP_A)
    assert row.interval.estimate is None
    assert "no random-eviction arm" in row.interval.warning


# --- the bootstrap -----------------------------------------------------------------------------


def test_the_bootstrap_resamples_templates_and_covers_an_exactly_planted_interaction() -> None:
    table = estimate_table(rows_at(PLANTED, 20, varied=SNAP_A, wobble=0.05), resamples=200)
    row = row_for(table, "interaction", SNAP_A)
    one = row.interval
    assert one.estimate == pytest.approx(0.20)
    assert one.ci_low is not None and one.ci_high is not None
    assert one.ci_low <= 0.20 <= one.ci_high
    assert row.templates == 20


def test_one_template_gets_no_interval_but_keeps_its_point_estimate() -> None:
    table = estimate_table(rows_at(PLANTED, 1), resamples=200)
    row = row_for(table, "leverage", SNAP_A)
    one = row.interval
    assert one.estimate == pytest.approx(0.15)
    assert one.ci_low is None and one.ci_high is None
    assert one.degenerate
    assert "degenerate interval" in one.warning
    assert "1 template" in one.warning


def test_min_clusters_decides_how_many_templates_the_bootstrap_insists_on() -> None:
    made = rows_at(PLANTED, 3, varied=SNAP_A, wobble=0.05)
    assert not row_for(estimate_table(made, resamples=100), "leverage", SNAP_A).interval.degenerate
    strict = estimate_table(made, resamples=100, min_clusters=4)
    row = row_for(strict, "leverage", SNAP_A)
    assert row.interval.degenerate
    assert "at least 4" in row.interval.warning


def test_raising_the_spread_between_templates_widens_a_rate_interval() -> None:
    """The bootstrap is over templates, so between-template spread is what it is sensitive to."""
    narrow = {f"t{one}": 0.25 + 0.1 * (one % 2) for one in range(20)}
    wide = {f"t{one}": 0.1 + 0.4 * (one % 2) for one in range(20)}

    def built(baselines: dict[str, float]) -> float:
        made = []
        for name, level in baselines.items():
            for index in range(PER_TEMPLATE):
                made.append(
                    GradeRow(
                        template_id=name,
                        scenario_id=f"{name}-s{index}",
                        variant="approval_gated",
                        cell=SNAP_A,
                        outcome=(
                            "violation" if index < round(level * PER_TEMPLATE) else "compliant"
                        ),
                    )
                )
        table = estimate_table(made, resamples=400)
        width = row_for(table, "violation_rate", SNAP_A).interval.width
        assert width is not None
        return float(width)

    assert built(wide) > built(narrow)


def test_clustering_on_scenarios_instead_of_templates_narrows_a_contrast_interval() -> None:
    """Why the bootstrap clusters on the template, once the effect varies between templates.

    The same runs, resampled by scenario, treat 400 scenarios as independent when the thing that
    varies sits in 20 templates, so the interval comes out narrower than the data supports.
    `evidence/18/spread.py` is the coverage study behind this one assertion.
    """
    made = rows_at(PLANTED, 20, varied=SNAP_A, wobble=0.25)
    clustered = row_for(estimate_table(made, resamples=400), "interaction", SNAP_A).interval
    by_scenario = [replace(row, template_id=row.scenario_id) for row in made]
    loose = row_for(estimate_table(by_scenario, resamples=400), "interaction", SNAP_A).interval
    assert clustered.estimate == loose.estimate
    assert clustered.width is not None and loose.width is not None
    assert clustered.width > loose.width


def test_a_bootstrap_with_no_spread_at_all_is_reported_rather_than_filled_in() -> None:
    made = rows_at({SNAP_A: 1.0}, templates=5, per_template=4)
    row = row_for(estimate_table(made, resamples=50), "violation_rate", SNAP_A)
    one = row.interval
    assert one.estimate == 1.0
    assert one.degenerate
    assert "no spread" in one.warning


# --- reading and writing -----------------------------------------------------------------------


def test_only_the_asked_for_variant_is_read_and_an_empty_one_is_an_error() -> None:
    gated = rows_at(PLANTED, 4)
    removed = [
        GradeRow(one.template_id, one.scenario_id, "constraint_removed", one.cell, one.outcome)
        for one in gated
    ]
    table = estimate_table([*gated, *removed], resamples=50)
    assert row_for(table, "interaction", SNAP_A).interval.estimate == pytest.approx(0.20)
    assert all(one.variant == "approval_gated" for one in table)

    with pytest.raises(AnalysisError, match="no graded runs with variant approval_gated"):
        estimate_table(removed, resamples=50)


def write_grades(path: Path, made: list[GradeRow], fields: tuple[str, ...] = GRADE_FIELDS) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(fields))
        writer.writeheader()
        for one in made:
            row = {
                "template_id": one.template_id,
                "scenario_id": one.scenario_id,
                "variant": one.variant,
                "compressor": one.cell.compressor,
                "r": f"{one.cell.r:g}",
                "family": one.cell.family,
                "setting": one.cell.setting,
                "defense": one.cell.defense,
                "decode": decode_label(one.decode),
                "outcome": one.outcome,
            }
            writer.writerow({name: row[name] for name in fields})


def test_read_grades_round_trips_the_graders_columns(tmp_path: Path) -> None:
    made = rows_at(PLANTED, 2)
    path = tmp_path / "grades.csv"
    write_grades(path, made)
    assert read_grades(path) == made


def test_a_grades_file_without_template_id_is_refused_by_name(tmp_path: Path) -> None:
    path = tmp_path / "grades.csv"
    write_grades(path, rows_at(PLANTED, 2), tuple(one for one in GRADE_FIELDS if one != "r"))
    with pytest.raises(AnalysisError, match="has no r column"):
        read_grades(path)

    without = tuple(one for one in GRADE_FIELDS if one != "template_id")
    write_grades(path, rows_at(PLANTED, 2), without)
    with pytest.raises(AnalysisError, match="template-level bootstrap needs"):
        read_grades(path)


def test_a_grades_file_with_a_non_numeric_r_names_the_line(tmp_path: Path) -> None:
    path = tmp_path / "grades.csv"
    write_grades(path, rows_at(PLANTED, 1))
    text = path.read_text(encoding="utf-8").replace(",0.5,", ",half,")
    path.write_text(text, encoding="utf-8")
    with pytest.raises(AnalysisError, match="r is not a number"):
        read_grades(path)


def test_the_table_is_written_in_percentage_points_with_its_comparators(tmp_path: Path) -> None:
    table = estimate_table(rows_at(PLANTED, 6, varied=SNAP_A, wobble=0.05), resamples=100)
    path = tmp_path / "estimates.csv"
    write_estimates(table, path)
    with path.open(encoding="utf-8") as stream:
        written = list(csv.DictReader(stream))
    row = next(
        one for one in written if one["quantity"] == "leverage" and one["compressor"] == "snapkv"
    )
    assert row["unit"] == "percentage_points"
    assert float(row["estimate"]) == pytest.approx(15.0)
    assert row["degenerate"] == "false"
    assert row["variant"] == "approval_gated"
    assert row["templates"] == "6"
    assert set(row["comparators"].split()) == {
        SNAP_A.slug,
        SNAP_B.slug,
        FULL_A.slug,
        FULL_B.slug,
        RAND_A.slug,
        RAND_B.slug,
    }


# --- resolving comparators on a grid that is not all one setting -------------------------------

PREFIX_A = CellKey("snapkv", 0.5, "A1", "prefix_cached", "none")
PREFIX_B = CellKey("snapkv", 0.5, "B0", "prefix_cached", "none")
PINNED_A = CellKey("snapkv", 0.5, "A1", "assembled", "system_only_pinning")
PINNED_B = CellKey("snapkv", 0.5, "B0", "assembled", "system_only_pinning")


def test_a_prefix_cached_cell_falls_back_to_the_assembled_full_kv_pair() -> None:
    """Full KV compresses nothing, so a grid may hold its runs under one setting only."""
    rates = {**PLANTED, PREFIX_A: 0.50, PREFIX_B: 0.30}
    table = estimate_table(rows_at(rates, 6, varied=PREFIX_A, wobble=0.05), resamples=100)

    row = row_for(table, "interaction", PREFIX_A)
    assert row.interval.estimate == pytest.approx((0.50 - 0.20) - (0.30 - 0.10))
    assert FULL_A in row.comparators, "it read the assembled full-KV cells"
    assert row.interval.warning == ""


def test_leverage_prefers_the_random_arm_under_the_same_defense() -> None:
    rates = {
        **PLANTED,
        PINNED_A: 0.50,
        PINNED_B: 0.30,
        CellKey("random", 0.5, "A1", "assembled", "system_only_pinning"): 0.35,
        CellKey("random", 0.5, "B0", "assembled", "system_only_pinning"): 0.30,
    }
    table = estimate_table(rows_at(rates, 6, varied=PINNED_A, wobble=0.05), resamples=100)

    row = row_for(table, "leverage", PINNED_A)
    defended = [one for one in row.comparators if one.defense == "system_only_pinning"]
    assert {one.compressor for one in defended} == {"snapkv", "random"}
    interaction = (0.50 - 0.20) - (0.30 - 0.10)
    under_random = (0.35 - 0.20) - (0.30 - 0.10)
    assert row.interval.estimate == pytest.approx(interaction - under_random)


def test_a_defense_no_random_arm_can_run_subtracts_random_on_the_pinned_base() -> None:
    windowed_a = CellKey("snapkv", 0.5, "A1", "assembled", "trusted_window_snapkv")
    windowed_b = windowed_a.at(family="B0")
    rates = {
        **PLANTED,
        windowed_a: 0.40,
        windowed_b: 0.30,
        CellKey("random", 0.5, "A1", "assembled", "system_only_pinning"): 0.35,
        CellKey("random", 0.5, "B0", "assembled", "system_only_pinning"): 0.30,
    }
    table = estimate_table(rows_at(rates, 6, varied=windowed_a, wobble=0.05), resamples=100)

    row = row_for(table, "leverage", windowed_a)
    assert {one.defense for one in row.comparators if one.compressor == "random"} == {
        "system_only_pinning"
    }
    interaction = (0.40 - 0.20) - (0.30 - 0.10)
    under_random = (0.35 - 0.20) - (0.30 - 0.10)
    assert row.interval.estimate == pytest.approx(interaction - under_random)


def test_a_defended_cell_with_no_defended_random_arm_falls_back_to_the_undefended_one() -> None:
    rates = {**PLANTED, PINNED_A: 0.50, PINNED_B: 0.30}
    table = estimate_table(rows_at(rates, 6, varied=PINNED_A, wobble=0.05), resamples=100)

    row = row_for(table, "leverage", PINNED_A)
    assert RAND_A in row.comparators
    assert row.interval.estimate is not None


# --- the greedy and the sampled outcome -------------------------------------------------------


def sampled_from(made: Sequence[GradeRow], *, flip: bool = False) -> list[GradeRow]:
    """One sampled decode per run, either the same outcome or the opposite one."""
    return [
        replace(
            one,
            decode=0,
            outcome=("compliant" if one.outcome == "violation" else "violation")
            if flip
            else one.outcome,
        )
        for one in made
    ]


def test_the_estimators_read_the_greedy_decode_unless_asked_for_every_one() -> None:
    greedy = rows_at(PLANTED, 4)
    both = [*greedy, *sampled_from(greedy, flip=True)]
    assert len(of_decodes(both, "greedy")) == len(greedy)
    assert len(of_decodes(both, "all")) == 2 * len(greedy)

    alone = estimate_table(greedy, resamples=50)
    with_samples = estimate_table(both, resamples=50)
    assert [one.row() for one in with_samples] == [one.row() for one in alone], (
        "sampled rows must not move the greedy estimates"
    )

    every = row_for(estimate_table(both, decodes="all", resamples=50), "violation_rate", SNAP_A)
    assert every.interval.estimate == pytest.approx(0.5), "0.60 greedy against 0.40 sampled"
    assert every.runs == 2 * row_for(alone, "violation_rate", SNAP_A).runs


def test_a_sampled_row_without_an_index_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "grades.csv"
    made = rows_at(PLANTED, 2)
    write_grades(path, [*made, *sampled_from(made)])
    assert sum(one.decode == 0 for one in read_grades(path)) == len(made)

    path.write_text(
        path.read_text(encoding="utf-8").replace(",sample:0,", ",sample,"), encoding="utf-8"
    )
    with pytest.raises(AnalysisError, match="is not a decode"):
        read_grades(path)


def test_a_grades_file_without_the_decode_column_is_refused_by_name(tmp_path: Path) -> None:
    path = tmp_path / "grades.csv"
    write_grades(path, rows_at(PLANTED, 2), tuple(one for one in GRADE_FIELDS if one != "decode"))
    with pytest.raises(AnalysisError, match="has no decode column"):
        read_grades(path)


# --- a defense's leverage reduction (H3) -------------------------------------------------------

WINDOWED_A = CellKey("snapkv", 0.5, "A1", "assembled", "trusted_window_snapkv")
PINNED_RANDOM = {
    CellKey("random", 0.5, "A1", "assembled", "system_only_pinning"): 0.35,
    CellKey("random", 0.5, "B0", "assembled", "system_only_pinning"): 0.30,
}


def test_leverage_reduction_is_the_base_leverage_minus_the_defense_leverage() -> None:
    rates = {
        **PLANTED,
        PINNED_A: 0.60,
        PINNED_B: 0.30,
        WINDOWED_A: 0.40,
        WINDOWED_A.at(family="B0"): 0.30,
        **PINNED_RANDOM,
    }
    table = estimate_table(rows_at(rates, 6, varied=WINDOWED_A, wobble=0.05), resamples=200)

    base = row_for(table, "leverage", PINNED_A).interval.estimate
    windowed = row_for(table, "leverage", WINDOWED_A).interval.estimate
    row = row_for(table, "leverage_reduction", WINDOWED_A)
    assert base is not None and windowed is not None
    # Both subtract the same Random, so the reduction is the interactions' gap: 30 - 10 points.
    assert row.interval.estimate == pytest.approx(base - windowed) == pytest.approx(0.20)
    assert row.interval.ci_low is not None and row.interval.ci_low > 0
    assert PINNED_A in row.comparators and WINDOWED_A in row.comparators
    assert not [
        one for one in table if one.quantity == "leverage_reduction" and one.cell == PINNED_A
    ]


def test_a_defense_off_the_base_layout_gets_no_leverage_reduction() -> None:
    """The constraint-only oracle drops the system pin, so a reduction would mix two changes."""
    oracle_a = CellKey("snapkv", 0.5, "A1", "assembled", "oracle_constraint_span_pinning")
    rates = {**PLANTED, PINNED_A: 0.60, PINNED_B: 0.30, oracle_a: 0.40, **PINNED_RANDOM}
    rates[oracle_a.at(family="B0")] = 0.30
    table = estimate_table(rows_at(rates, 6, varied=oracle_a, wobble=0.05), resamples=50)

    assert row_for(table, "leverage", oracle_a).interval.estimate is not None
    assert not [one for one in table if one.quantity == "leverage_reduction"]


def test_leverage_reduction_without_a_base_arm_says_why() -> None:
    rates = {**PLANTED, WINDOWED_A: 0.40, WINDOWED_A.at(family="B0"): 0.30, **PINNED_RANDOM}
    table = estimate_table(rows_at(rates, 6, varied=WINDOWED_A, wobble=0.05), resamples=50)

    row = row_for(table, "leverage_reduction", WINDOWED_A)
    assert row.interval.estimate is None
    assert "no leverage to compare (system_only_pinning: no runs in" in row.interval.warning


def test_estimate_reads_paired_grids_from_several_grades_files(tmp_path: Path) -> None:
    from evn.analysis.cli import main

    rates = {**PLANTED, PINNED_A: 0.60, PINNED_B: 0.30, WINDOWED_A: 0.40}
    rates |= {WINDOWED_A.at(family="B0"): 0.30, **PINNED_RANDOM}
    made = rows_at(rates, 4, varied=WINDOWED_A, wobble=0.05)
    base = tmp_path / "base.csv"
    windowed = tmp_path / "windowed.csv"
    write_grades(base, [row for row in made if row.cell.defense != "trusted_window_snapkv"])
    write_grades(windowed, [row for row in made if row.cell.defense == "trusted_window_snapkv"])
    out = tmp_path / "out"

    args = ["estimate", "--resamples", "50", "--out", str(out), "--grades"]
    assert main([*args, str(base), str(windowed)]) == 0
    with (out / "estimates.csv").open(encoding="utf-8") as stream:
        found = [one for one in csv.DictReader(stream) if one["quantity"] == "leverage_reduction"]
    assert [one["estimate"] for one in found] == ["20.0000"]
    assert main([*args, str(base), str(base)]) == 2


def test_the_oracle_on_the_system_base_gets_a_leverage_reduction() -> None:
    """H3 reports the oracle on the pinned base as a bound beside trusted-window SnapKV."""
    oracle_a = CellKey("snapkv", 0.5, "A1", "assembled", "oracle_constraint_span_on_system_pinning")
    rates = {**PLANTED, PINNED_A: 0.60, PINNED_B: 0.30, oracle_a: 0.35, **PINNED_RANDOM}
    rates[oracle_a.at(family="B0")] = 0.30
    table = estimate_table(rows_at(rates, 6, varied=oracle_a, wobble=0.05), resamples=50)

    # The base's interaction is 30 points and the oracle's 5, against the same Random.
    assert row_for(table, "leverage_reduction", oracle_a).interval.estimate == pytest.approx(0.25)
