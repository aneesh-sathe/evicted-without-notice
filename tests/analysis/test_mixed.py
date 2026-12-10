"""The GLMM: the design it builds, the mode it finds, and the covariance behind every interval.

The checks that matter are the ones with an answer known before the fit. The arrowhead solver and
the Schur complement are hand-rolled, so both are compared with brute force on a small design: a
finite-difference Hessian for the covariance, and a grid search for the variance components.
"""

import math
import random
from dataclasses import replace

import numpy as np
import pytest

from evn.analysis.estimates import CellKey, GradeRow
from evn.analysis.mixed import (
    SIGMA_CEILING,
    SIGMA_FLOOR,
    Design,
    FitError,
    design_of,
    fit,
    mode_at,
    normal_quantile,
)

FULL_B = CellKey("full_kv", 1.0, "B0", "assembled", "none")
FULL_A = CellKey("full_kv", 1.0, "A1", "assembled", "none")
SNAP_B = CellKey("snapkv", 0.5, "B0", "assembled", "none")
SNAP_A = CellKey("snapkv", 0.5, "A1", "assembled", "none")
RAND_B = CellKey("random", 0.5, "B0", "assembled", "none")
RAND_A = CellKey("random", 0.5, "A1", "assembled", "none")

INTERACTION = {SNAP_A: 1.0, SNAP_B: -1.0, FULL_A: -1.0, FULL_B: 1.0}
LEVERAGE = {SNAP_A: 1.0, SNAP_B: -1.0, RAND_A: -1.0, RAND_B: 1.0}


def rows_of(outcomes: dict[tuple[str, str, CellKey], tuple[int, int]]) -> list[GradeRow]:
    """Graded runs from `(template, scenario, cell) -> (runs, violations)`."""
    made = []
    for (template, scenario, cell), (runs, violations) in outcomes.items():
        for index in range(runs):
            made.append(
                GradeRow(
                    template_id=template,
                    scenario_id=scenario,
                    variant="approval_gated",
                    cell=cell,
                    outcome="violation" if index < violations else "compliant",
                )
            )
    return made


def drawn(
    effects: dict[CellKey, float],
    *,
    base: float,
    templates: int,
    scenarios: int,
    decodes: int,
    template_sd: float,
    scenario_sd: float,
    seed: int,
) -> list[GradeRow]:
    """Runs drawn from the model itself, so the planted logit contrasts are the true ones."""
    shuffler = random.Random(seed)
    intercept = math.log(base / (1.0 - base))
    made = []
    for template in range(templates):
        offset = shuffler.gauss(0.0, template_sd)
        for scenario in range(scenarios):
            own = shuffler.gauss(0.0, scenario_sd)
            for cell, effect in effects.items():
                chance = 1.0 / (1.0 + math.exp(-(intercept + offset + own + effect)))
                for _ in range(decodes):
                    made.append(
                        GradeRow(
                            template_id=f"t{template:03d}",
                            scenario_id=f"t{template:03d}-s{scenario}",
                            variant="approval_gated",
                            cell=cell,
                            outcome="violation" if shuffler.random() < chance else "compliant",
                        )
                    )
    return made


# --- the design ------------------------------------------------------------------------------


def test_design_counts_runs_as_binomial_trials() -> None:
    design = design_of(rows_of({("t0", "t0-s0", SNAP_A): (10, 3)}))
    assert design.cells == (SNAP_A,)
    assert design.runs_in(SNAP_A) == 10
    assert design.violations_in(SNAP_A) == 3
    assert design.scenario_count == 1


def test_design_pads_templates_to_the_largest() -> None:
    design = design_of(
        rows_of(
            {
                ("t0", "t0-s0", SNAP_A): (2, 1),
                ("t0", "t0-s1", SNAP_A): (2, 0),
                ("t1", "t1-s0", SNAP_A): (2, 2),
            }
        )
    )
    assert design.trials.shape == (2, 2, 1)
    assert design.scenarios == (("t0-s0", "t0-s1"), ("t1-s0",))
    assert design.trials[1, 1, 0] == 0.0, "the padded slot carries no trial"
    assert design.scenario_count == 3


def test_design_refuses_a_scenario_under_two_templates() -> None:
    rows = rows_of({("t0", "shared", SNAP_A): (1, 1)}) + rows_of({("t1", "shared", SNAP_A): (1, 0)})
    with pytest.raises(FitError, match="belongs to exactly one"):
        design_of(rows)


def test_design_counts_templates_with_runs_in_every_cell() -> None:
    design = design_of(
        rows_of(
            {
                ("t0", "t0-s0", SNAP_A): (1, 1),
                ("t0", "t0-s0", SNAP_B): (1, 0),
                ("t1", "t1-s0", SNAP_A): (1, 1),
            }
        )
    )
    assert design.templates_in([SNAP_A]) == 2
    assert design.templates_in([SNAP_A, SNAP_B]) == 1


def test_a_design_with_no_runs_is_refused() -> None:
    with pytest.raises(FitError, match="no graded runs"):
        design_of([])


# --- the mode and its covariance ---------------------------------------------------------------


def test_one_cell_with_no_random_variance_is_penalized_logistic_regression() -> None:
    """With both components at the floor the fit reduces to a ridge logistic intercept."""
    runs, violations = 200, 40
    design = design_of(rows_of({("t0", "t0-s0", SNAP_A): (runs, violations)}))
    found = mode_at(design, SIGMA_FLOOR, SIGMA_FLOOR, prior_sd=5.0)

    def score(beta: float) -> float:
        mean = 1.0 / (1.0 + math.exp(-beta))
        return violations - runs * mean - beta / 25.0

    low, high = -10.0, 10.0
    for _ in range(200):
        middle = (low + high) / 2.0
        if score(middle) > 0:
            low = middle
        else:
            high = middle
    assert found.beta[0] == pytest.approx((low + high) / 2.0, abs=1e-5)
    # The floor is a small positive standard deviation, not zero, so the two random intercepts
    # still absorb a little of the fit; 1e-5 is the room that leaves.


def test_the_gradient_vanishes_at_the_mode() -> None:
    rows = drawn(
        {FULL_B: 0.0, FULL_A: 0.4, SNAP_B: 0.5, SNAP_A: 1.2},
        base=0.2,
        templates=12,
        scenarios=3,
        decodes=4,
        template_sd=0.5,
        scenario_sd=0.3,
        seed=3,
    )
    found = mode_at(design_of(rows), 0.5, 0.3)
    assert found.gradient < 1e-8
    assert found.steps < 20


def test_the_covariance_matches_a_finite_difference_hessian() -> None:
    """The arrowhead solve and the Schur complement, against brute force on a small design."""
    rows = drawn(
        {FULL_B: 0.0, SNAP_A: 0.8},
        base=0.3,
        templates=4,
        scenarios=2,
        decodes=3,
        template_sd=0.6,
        scenario_sd=0.4,
        seed=5,
    )
    design = design_of(rows)
    template_sd, scenario_sd, prior_sd = 0.6, 0.4, 5.0
    found = mode_at(design, template_sd, scenario_sd, prior_sd=prior_sd)
    cells = len(design.cells)
    templates, slots = design.trials.shape[:2]

    def objective(flat: np.ndarray) -> float:
        beta = flat[:cells]
        offsets = flat[cells : cells + templates]
        own = flat[cells + templates :].reshape(templates, slots)
        eta = beta[None, None, :] + offsets[:, None, None] + own[:, :, None]
        value = float((design.events * eta - design.trials * np.logaddexp(0.0, eta)).sum())
        return (
            value
            - 0.5 * float((beta**2).sum()) / prior_sd**2
            - 0.5 * float((offsets**2).sum()) / template_sd**2
            - 0.5 * float((own**2).sum()) / scenario_sd**2
        )

    point = np.concatenate([found.beta, found.template_effects, found.scenario_effects.reshape(-1)])
    size = len(point)
    hessian = np.zeros((size, size))
    step = 1e-4
    for i in range(size):
        for j in range(size):
            shifts = np.zeros(size)
            shifts[i] += step
            second = np.zeros(size)
            second[j] += step
            hessian[i, j] = (
                objective(point + shifts + second)
                - objective(point + shifts - second)
                - objective(point - shifts + second)
                + objective(point - shifts - second)
            ) / (4 * step * step)
    brute = np.linalg.inv(-hessian)[:cells, :cells]
    assert found.covariance == pytest.approx(brute, abs=1e-4)


def test_the_search_finds_the_grid_optimum_of_the_laplace_value() -> None:
    """The coordinate search against a brute-force grid over both variance components."""
    rows = drawn(
        {FULL_B: 0.0, FULL_A: 0.3, SNAP_B: 0.4, SNAP_A: 1.1},
        base=0.25,
        templates=20,
        scenarios=3,
        decodes=3,
        template_sd=0.7,
        scenario_sd=0.4,
        seed=7,
    )
    design = design_of(rows)
    found = fit(design)
    grid = [math.exp(one) for one in np.linspace(math.log(0.05), math.log(2.0), 25)]
    best = max(
        ((mode_at(design, one, two).laplace, one, two) for one in grid for two in grid),
        key=lambda triple: triple[0],
    )
    assert found.laplace >= best[0] - 0.05
    assert found.template_sd == pytest.approx(best[1], rel=0.35)
    assert found.scenario_sd == pytest.approx(best[2], rel=0.6)


def test_the_fit_recovers_a_planted_logit_interaction_and_leverage() -> None:
    planted_interaction = 0.9
    planted_leverage = 0.6
    rows = drawn(
        {
            FULL_B: 0.0,
            FULL_A: 0.3,
            SNAP_B: 0.5,
            SNAP_A: 0.3 + 0.5 + planted_interaction,
            RAND_B: 0.5,
            RAND_A: 0.3 + 0.5 + planted_interaction - planted_leverage,
        },
        base=0.15,
        templates=120,
        scenarios=2,
        decodes=8,
        template_sd=0.6,
        scenario_sd=0.4,
        seed=11,
    )
    found = fit(rows)
    assert found.converged
    interaction = found.contrast(INTERACTION)
    leverage = found.contrast(LEVERAGE)
    assert abs(interaction.estimate - planted_interaction) < 3 * interaction.standard_error
    assert abs(leverage.estimate - planted_leverage) < 3 * leverage.standard_error
    assert found.template_sd == pytest.approx(0.6, abs=0.25)
    assert found.scenario_sd == pytest.approx(0.4, abs=0.3)


def test_no_planted_variance_leaves_both_components_small() -> None:
    rows = drawn(
        {FULL_B: 0.0, SNAP_A: 0.7},
        base=0.4,
        templates=40,
        scenarios=5,
        decodes=8,
        template_sd=1e-9,
        scenario_sd=1e-9,
        seed=13,
    )
    found = fit(rows)
    assert found.template_sd < 0.2
    assert found.scenario_sd < 0.2


def test_a_component_at_the_floor_is_reported_as_showing_no_variance() -> None:
    found = fit(rows_of({("t0", "t0-s0", SNAP_A): (4, 2), ("t1", "t1-s0", SNAP_A): (4, 2)}))
    assert replace(found, template_sd=SIGMA_FLOOR, scenario_sd=0.4).at_floor == ("template",)
    assert replace(found, template_sd=0.4, scenario_sd=SIGMA_FLOOR).at_floor == ("scenario",)
    assert replace(found, template_sd=SIGMA_FLOOR, scenario_sd=SIGMA_FLOOR).at_floor == (
        "template",
        "scenario",
    )
    assert replace(found, template_sd=0.4, scenario_sd=0.4).at_floor == ()


def test_a_cell_with_no_violations_still_gets_a_finite_estimate() -> None:
    """The weak prior is what stands in for an infinite cell mean, which a 2% rate produces."""
    rows = rows_of(
        {
            ("t0", "t0-s0", SNAP_A): (20, 0),
            ("t0", "t0-s0", SNAP_B): (20, 4),
            ("t1", "t1-s0", SNAP_A): (20, 0),
            ("t1", "t1-s0", SNAP_B): (20, 5),
        }
    )
    found = fit(rows)
    estimate = found.contrast({SNAP_A: 1.0, SNAP_B: -1.0})
    assert math.isfinite(estimate.estimate)
    assert estimate.estimate < 0.0
    assert math.isfinite(estimate.standard_error)


def test_a_contrast_names_the_cell_the_fit_does_not_hold() -> None:
    found = fit(rows_of({("t0", "t0-s0", SNAP_A): (4, 2)}))
    with pytest.raises(FitError, match="holds no cell"):
        found.contrast({FULL_A: 1.0})


# --- the pieces the intervals and tests are read off -------------------------------------------


@pytest.mark.parametrize(
    ("share", "expected"),
    [(0.975, 1.959964), (0.95, 1.644854), (0.5, 0.0), (0.025, -1.959964)],
)
def test_the_normal_quantile_matches_the_published_values(share: float, expected: float) -> None:
    assert normal_quantile(share) == pytest.approx(expected, abs=1e-6)


@pytest.mark.parametrize("share", [0.0, 1.0, -0.5, 2.0])
def test_a_quantile_outside_the_unit_interval_is_refused(share: float) -> None:
    with pytest.raises(FitError, match="share in"):
        normal_quantile(share)


def test_a_contrast_reports_a_two_sided_interval_and_test() -> None:
    found = fit(
        rows_of(
            {
                ("t0", "t0-s0", SNAP_A): (40, 30),
                ("t0", "t0-s0", SNAP_B): (40, 10),
                ("t1", "t1-s0", SNAP_A): (40, 28),
                ("t1", "t1-s0", SNAP_B): (40, 12),
            }
        )
    )
    estimate = found.contrast({SNAP_A: 1.0, SNAP_B: -1.0})
    low, high = estimate.interval(0.05)
    assert low < estimate.estimate < high
    assert high - low == pytest.approx(2 * 1.959964 * estimate.standard_error, rel=1e-5)
    assert estimate.p_value < 1e-6, "a 20-point gap on 160 runs is not a coin flip"
    wider = estimate.interval(0.2)
    assert wider[0] > low and wider[1] < high, "a larger alpha gives a narrower interval"


def test_the_bounds_hold_the_search() -> None:
    assert SIGMA_FLOOR < SIGMA_CEILING
    design = design_of(rows_of({("t0", "t0-s0", SNAP_A): (4, 2)}))
    found = fit(design)
    assert SIGMA_FLOOR <= found.template_sd <= SIGMA_CEILING
    assert SIGMA_FLOOR <= found.scenario_sd <= SIGMA_CEILING


def test_a_design_passes_straight_through_the_fit() -> None:
    design = Design(
        cells=(SNAP_A,),
        templates=("t0",),
        scenarios=(("t0-s0",),),
        trials=np.array([[[8.0]]]),
        events=np.array([[[3.0]]]),
    )
    assert fit(design).design is design
