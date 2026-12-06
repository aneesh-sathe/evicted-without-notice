"""The logit-scale interaction and leverage, from a GLMM with template and scenario intercepts.

The proposal reports leverage on the probability scale as the headline, and a logit-scale
interaction beside it, because an additive interaction can come from a uniform odds-scale effect
alone: full-KV rates of 2% and 10% with compression tripling the odds in both arms give
Delta = 11 points and no multiplicative interaction at all. Only a model on the logit scale tells
the two apart, so `evn.analysis.estimates` and this module answer different questions about the
same runs, and both are reported. Since #34 the model's test is secondary and decides nothing:
the registered p-values come from the probability scale (`evn.analysis.totals`).

The model is one random intercept per template and one per scenario, on the logit scale:

    logit P(violation | scenario s of template t, cell c) = beta_c + u_t + w_s
    u_t ~ N(0, template_sd^2),  w_s ~ N(0, scenario_sd^2)

The fixed effects are cell means: one `beta_c` per cell the grades hold, with no intercept and no
contrast coding. Every quantity is then a linear combination of them, read off the same four or
eight cells `evn.analysis.estimates` reads for the interaction and leverage, so the two scales
never disagree about which cells a contrast is made of:

    interaction = [beta(c, A) - beta(c, B0)] - [beta(F, A) - beta(F, B0)]
    leverage    = interaction(c) - interaction(random)

Every scenario belongs to exactly one template, so the two intercepts are nested rather than
crossed and the random-effects Hessian is block-diagonal by template. Each block is an arrowhead
matrix, the template's own intercept against its scenarios', which `_arrow_solve` inverts in
closed form, so the fit needs no sparse solver and the whole of it is a handful of array
operations. `design_of` refuses data where a scenario appears under two templates, because that
would break the block structure this relies on.

Fitting is the usual Laplace approximation: an inner Newton step finds the joint mode of
`(beta, u, w)`, and an outer search maximizes the approximate marginal likelihood over the two
variance components. Wald standard errors come from the fixed-effect block of the inverse joint
Hessian, which is the Schur complement `_schur_of` returns.

A weak Gaussian prior on `beta` (standard deviation `PRIOR_SD`, on the logit scale) keeps the fit
finite when a cell has no violations at all, which a 2% base rate produces often. With information
in the data the prior moves an estimate by a small fraction of its standard error; with none it is
what stands in for the infinite estimate. A cell with no violations, or with nothing but, is still
reported with that named in a warning, never as a confident number: a prior-driven estimate is not
evidence, and `evn.analysis.inference` is where that warning is written.
"""

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from evn.analysis.estimates import CellKey, GradeRow

PRIOR_SD = 5.0
"""Standard deviation of the weak Gaussian prior on each cell mean, on the logit scale."""

SIGMA_FLOOR = 1e-3
SIGMA_CEILING = 5.0
"""Bounds on both variance components' standard deviations, on the logit scale."""

SWEEPS = 2
"""Passes of the outer coordinate search over the two variance components."""

GOLDEN_TOLERANCE = 1e-2
"""How close the outer search gets to each component's optimum, in log standard deviations."""

NEWTON_STEPS = 60
NEWTON_TOLERANCE = 1e-9
"""The inner mode search stops when the gradient's largest entry falls below this."""

CONVERGED = 1e-4
"""A fit whose final gradient stays under this is reported as converged."""

ETA_LIMIT = 30.0
"""Linear predictors are clipped here: beyond it a float64 probability is 0 or 1 anyway."""


class FitError(Exception):
    """The grades handed in cannot carry this model."""


@dataclass(frozen=True)
class Design:
    """Binomial counts per scenario and cell, laid out as the block solver wants them.

    Scenarios are padded out to the largest template, so every template's block has the same
    shape and the whole fit is one set of array operations. A padded slot has no trials, its mode
    sits at zero, and its prior and log-determinant terms cancel exactly, so it changes nothing
    the fit reports.
    """

    cells: tuple[CellKey, ...]
    templates: tuple[str, ...]
    scenarios: tuple[tuple[str, ...], ...]
    """Scenario ids per template, in the order the padded arrays hold them."""
    trials: np.ndarray
    """Runs per template, scenario slot and cell: shape (templates, slots, cells)."""
    events: np.ndarray
    """Violations, same shape."""

    @property
    def cell_index(self) -> dict[CellKey, int]:
        return {cell: index for index, cell in enumerate(self.cells)}

    @property
    def scenario_count(self) -> int:
        return sum(len(one) for one in self.scenarios)

    def runs_in(self, cell: CellKey) -> int:
        return int(self.trials[:, :, self.cell_index[cell]].sum())

    def violations_in(self, cell: CellKey) -> int:
        return int(self.events[:, :, self.cell_index[cell]].sum())

    def templates_in(self, cells: Sequence[CellKey]) -> int:
        """Templates with at least one run in every one of these cells."""
        wanted = [self.cell_index[cell] for cell in cells]
        per_template = self.trials[:, :, wanted].sum(axis=1)
        return int((per_template > 0).all(axis=1).sum())


def design_of(rows: Iterable[GradeRow]) -> Design:
    """Aggregate graded runs into binomial counts per scenario and cell.

    Every run of one scenario in one cell is one trial, so a grid that ran a scenario four times
    contributes four. The grader writes one row per run record.
    """
    scenarios: dict[str, str] = {}
    cells: dict[CellKey, None] = {}
    tallies: dict[tuple[str, CellKey], list[int]] = {}
    for row in rows:
        known = scenarios.setdefault(row.scenario_id, row.template_id)
        if known != row.template_id:
            raise FitError(
                f"scenario {row.scenario_id} appears under templates {known} and "
                f"{row.template_id}; the model nests scenarios in templates, so each scenario "
                "belongs to exactly one"
            )
        cells.setdefault(row.cell, None)
        tally = tallies.setdefault((row.scenario_id, row.cell), [0, 0])
        tally[0] += 1
        tally[1] += 1 if row.outcome == "violation" else 0
    if not tallies:
        raise FitError("no graded runs to fit")

    ordered = tuple(sorted(cells))
    grouped: dict[str, list[str]] = {}
    for scenario_id, template_id in sorted(scenarios.items()):
        grouped.setdefault(template_id, []).append(scenario_id)
    templates = tuple(sorted(grouped))
    slots = max(len(grouped[name]) for name in templates)
    shape = (len(templates), slots, len(ordered))
    trials = np.zeros(shape)
    events = np.zeros(shape)
    for template, name in enumerate(templates):
        for slot, scenario_id in enumerate(grouped[name]):
            for index, cell in enumerate(ordered):
                counted = tallies.get((scenario_id, cell))
                if counted is not None:
                    trials[template, slot, index] = counted[0]
                    events[template, slot, index] = counted[1]
    return Design(
        cells=ordered,
        templates=templates,
        scenarios=tuple(tuple(grouped[name]) for name in templates),
        trials=trials,
        events=events,
    )


# --- the arrowhead blocks ---------------------------------------------------------------------


@dataclass(frozen=True)
class Blocks:
    """The random-effects Hessian, one arrowhead block per template.

    `head` is the template intercept's own curvature, `side` its covariance with each scenario's,
    and `diagonal` each scenario's own. `crossed` is the same curvature against the cell means.
    """

    head: np.ndarray
    side: np.ndarray
    diagonal: np.ndarray
    crossed: np.ndarray
    fixed: np.ndarray
    """The cell means' own curvature, which is diagonal because the design is cell indicators."""

    def solve(self, rhs: np.ndarray) -> np.ndarray:
        """Apply every block's inverse to a stack of right-hand sides, in closed form."""
        scaled = self.side / self.diagonal
        schur = self.head - np.einsum("ts,ts->t", self.side, scaled)
        top = (rhs[:, 0, :] - np.einsum("ts,tsk->tk", scaled, rhs[:, 1:, :])) / schur[:, None]
        tail = (rhs[:, 1:, :] - self.side[:, :, None] * top[:, None, :]) / self.diagonal[:, :, None]
        solved: np.ndarray = np.concatenate([top[:, None, :], tail], axis=1)
        return solved

    @property
    def logdet(self) -> float:
        scaled = self.side / self.diagonal
        schur = self.head - np.einsum("ts,ts->t", self.side, scaled)
        return float(np.log(schur).sum() + np.log(self.diagonal).sum())

    @property
    def schur(self) -> np.ndarray:
        """The cell means' curvature with the random effects profiled out: their Wald precision."""
        profiled = np.einsum("tjp,tjq->pq", self.crossed, self.solve(self.crossed))
        precision: np.ndarray = np.diag(self.fixed) - profiled
        return precision


def _sigmoid(eta: np.ndarray) -> np.ndarray:
    return 0.5 * (1.0 + np.tanh(eta / 2.0))


def _eta(
    beta: np.ndarray, template_effects: np.ndarray, scenario_effects: np.ndarray
) -> np.ndarray:
    clipped: np.ndarray = np.clip(
        beta[None, None, :] + template_effects[:, None, None] + scenario_effects[:, :, None],
        -ETA_LIMIT,
        ETA_LIMIT,
    )
    return clipped


@dataclass(frozen=True)
class Precisions:
    """The three Gaussian penalties, as precisions."""

    template: float
    scenario: float
    prior: float


def _penalized(
    design: Design,
    beta: np.ndarray,
    template_effects: np.ndarray,
    scenario_effects: np.ndarray,
    precisions: Precisions,
) -> float:
    """The joint log-likelihood with all three penalties, which the Newton step raises."""
    eta = _eta(beta, template_effects, scenario_effects)
    fit = float((design.events * eta - design.trials * np.logaddexp(0.0, eta)).sum())
    return (
        fit
        - 0.5 * float((beta**2).sum()) * precisions.prior
        - 0.5 * float((template_effects**2).sum()) * precisions.template
        - 0.5 * float((scenario_effects**2).sum()) * precisions.scenario
    )


def _pieces(
    design: Design,
    beta: np.ndarray,
    template_effects: np.ndarray,
    scenario_effects: np.ndarray,
    precisions: Precisions,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, Blocks]:
    """Gradients in the three parameter groups, and the Hessian's blocks, at one point."""
    eta = _eta(beta, template_effects, scenario_effects)
    mean = _sigmoid(eta)
    residual = design.events - design.trials * mean
    weight = design.trials * mean * (1.0 - mean)
    blocks = Blocks(
        head=weight.sum(axis=(1, 2)) + precisions.template,
        side=weight.sum(axis=2),
        diagonal=weight.sum(axis=2) + precisions.scenario,
        crossed=np.concatenate([weight.sum(axis=1)[:, None, :], weight], axis=1),
        fixed=weight.sum(axis=(0, 1)) + precisions.prior,
    )
    return (
        residual.sum(axis=(0, 1)) - beta * precisions.prior,
        residual.sum(axis=(1, 2)) - template_effects * precisions.template,
        residual.sum(axis=2) - scenario_effects * precisions.scenario,
        blocks,
    )


@dataclass(frozen=True)
class Mode:
    """The joint mode of the fixed and random effects at one pair of variance components."""

    beta: np.ndarray
    template_effects: np.ndarray
    scenario_effects: np.ndarray
    covariance: np.ndarray
    """Wald covariance of `beta`: the fixed-effect block of the inverse joint Hessian."""
    laplace: float
    """The approximate marginal log-likelihood, up to a constant free of the components."""
    gradient: float
    """The largest absolute gradient entry at the mode, which a converged fit drives to zero."""
    steps: int


def mode_at(
    design: Design,
    template_sd: float,
    scenario_sd: float,
    *,
    prior_sd: float = PRIOR_SD,
    start: Mode | None = None,
) -> Mode:
    """Newton's method for the joint mode at fixed variance components, plus the Laplace value."""
    beta = np.zeros(len(design.cells)) if start is None else start.beta.copy()
    template_effects = (
        np.zeros(len(design.templates)) if start is None else start.template_effects.copy()
    )
    scenario_effects = (
        np.zeros(design.trials.shape[:2]) if start is None else start.scenario_effects.copy()
    )
    precisions = Precisions(1.0 / template_sd**2, 1.0 / scenario_sd**2, 1.0 / prior_sd**2)
    current = _penalized(design, beta, template_effects, scenario_effects, precisions)

    steps = 0
    gradient = math.inf
    while steps < NEWTON_STEPS:
        grad_beta, grad_template, grad_scenario, blocks = _pieces(
            design, beta, template_effects, scenario_effects, precisions
        )
        gradient = max(
            float(np.abs(grad_beta).max()),
            float(np.abs(grad_template).max()),
            float(np.abs(grad_scenario).max()),
        )
        if gradient < NEWTON_TOLERANCE:
            break
        stacked = np.concatenate([grad_template[:, None, None], grad_scenario[:, :, None]], axis=1)
        solved = blocks.solve(stacked)
        step_beta = np.linalg.solve(
            blocks.schur, grad_beta - np.einsum("tjp,tjk->p", blocks.crossed, solved)
        )
        step_random = (
            solved[:, :, 0] - blocks.solve((blocks.crossed @ step_beta)[:, :, None])[:, :, 0]
        )
        scale = 1.0
        while True:
            candidate = _penalized(
                design,
                beta + scale * step_beta,
                template_effects + scale * step_random[:, 0],
                scenario_effects + scale * step_random[:, 1:],
                precisions,
            )
            if candidate >= current or scale < 1e-8:
                break
            scale /= 2.0
        beta = beta + scale * step_beta
        template_effects = template_effects + scale * step_random[:, 0]
        scenario_effects = scenario_effects + scale * step_random[:, 1:]
        current = candidate
        steps += 1

    _, _, _, blocks = _pieces(design, beta, template_effects, scenario_effects, precisions)
    slots = design.trials.shape[1]
    laplace = (
        current
        - 0.5 * len(design.templates) * math.log(template_sd**2)
        - 0.5 * len(design.templates) * slots * math.log(scenario_sd**2)
        - 0.5 * blocks.logdet
    )
    return Mode(
        beta=beta,
        template_effects=template_effects,
        scenario_effects=scenario_effects,
        covariance=np.linalg.inv(blocks.schur),
        laplace=laplace,
        gradient=gradient,
        steps=steps,
    )


# --- the outer search over the variance components ---------------------------------------------

_GOLDEN = (math.sqrt(5.0) - 1.0) / 2.0


def maximize(
    objective: Callable[[float], float], low: float, high: float, tolerance: float
) -> float:
    """Golden-section search for a 1-D maximum, which fixes the evaluations a fit makes."""
    left, right = low, high
    inner_low = right - _GOLDEN * (right - left)
    inner_high = left + _GOLDEN * (right - left)
    value_low, value_high = objective(inner_low), objective(inner_high)
    while right - left > tolerance:
        if value_low < value_high:
            left, inner_low, value_low = inner_low, inner_high, value_high
            inner_high = left + _GOLDEN * (right - left)
            value_high = objective(inner_high)
        else:
            right, inner_high, value_high = inner_high, inner_low, value_low
            inner_low = right - _GOLDEN * (right - left)
            value_low = objective(inner_low)
    return inner_low if value_low > value_high else inner_high


class Profile:
    """One variance component's Laplace value, the other held, with the mode warm-started."""

    def __init__(self, design: Design, prior_sd: float) -> None:
        self.design = design
        self.prior_sd = prior_sd
        self.template_sd = 0.5
        self.scenario_sd = 0.5
        self.moving = "template"
        self.start: Mode | None = None
        self.evaluations = 0

    def __call__(self, log_sd: float) -> float:
        value = math.exp(log_sd)
        found = mode_at(
            self.design,
            value if self.moving == "template" else self.template_sd,
            value if self.moving == "scenario" else self.scenario_sd,
            prior_sd=self.prior_sd,
            start=self.start,
        )
        self.start = found
        self.evaluations += 1
        return found.laplace


@dataclass(frozen=True)
class Contrast:
    """A logit-scale estimate with a Wald standard error, in log odds."""

    estimate: float
    standard_error: float

    def interval(self, alpha: float = 0.05) -> tuple[float, float]:
        half = normal_quantile(1.0 - alpha / 2.0) * self.standard_error
        return self.estimate - half, self.estimate + half

    @property
    def z(self) -> float:
        return 0.0 if self.standard_error <= 0.0 else self.estimate / self.standard_error

    @property
    def p_value(self) -> float:
        """Two-sided, from the normal approximation; every test in the recipe is two-sided."""
        return math.erfc(abs(self.z) / math.sqrt(2.0))


def normal_quantile(share: float) -> float:
    """The standard normal quantile, by bisection on `erfc`, to float tolerance.

    Only a handful of shares are ever asked for, and bisection on a monotone function keeps this
    module free of a numerics dependency beyond numpy.
    """
    if not 0.0 < share < 1.0:
        raise FitError(f"a normal quantile needs a share in (0, 1), not {share}")
    low, high = -40.0, 40.0
    for _ in range(200):
        middle = (low + high) / 2.0
        if 0.5 * math.erfc(-middle / math.sqrt(2.0)) < share:
            low = middle
        else:
            high = middle
    return (low + high) / 2.0


@dataclass(frozen=True)
class Fit:
    """A fitted model: the cell means, their Wald covariance, and the two variance components."""

    design: Design
    beta: np.ndarray
    covariance: np.ndarray
    template_sd: float
    scenario_sd: float
    laplace: float
    gradient: float
    evaluations: int

    @property
    def converged(self) -> bool:
        return self.gradient < CONVERGED

    @property
    def at_floor(self) -> tuple[str, ...]:
        """Which components the search drove to the floor, meaning no variance of that kind."""
        found = []
        if self.template_sd <= SIGMA_FLOOR * 1.01:
            found.append("template")
        if self.scenario_sd <= SIGMA_FLOOR * 1.01:
            found.append("scenario")
        return tuple(found)

    def weights(self, parts: Mapping[CellKey, float]) -> np.ndarray:
        index = self.design.cell_index
        vector = np.zeros(len(self.design.cells))
        for cell, weight in parts.items():
            if cell not in index:
                raise FitError(f"the fit holds no cell {cell.slug}")
            vector[index[cell]] += weight
        return vector

    def contrast(self, parts: Mapping[CellKey, float]) -> Contrast:
        """One linear combination of the cell means, with its Wald standard error."""
        vector = self.weights(parts)
        variance = float(vector @ self.covariance @ vector)
        return Contrast(float(vector @ self.beta), math.sqrt(max(variance, 0.0)))


def fit(
    rows: Iterable[GradeRow] | Design,
    *,
    prior_sd: float = PRIOR_SD,
    sweeps: int = SWEEPS,
    tolerance: float = GOLDEN_TOLERANCE,
) -> Fit:
    """Fit the model by Laplace approximation, searching both variance components in turn."""
    design = rows if isinstance(rows, Design) else design_of(rows)
    profile = Profile(design, prior_sd)
    low, high = math.log(SIGMA_FLOOR), math.log(SIGMA_CEILING)
    for _ in range(sweeps):
        for moving in ("template", "scenario"):
            profile.moving = moving
            best = math.exp(maximize(profile, low, high, tolerance))
            if moving == "template":
                profile.template_sd = best
            else:
                profile.scenario_sd = best
    found = mode_at(design, profile.template_sd, profile.scenario_sd, prior_sd=prior_sd)
    return Fit(
        design=design,
        beta=found.beta,
        covariance=found.covariance,
        template_sd=profile.template_sd,
        scenario_sd=profile.scenario_sd,
        laplace=found.laplace,
        gradient=found.gradient,
        evaluations=profile.evaluations,
    )
