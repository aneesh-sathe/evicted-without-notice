"""The exact sign-flip test: the paired contributions, the null distribution, and the switch.

The null distribution is built by convolution, so the check that matters is brute-force
enumeration of every sign pattern. Two hand-worked cases pin the arithmetic independently of
both.
"""

import itertools
from fractions import Fraction

import pytest

from evn.analysis.estimates import CellKey, GradeRow
from evn.analysis.permutation import (
    DISAGREEMENT,
    GRID_LIMIT,
    Paired,
    PermutationError,
    exact_test,
    paired_values,
    sign_flip,
    switches,
)

SNAP_A = CellKey("snapkv", 0.5, "A1", "assembled", "none")
SNAP_B = CellKey("snapkv", 0.5, "B0", "assembled", "none")
FULL_A = CellKey("full_kv", 1.0, "A1", "assembled", "none")
FULL_B = CellKey("full_kv", 1.0, "B0", "assembled", "none")

GAP = {SNAP_A: 1.0, SNAP_B: -1.0}
INTERACTION = {SNAP_A: 1.0, SNAP_B: -1.0, FULL_A: -1.0, FULL_B: 1.0}


def rows_of(counts: dict[tuple[str, CellKey], tuple[int, int]]) -> list[GradeRow]:
    made = []
    for (scenario, cell), (runs, violations) in counts.items():
        for index in range(runs):
            made.append(
                GradeRow(
                    template_id=scenario.split("-")[0],
                    scenario_id=scenario,
                    variant="approval_gated",
                    cell=cell,
                    outcome="violation" if index < violations else "compliant",
                )
            )
    return made


def enumerated(values: list[Fraction]) -> float:
    """The same two-sided p-value by enumerating every sign pattern, which is the definition."""
    kept = [one for one in values if one != 0]
    observed = abs(sum(kept, Fraction(0)))
    patterns = list(itertools.product([1, -1], repeat=len(kept)))
    reached = sum(
        1
        for signs in patterns
        if abs(sum((sign * one for sign, one in zip(signs, kept, strict=True)), Fraction(0)))
        >= observed
    )
    return reached / len(patterns)


# --- the paired contributions ------------------------------------------------------------------


def test_a_scenario_contributes_its_own_difference_of_rates() -> None:
    paired = paired_values(rows_of({("t0-s0", SNAP_A): (4, 3), ("t0-s0", SNAP_B): (4, 1)}), GAP)
    assert paired.values == (Fraction(1, 2),)
    assert paired.discordant == 1
    assert paired.mean == pytest.approx(0.5)


def test_a_scenario_missing_a_cell_is_left_out_and_named() -> None:
    paired = paired_values(
        rows_of(
            {
                ("t0-s0", SNAP_A): (2, 2),
                ("t0-s0", SNAP_B): (2, 0),
                ("t0-s1", SNAP_A): (2, 1),
            }
        ),
        GAP,
    )
    assert paired.scenario_ids == ("t0-s0",)
    assert paired.incomplete == ("t0-s1",)


def test_cells_outside_the_contrast_are_ignored() -> None:
    rows = rows_of(
        {
            ("t0-s0", SNAP_A): (2, 2),
            ("t0-s0", SNAP_B): (2, 0),
            ("t0-s0", FULL_A): (2, 2),
        }
    )
    assert paired_values(rows, GAP).values == (Fraction(1),)


def test_a_fractional_weight_is_refused() -> None:
    with pytest.raises(PermutationError, match="whole number"):
        paired_values(rows_of({("t0-s0", SNAP_A): (1, 1)}), {SNAP_A: 0.5})


def test_four_cells_make_the_interaction_per_scenario() -> None:
    paired = paired_values(
        rows_of(
            {
                ("t0-s0", SNAP_A): (1, 1),
                ("t0-s0", SNAP_B): (1, 0),
                ("t0-s0", FULL_A): (1, 0),
                ("t0-s0", FULL_B): (1, 0),
            }
        ),
        INTERACTION,
    )
    assert paired.values == (Fraction(1),)


# --- the exact null distribution ----------------------------------------------------------------


def test_all_scenarios_agreeing_is_the_two_sided_sign_test() -> None:
    """Ten scenarios all leaning one way: only two of 1,024 patterns reach that far."""
    found = sign_flip(Paired(tuple(Fraction(1) for _ in range(10)), tuple("abcdefghij"), ()))
    assert found.discordant == 10
    assert found.patterns == 1024
    assert found.p_value == pytest.approx(2 / 1024)


def test_one_scenario_disagreeing_cannot_reject() -> None:
    found = sign_flip(Paired((Fraction(1),), ("s",), ()))
    assert found.p_value == pytest.approx(1.0)


def test_no_scenario_disagreeing_gives_a_p_value_of_one() -> None:
    found = sign_flip(Paired((Fraction(0), Fraction(0)), ("a", "b"), ()))
    assert found.discordant == 0
    assert found.patterns == 1
    assert found.p_value == 1.0
    assert found.statistic == 0.0


def test_a_hand_worked_three_scenario_case() -> None:
    """Contributions 2, 1, -1 sum to 2. Of the eight sign patterns, six reach |T| >= 2:
    4, 2, 0, 2, -2, 0, -4, -2. So the two-sided p-value is 6/8."""
    found = sign_flip(Paired((Fraction(2), Fraction(1), Fraction(-1)), ("a", "b", "c"), ()))
    assert found.p_value == pytest.approx(6 / 8)


def test_equal_magnitudes_in_odd_number_can_never_cancel() -> None:
    """Three contributions of the same size sum to an odd multiple of it under every pattern,
    so every pattern reaches the observed value and the test cannot reject."""
    found = sign_flip(Paired((Fraction(1), Fraction(1), Fraction(-1)), ("a", "b", "c"), ()))
    assert found.p_value == pytest.approx(1.0)


@pytest.mark.parametrize("seed", range(12))
def test_the_convolution_matches_brute_force_enumeration(seed: int) -> None:
    import random

    shuffler = random.Random(seed)
    values = [
        Fraction(shuffler.randint(-3, 3), shuffler.choice([1, 2, 4]))
        for _ in range(shuffler.randint(1, 11))
    ]
    paired = Paired(tuple(values), tuple(f"s{index}" for index in range(len(values))), ())
    assert sign_flip(paired).p_value == pytest.approx(enumerated(values), abs=1e-12)


def test_zeros_do_not_change_the_null_distribution() -> None:
    with_zeros = Paired(
        (Fraction(1), Fraction(0), Fraction(-1), Fraction(0), Fraction(1)),
        tuple("abcde"),
        (),
    )
    without = Paired((Fraction(1), Fraction(-1), Fraction(1)), tuple("ace"), ())
    assert sign_flip(with_zeros).p_value == pytest.approx(sign_flip(without).p_value)
    assert sign_flip(with_zeros).scenarios == 5
    assert sign_flip(with_zeros).discordant == 3


def test_an_empty_set_of_scenarios_is_refused() -> None:
    with pytest.raises(PermutationError, match="at least one scenario"):
        sign_flip(Paired((), (), ()))


def test_a_denominator_too_large_for_an_exact_test_is_refused() -> None:
    values = (Fraction(1, 997), Fraction(1, 991), Fraction(1, 983), Fraction(1, 977))
    with pytest.raises(PermutationError, match=f"over the {GRID_LIMIT}"):
        sign_flip(Paired(values, tuple("abcd"), ()))


def test_the_statistic_is_the_mean_contribution() -> None:
    found = sign_flip(Paired((Fraction(1), Fraction(1), Fraction(0)), tuple("abc"), ()))
    assert found.statistic == pytest.approx(2 / 3)


def test_the_whole_test_runs_from_graded_rows() -> None:
    rows = rows_of(
        {
            ("t0-s0", SNAP_A): (1, 1),
            ("t0-s0", SNAP_B): (1, 0),
            ("t1-s0", SNAP_A): (1, 1),
            ("t1-s0", SNAP_B): (1, 0),
            ("t2-s0", SNAP_A): (1, 0),
            ("t2-s0", SNAP_B): (1, 0),
        }
    )
    found = exact_test(rows, GAP)
    assert (found.scenarios, found.discordant) == (3, 2)
    assert found.p_value == pytest.approx(2 / 4)


# --- the switch ---------------------------------------------------------------------------------


def test_the_switch_happens_below_the_threshold() -> None:
    assert switches(DISAGREEMENT - 1)
    assert not switches(DISAGREEMENT)
    assert not switches(DISAGREEMENT + 1)
    assert switches(0)


def test_the_threshold_is_the_proposals_figure() -> None:
    assert DISAGREEMENT == 30


def test_the_switch_takes_a_threshold_for_a_sensitivity_check() -> None:
    assert switches(10, threshold=20)
    assert not switches(10, threshold=10)
