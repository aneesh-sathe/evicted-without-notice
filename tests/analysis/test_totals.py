"""The registered test on per-template totals (#34): both branches, and where the switch sits."""

import math
from fractions import Fraction

import pytest

from evn.analysis.permutation import Paired
from evn.analysis.totals import SIGN_FLIP, TEMPLATE_Z, normal_p_value, totals_test


def paired(values: dict[str, int]) -> tuple[Paired, dict[str, str]]:
    """Scenario contributions keyed `template-scenario`, and the template of each."""
    ids = sorted(values)
    return (
        Paired(tuple(Fraction(values[one]) for one in ids), tuple(ids), ()),
        {one: one.split("-")[0] for one in ids},
    )


def test_the_normal_test_is_the_mean_template_total_over_its_standard_error() -> None:
    totals = [Fraction(1), Fraction(2), Fraction(3), Fraction(2)]
    z = 8 / math.sqrt(4 * (2 / 3))
    assert normal_p_value(totals) == pytest.approx(math.erfc(z / math.sqrt(2)), rel=1e-12)


def test_totals_with_no_spread_reject_unless_they_sum_to_zero() -> None:
    """`evidence/32/power.py`'s two edge cases, which the registered power figures used."""
    assert normal_p_value([Fraction(1)] * 5) == 0.0
    assert normal_p_value([Fraction(0)] * 5) == 1.0


def test_many_disagreeing_scenarios_get_the_normal_test() -> None:
    values = {
        f"t{index:02d}-s{one}": (1 if index % 3 else -1) for index in range(20) for one in (0, 1)
    }
    found = totals_test(*paired(values))
    assert found.discordant == 40
    assert found.method == TEMPLATE_Z
    assert found.templates == 20 and found.scenarios == 40
    assert found.estimate == pytest.approx(sum(values.values()) / 40)


def test_few_disagreeing_scenarios_flip_signs_per_template_not_per_scenario() -> None:
    """Two scenarios of one template and one of another all point one way. Flipping per scenario
    would give 2 of 8 patterns at least this far out; flipping the template totals (2 and 1) gives
    2 of 4, because the two scenarios of a template keep one sign."""
    found = totals_test(*paired({"t0-s0": 1, "t0-s1": 1, "t1-s0": 1, "t2-s0": 0}))
    assert found.method == SIGN_FLIP
    assert found.discordant == 3
    assert found.p_value == pytest.approx(2 / 4)


def test_the_switch_threshold_moves_the_test() -> None:
    values = {f"t{index:02d}-s0": 1 for index in range(5)}
    assert totals_test(*paired(values)).method == SIGN_FLIP
    assert totals_test(*paired(values), disagreement=0).method == TEMPLATE_Z


def test_one_template_is_not_enough_for_a_template_level_test() -> None:
    found = totals_test(*paired({"t0-s0": 1, "t0-s1": 1}))
    assert found.p_value is None
    assert "fewer than the 2" in found.warning
