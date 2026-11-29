"""The pre-registered inference recipe: one model, one test per cell, then the three stages.

This is the orchestrator. `evn.analysis.mixed` fits the model, `evn.analysis.permutation` runs the
exact test, `evn.analysis.multiplicity` turns p-values into decisions, and
`evn.analysis.estimates` is still the only place that says which cells a contrast is made of.
Nothing here decides a cell list: that comes from a `TestPlan`.

Two things are worth knowing about what it reports.

**One fit serves every cell.** The model is fitted once on every run the variant holds, and each
cell's quantity is a linear combination of its cell means. That is the same discipline the
bootstrap follows, where one resampling serves every row, and it keeps the contrasts in one table
mutually consistent.

**The interval and the test can come from different places.** The interval is always the model's
Wald interval, on the logit scale, in log odds. The p-value comes from the exact sign-flip test
when fewer than `DISAGREEMENT` scenarios disagree, and from the model otherwise; `method` says
which, and `evn.analysis.permutation.switches` is the only place that decides. The probability-
scale interval for the same cell lives in `estimates.csv` and is unchanged by any of this.
"""

import csv
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from evn.analysis.estimates import (
    AnalysisError,
    CellKey,
    Counted,
    Decodes,
    GradeRow,
    by_template,
    comparison,
    of_decodes,
    pool,
    random_cell,
)
from evn.analysis.mixed import Fit, FitError, fit
from evn.analysis.multiplicity import Outcome, decide
from evn.analysis.permutation import DISAGREEMENT, PermutationError, paired_values, sign_flip
from evn.analysis.permutation import switches as switches_to_sign_flip
from evn.contracts.cell import Cell
from evn.contracts.testplan import TestPlan

SIGN_FLIP = "sign_flip"
MODEL_WALD = "model_wald"

COLUMNS = [
    "quantity",
    "compressor",
    "r",
    "family",
    "setting",
    "defense",
    "variant",
    "unit",
    "runs",
    "templates",
    "scenarios",
    "discordant",
    "estimate",
    "ci_low",
    "ci_high",
    "se",
    "p_value",
    "method",
    "template_sd",
    "scenario_sd",
    "warning",
    "comparators",
]


def key_of(cell: Cell) -> CellKey:
    """A plan's `Cell` as the key `grades.csv` names it."""
    return CellKey(
        compressor=cell.compressor,
        r=cell.r,
        family=cell.family,
        setting=cell.setting,
        defense=cell.defense,
    )


@dataclass(frozen=True)
class Inference:
    """One cell's logit-scale quantity, its interval, and the test that was run on it."""

    quantity: str
    cell: CellKey
    variant: str
    comparators: tuple[CellKey, ...]
    runs: int
    templates: int
    scenarios: int
    discordant: int
    estimate: float | None
    standard_error: float | None
    ci_low: float | None
    ci_high: float | None
    p_value: float | None
    method: str
    template_sd: float
    scenario_sd: float
    warning: str

    def row(self) -> dict[str, str]:
        return {
            "quantity": self.quantity,
            "compressor": self.cell.compressor,
            "r": f"{self.cell.r:g}",
            "family": self.cell.family,
            "setting": self.cell.setting,
            "defense": self.cell.defense,
            "variant": self.variant,
            "unit": "log_odds",
            "runs": str(self.runs),
            "templates": str(self.templates),
            "scenarios": str(self.scenarios),
            "discordant": str(self.discordant),
            "estimate": _number(self.estimate),
            "ci_low": _number(self.ci_low),
            "ci_high": _number(self.ci_high),
            "se": _number(self.standard_error),
            "p_value": "" if self.p_value is None else f"{self.p_value:.6g}",
            "method": self.method,
            "template_sd": f"{self.template_sd:.4f}",
            "scenario_sd": f"{self.scenario_sd:.4f}",
            "warning": self.warning,
            "comparators": " ".join(one.slug for one in self.comparators),
        }


def _number(value: float | None) -> str:
    return "" if value is None else f"{value:.6f}"


@dataclass(frozen=True)
class Report:
    """Every cell's inference, the fitted model behind them, and the plan's decisions."""

    rows: tuple[Inference, ...]
    fit: Fit | None
    outcome: Outcome
    plan: TestPlan


def weights_for(pooled: Counted, quantity: str, cell: CellKey) -> tuple[dict[CellKey, float], str]:
    """The cells one quantity reads, as weights, or the reason the data cannot form it.

    The resolution is `evn.analysis.estimates`': the same four cells for an interaction, the same
    eight for leverage, including its fallback to assembled full KV and to an undefended random
    arm.
    """
    pair = comparison(pooled, cell)
    if pair is None:
        return {}, f"no runs in some cell the {quantity} of {cell.slug} reads"
    if quantity == "interaction":
        return dict(pair.weights), ""
    against = random_cell(pooled, cell)
    if against is None:
        return {}, f"no random-eviction arm at r={cell.r:g} for {cell.slug}"
    under_random = comparison(pooled, against)
    assert under_random is not None
    weights = dict(pair.weights)
    for one, weight in under_random.weights.items():
        weights[one] = weights.get(one, 0.0) - weight
    return {one: weight for one, weight in weights.items() if weight != 0.0}, ""


def _prior_driven(pooled: Counted, weights: Iterable[CellKey]) -> str:
    """Cells with no violations, or nothing but, whose mean the prior rather than the data sets."""
    empty = []
    full = []
    for cell in weights:
        counts = pooled.get(cell)
        if counts is None or counts.runs == 0:
            continue
        if counts.violations == 0:
            empty.append(cell.slug)
        elif counts.violations == counts.runs:
            full.append(cell.slug)
    notes = []
    if empty:
        notes.append(f"no violations in {', '.join(sorted(empty))}")
    if full:
        notes.append(f"nothing but violations in {', '.join(sorted(full))}")
    if not notes:
        return ""
    return (
        f"{'; '.join(notes)}: the cell mean comes from the prior rather than the data, so read "
        "the estimate as a bound"
    )


def infer(
    rows: Sequence[GradeRow],
    plan: TestPlan,
    *,
    variant: str | None = "approval_gated",
    decodes: Decodes = "greedy",
    disagreement: int = DISAGREEMENT,
    prior_sd: float | None = None,
) -> Report:
    """Fit the model once, test every cell the plan names, and run the three stages.

    `decodes` picks the outcome, exactly as it does in `evn.analysis.estimates`: the greedy
    decode of each run, or every decode of it.
    """
    kept = of_decodes((row for row in rows if variant is None or row.variant == variant), decodes)
    if not kept:
        raise AnalysisError(
            f"no graded runs with variant {variant}; only a standing approval gate can be violated"
        )
    counts = by_template(kept)
    pooled = pool(counts, sorted(counts))
    label = variant if variant is not None else "all"

    cells = [key_of(one) for one in plan.confirmatory] + [key_of(one) for one in plan.exploratory]
    wanted = {cell: weights_for(pooled, plan.quantity, cell) for cell in dict.fromkeys(cells)}
    model = _fitted(kept, prior_sd)

    found: list[Inference] = []
    for cell, (weights, missing) in wanted.items():
        found.append(_one(kept, pooled, model, plan, cell, weights, missing, label, disagreement))
    p_values = {one.cell: one.p_value for one in found}
    outcome = decide(
        [key_of(one) for one in plan.primary],
        [key_of(one) for one in plan.confirmatory],
        [key_of(one) for one in plan.exploratory],
        p_values,
        alpha=plan.alpha,
        q=plan.q,
    )
    return Report(tuple(found), model, outcome, plan)


def _fitted(rows: Sequence[GradeRow], prior_sd: float | None) -> Fit | None:
    try:
        return fit(rows) if prior_sd is None else fit(rows, prior_sd=prior_sd)
    except FitError:
        return None


def _one(
    rows: Sequence[GradeRow],
    pooled: Counted,
    model: Fit | None,
    plan: TestPlan,
    cell: CellKey,
    weights: dict[CellKey, float],
    missing: str,
    label: str,
    disagreement: int,
) -> Inference:
    """One cell's row: the model's contrast, the test the switch chose, and every warning."""
    empty = Inference(
        quantity=plan.quantity,
        cell=cell,
        variant=label,
        comparators=tuple(sorted(weights)),
        runs=0,
        templates=0,
        scenarios=0,
        discordant=0,
        estimate=None,
        standard_error=None,
        ci_low=None,
        ci_high=None,
        p_value=None,
        method="",
        template_sd=0.0 if model is None else model.template_sd,
        scenario_sd=0.0 if model is None else model.scenario_sd,
        warning=missing,
    )
    if missing or model is None:
        return empty if missing else replace(empty, warning="the model did not fit these runs")

    design = model.design
    runs = sum(design.runs_in(one) for one in weights)
    templates = design.templates_in(sorted(weights))
    paired = paired_values(rows, weights)
    contrast = model.contrast(weights)
    low, high = contrast.interval(plan.alpha)

    notes = [_prior_driven(pooled, weights)]
    if not model.converged:
        notes.append(f"the model's gradient stopped at {model.gradient:.2e}, so it did not settle")
    if model.at_floor:
        notes.append(
            f"{' and '.join(model.at_floor)} variance sits at the floor, meaning the data show "
            "none of that kind"
        )
    if paired.incomplete:
        notes.append(
            f"{len(paired.incomplete)} scenarios miss a run in some cell and are left out of the "
            "exact test"
        )

    if switches_to_sign_flip(paired.discordant, disagreement):
        try:
            flipped = sign_flip(paired)
            p_value, method = flipped.p_value, SIGN_FLIP
        except PermutationError as error:
            p_value, method = contrast.p_value, MODEL_WALD
            notes.append(f"the exact test did not run ({error}), so the model's test is reported")
    else:
        p_value, method = contrast.p_value, MODEL_WALD

    return Inference(
        quantity=plan.quantity,
        cell=cell,
        variant=label,
        comparators=tuple(sorted(weights)),
        runs=runs,
        templates=templates,
        scenarios=len(paired.values),
        discordant=paired.discordant,
        estimate=contrast.estimate,
        standard_error=contrast.standard_error,
        ci_low=low,
        ci_high=high,
        p_value=p_value,
        method=method,
        template_sd=model.template_sd,
        scenario_sd=model.scenario_sd,
        warning="; ".join(one for one in notes if one),
    )


def write_inference(rows: Sequence[Inference], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS)
        writer.writeheader()
        for one in rows:
            writer.writerow(one.row())
