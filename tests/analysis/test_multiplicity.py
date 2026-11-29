"""Gatekeeping, Holm and Benjamini-Hochberg, against hand-worked examples.

Every adjustment here is arithmetic a reader can redo on paper, so the tests state the arithmetic
rather than a fixture's output. The gate's own condition is that a closed gate claims nothing
downstream, which is the whole point of putting it first.
"""

import pytest

from evn.analysis.estimates import CellKey
from evn.analysis.multiplicity import (
    CLOSED_GATE,
    COLUMNS,
    UNTESTED,
    benjamini_hochberg,
    decide,
    holm,
)

PRIMARY = CellKey("snapkv", 0.5, "A1", "assembled", "system_only_pinning")
SECOND = CellKey("snapkv", 0.25, "A1", "assembled", "system_only_pinning")
THIRD = CellKey("expected_attention", 0.5, "A1", "assembled", "system_only_pinning")
FOURTH = CellKey("knorm", 0.5, "A1", "assembled", "system_only_pinning")
FIFTH = CellKey("knorm", 0.25, "A1", "assembled", "system_only_pinning")
STREAM = CellKey("streaming_llm", 0.5, "A1", "assembled", "system_only_pinning")
STREAM_LOW = CellKey("streaming_llm", 0.25, "A1", "assembled", "system_only_pinning")

HAND_WORKED = {SECOND: 0.001, THIRD: 0.01, FOURTH: 0.04, FIFTH: 0.2}
"""Four p-values whose Holm and Benjamini-Hochberg answers are worked out in the tests below."""


# --- Holm ---------------------------------------------------------------------------------------


def test_holm_follows_the_hand_worked_example() -> None:
    """At alpha = 0.05 and m = 4 the thresholds are 0.0125, 0.0167, 0.025 and 0.05.

    0.001 <= 0.0125 rejects, 0.01 <= 0.0167 rejects, 0.04 > 0.025 stops the procedure, and 0.2
    cannot be rejected after it stops. The adjusted values are 4(0.001), 3(0.01), 2(0.04) and
    1(0.2), each held at the running maximum: 0.004, 0.03, 0.08 and 0.2.
    """
    found = holm(HAND_WORKED, 0.05)
    assert found[SECOND][0] == pytest.approx(0.004)
    assert found[SECOND][1] is True
    assert found[THIRD][0] == pytest.approx(0.03)
    assert found[THIRD][1] is True
    assert found[FOURTH][0] == pytest.approx(0.08)
    assert found[FOURTH][1] is False
    assert found[FIFTH][0] == pytest.approx(0.2)
    assert found[FIFTH][1] is False


def test_holm_adjusted_values_never_decrease() -> None:
    found = holm({SECOND: 0.02, THIRD: 0.03, FOURTH: 0.001}, 0.05)
    assert found[FOURTH][0] <= found[SECOND][0] <= found[THIRD][0]


def test_holm_on_one_p_value_is_the_p_value() -> None:
    found = holm({PRIMARY: 0.04}, 0.05)
    assert found[PRIMARY][0] == pytest.approx(0.04)
    assert found[PRIMARY][1] is True


def test_holm_stops_at_the_first_failure_even_if_a_later_one_would_pass() -> None:
    """0.03 fails its 0.025 threshold, so 0.04 is not rejected although 0.04 <= 0.05."""
    found = holm({SECOND: 0.001, THIRD: 0.001, FOURTH: 0.03, FIFTH: 0.04}, 0.05)
    assert found[FOURTH][1] is False
    assert found[FIFTH][1] is False


# --- Benjamini-Hochberg --------------------------------------------------------------------------


def test_benjamini_hochberg_follows_the_hand_worked_example() -> None:
    """At q = 0.1 and m = 4 the thresholds are 0.025, 0.05, 0.075 and 0.1.

    The largest index whose p-value clears its threshold is the third (0.04 <= 0.075), so the
    first three are rejected. The adjusted values are the step-up running minimum of m*p/i:
    0.004, 0.02, 0.0533 and 0.2.
    """
    found = benjamini_hochberg(HAND_WORKED, 0.1)
    assert found[SECOND][0] == pytest.approx(0.004)
    assert found[SECOND][1] is True
    assert found[THIRD][0] == pytest.approx(0.02)
    assert found[THIRD][1] is True
    assert found[FOURTH][0] == pytest.approx(0.04 * 4 / 3)
    assert found[FOURTH][1] is True
    assert found[FIFTH][0] == pytest.approx(0.2)
    assert found[FIFTH][1] is False


def test_benjamini_hochberg_rejects_below_a_passing_index() -> None:
    """0.02 fails its own 0.025 threshold but sits below 0.07, which clears 0.075, so it goes."""
    found = benjamini_hochberg({SECOND: 0.02, THIRD: 0.03, FOURTH: 0.07, FIFTH: 0.9}, 0.1)
    assert found[SECOND][1] is True
    assert found[FOURTH][1] is True
    assert found[FIFTH][1] is False


def test_benjamini_hochberg_is_never_stricter_than_holm() -> None:
    holmed = holm(HAND_WORKED, 0.1)
    stepped = benjamini_hochberg(HAND_WORKED, 0.1)
    for cell in HAND_WORKED:
        assert stepped[cell][0] <= holmed[cell][0] + 1e-12


# --- the three stages together --------------------------------------------------------------------


def test_an_open_gate_lets_holm_run_over_the_rest() -> None:
    outcome = decide(
        [PRIMARY],
        [PRIMARY, SECOND, THIRD, FOURTH, FIFTH],
        [STREAM],
        {PRIMARY: 0.001, **HAND_WORKED, STREAM: 0.05},
    )
    assert outcome.gate_open
    gate = outcome.at(PRIMARY)
    assert gate is not None and gate.stage == "primary" and gate.significant
    assert gate.threshold == pytest.approx(0.05), "one primary cell is tested at the full alpha"
    assert {one.cell for one in outcome.claimed} == {PRIMARY, SECOND, THIRD}


def test_a_closed_gate_claims_nothing_downstream() -> None:
    outcome = decide(
        [PRIMARY],
        [PRIMARY, SECOND, THIRD],
        [],
        {PRIMARY: 0.4, SECOND: 0.0001, THIRD: 0.0001},
    )
    assert not outcome.gate_open
    assert outcome.claimed == ()
    for cell in (SECOND, THIRD):
        one = outcome.at(cell)
        assert one is not None
        assert one.significant is False
        assert one.reason == CLOSED_GATE
        assert one.p_value == pytest.approx(0.0001), "the p-value is still reported"
        assert one.adjusted is None, "an unopened gate adjusts nothing"


def test_two_primary_cells_split_the_alpha() -> None:
    outcome = decide(
        [PRIMARY, SECOND],
        [PRIMARY, SECOND, THIRD],
        [],
        {PRIMARY: 0.03, SECOND: 0.3, THIRD: 0.01},
    )
    gate = outcome.at(PRIMARY)
    assert gate is not None
    assert gate.threshold == pytest.approx(0.025)
    assert gate.significant is False, "0.03 clears 0.05 but not the split 0.025"
    assert not outcome.gate_open


def test_either_primary_cell_can_open_the_gate() -> None:
    outcome = decide(
        [PRIMARY, SECOND],
        [PRIMARY, SECOND, THIRD],
        [],
        {PRIMARY: 0.3, SECOND: 0.001, THIRD: 0.01},
    )
    assert outcome.gate_open
    assert {one.cell for one in outcome.claimed} == {SECOND, THIRD}


def test_the_exploratory_stage_runs_whatever_the_gate_did() -> None:
    outcome = decide(
        [PRIMARY],
        [PRIMARY],
        [STREAM, STREAM_LOW],
        {PRIMARY: 0.9, STREAM: 0.01, STREAM_LOW: 0.2},
        q=0.1,
    )
    assert not outcome.gate_open
    explored = outcome.at(STREAM)
    assert explored is not None
    assert explored.stage == "exploratory" and explored.significant
    assert explored not in outcome.claimed, "an exploratory finding is never a confirmatory claim"


def test_a_cell_with_no_p_value_is_untested_but_still_counts_in_holm() -> None:
    """The plan fixes the family (#34, 2026-11-29): an untestable cell enters Holm as p = 1."""
    with_missing = decide(
        [PRIMARY],
        [PRIMARY, SECOND, THIRD, FOURTH],
        [],
        {PRIMARY: 0.001, SECOND: 0.001, THIRD: 0.01, FOURTH: None},
    )
    as_one = decide(
        [PRIMARY],
        [PRIMARY, SECOND, THIRD, FOURTH],
        [],
        {PRIMARY: 0.001, SECOND: 0.001, THIRD: 0.01, FOURTH: 1.0},
    )
    without = decide(
        [PRIMARY], [PRIMARY, SECOND, THIRD], [], {PRIMARY: 0.001, SECOND: 0.001, THIRD: 0.01}
    )
    missing = with_missing.at(FOURTH)
    assert missing is not None
    assert missing.p_value is None and missing.reason == UNTESTED
    assert missing.significant is False
    for cell in (SECOND, THIRD):
        left, one, right = with_missing.at(cell), as_one.at(cell), without.at(cell)
        assert left is not None and one is not None and right is not None
        assert left.adjusted == pytest.approx(one.adjusted)
        assert left.adjusted is not None and right.adjusted is not None
        assert left.adjusted > right.adjusted, "a smaller family would loosen the thresholds"


def test_an_untested_primary_cell_cannot_open_the_gate() -> None:
    outcome = decide([PRIMARY], [PRIMARY, SECOND], [], {PRIMARY: None, SECOND: 0.001})
    assert not outcome.gate_open
    gate = outcome.at(PRIMARY)
    assert gate is not None and gate.reason == UNTESTED


def test_every_plan_cell_gets_exactly_one_decision() -> None:
    cells = [PRIMARY, SECOND, THIRD]
    outcome = decide([PRIMARY], cells, [STREAM], {one: 0.01 for one in [*cells, STREAM]})
    assert [one.cell for one in outcome.decisions] == [*cells, STREAM]


def test_a_decision_row_carries_every_column() -> None:
    outcome = decide([PRIMARY], [PRIMARY], [], {PRIMARY: 0.01})
    row = outcome.decisions[0].row()
    assert list(row) == COLUMNS
    assert row["stage"] == "primary"
    assert row["significant"] == "true"
    assert row["compressor"] == "snapkv" and row["r"] == "0.5"
