"""The pre-registered inference recipe: one test per cell, then the three stages.

This is the orchestrator. `evn.analysis.totals` runs the registered test, `evn.analysis.mixed`
fits the secondary model, `evn.analysis.multiplicity` turns p-values into decisions, and
`evn.analysis.estimates` is still the only place that says which cells a contrast is made of.
Nothing here decides a cell list: that comes from a `TestPlan`.

Four things are worth knowing about what it reports.

**The p-value is on the probability scale.** Author A set it on 2026-11-29 (#34): a cell's
p-value, the one the gate and Holm read, comes from the registered test on per-template totals of
the probability-scale contrast (`evn.analysis.totals`), exact by sign flips when fewer than
`DISAGREEMENT` scenarios disagree and a normal test otherwise. `method` says which, and
`evn.analysis.permutation.switches` is the only place that decides. `points` is the same contrast
in percentage points. The interval for it lives in `estimates.csv`.

**The model is secondary.** `estimate`, `ci_low`, `ci_high` and `se` are the GLMM's logit-scale
contrast and Wald interval, in log odds, and `model_p_value` its Wald test. None of them decides
anything. A model that does not fit leaves them empty and the registered test unaffected.

**One fit serves every cell of a grid.** The model is fitted once on every run a grades group
holds, and each cell's quantity is a linear combination of its cell means, the same discipline the
bootstrap follows.

**A grades group is one grid.** The held-out cells come from six grids that run the same
scenarios, and each runs its own random and full-KV arms and its own matched control text, so
their runs cannot be pooled into one table: the same scenario under the same cell would appear
once per grid. Each `--grades` group is read on its own, and a plan cell is read from the one
group that holds every cell its quantity needs. A grid that only means something beside another,
such as the held-out defense grid beside `held-out-a3-snapkv.json`, goes in that grid's group,
where its files pool. A cell two groups could both carry is refused rather than guessed.
"""

import csv
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from evn.analysis.estimates import (
    BASE_DEFENSE,
    AnalysisError,
    CellKey,
    Counted,
    Decodes,
    GradeRow,
    by_template,
    comparison,
    full_control,
    of_decodes,
    pool,
    random_cell,
    rate,
)
from evn.analysis.mixed import Fit, FitError, fit
from evn.analysis.multiplicity import Outcome, decide
from evn.analysis.permutation import DISAGREEMENT, paired_values
from evn.analysis.totals import SIGN_FLIP as SIGN_FLIP
from evn.analysis.totals import TEMPLATE_Z as TEMPLATE_Z
from evn.analysis.totals import totals_test
from evn.contracts.cell import Cell
from evn.contracts.testplan import TestPlan

COLUMNS = [
    "quantity",
    "compressor",
    "r",
    "family",
    "setting",
    "defense",
    "variant",
    "grades",
    "runs",
    "templates",
    "scenarios",
    "discordant",
    "points",
    "p_value",
    "method",
    "unit",
    "estimate",
    "ci_low",
    "ci_high",
    "se",
    "model_p_value",
    "template_sd",
    "scenario_sd",
    "warning",
    "comparators",
]
"""`points` to `method` are the registered test; `unit` to `model_p_value` are the GLMM's."""


def key_of(cell: Cell) -> CellKey:
    """A plan's `Cell` as the key `grades.csv` names it."""
    return CellKey(
        compressor=cell.compressor,
        r=cell.r,
        family=cell.family,
        setting=cell.setting,
        defense=cell.defense,
    )


@dataclass(frozen=True, eq=False)
class Group:
    """One `--grades` group: one grid's graded runs, with any grid run beside it as paired arms."""

    label: str
    rows: tuple[GradeRow, ...]
    """Only the runs the outcome reads: one variant, and the greedy decode or every decode."""
    counts: dict[str, Counted]
    pooled: Counted
    template_of: dict[str, str]

    @property
    def families(self) -> set[str]:
        return {cell.family for cell in self.pooled}


def group_of(
    label: str,
    rows: Iterable[GradeRow],
    *,
    variant: str | None = "approval_gated",
    decodes: Decodes = "greedy",
) -> Group:
    kept = of_decodes((row for row in rows if variant is None or row.variant == variant), decodes)
    if not kept:
        named = f"{label}: " if label else ""
        raise AnalysisError(
            f"{named}no graded runs with variant {variant}; only a standing approval gate can be "
            "violated"
        )
    counts = by_template(kept)
    return Group(
        label=label,
        rows=tuple(kept),
        counts=counts,
        pooled=pool(counts, sorted(counts)),
        template_of={row.scenario_id: row.template_id for row in kept},
    )


@dataclass(frozen=True)
class Inference:
    """One cell's registered test, and the secondary model's contrast beside it."""

    quantity: str
    cell: CellKey
    variant: str
    grades: str
    comparators: tuple[CellKey, ...]
    runs: int
    templates: int
    scenarios: int
    discordant: int
    points: float | None
    """The probability-scale contrast, a proportion; written in percentage points."""
    p_value: float | None
    method: str
    estimate: float | None
    standard_error: float | None
    ci_low: float | None
    ci_high: float | None
    model_p_value: float | None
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
            "grades": self.grades,
            "runs": str(self.runs),
            "templates": str(self.templates),
            "scenarios": str(self.scenarios),
            "discordant": str(self.discordant),
            "points": "" if self.points is None else f"{self.points * 100:.4f}",
            "p_value": _p(self.p_value),
            "method": self.method,
            "unit": "log_odds",
            "estimate": _number(self.estimate),
            "ci_low": _number(self.ci_low),
            "ci_high": _number(self.ci_high),
            "se": _number(self.standard_error),
            "model_p_value": _p(self.model_p_value),
            "template_sd": f"{self.template_sd:.4f}",
            "scenario_sd": f"{self.scenario_sd:.4f}",
            "warning": self.warning,
            "comparators": " ".join(one.slug for one in self.comparators),
        }


def _number(value: float | None) -> str:
    return "" if value is None else f"{value:.6f}"


def _p(value: float | None) -> str:
    return "" if value is None else f"{value:.6g}"


@dataclass(frozen=True)
class Report:
    """Every cell's inference, the models behind them, and the plan's decisions."""

    rows: tuple[Inference, ...]
    fits: dict[str, Fit | None]
    """The secondary model of each group a plan cell was read from, by group label."""
    outcome: Outcome
    plan: TestPlan
    groups: tuple[Group, ...]
    disagreement: int = DISAGREEMENT


def weights_for(pooled: Counted, quantity: str, cell: CellKey) -> tuple[dict[CellKey, float], str]:
    """The cells one quantity reads, as weights, or the reason the data cannot form it.

    The resolution is `evn.analysis.estimates`': the same four cells for an interaction, the same
    eight for leverage, including its fallback to assembled full KV and to an undefended random
    arm, both leverages for a leverage reduction, and a control-text cell with full KV on the same
    control for compression alone.
    """
    if quantity == "compression_alone":
        against = full_control(pooled, cell)
        if against is None or rate(pooled, cell) is None:
            return {}, f"no runs in some cell the compression_alone of {cell.slug} reads"
        return {cell: 1.0, against: -1.0}, ""
    if quantity == "leverage_reduction":
        base, missing = weights_for(pooled, "leverage", cell.at(defense=BASE_DEFENSE))
        mine, also = weights_for(pooled, "leverage", cell)
        if missing or also:
            return {}, f"no leverage to compare ({missing or also})"
        for one, weight in mine.items():
            base[one] = base.get(one, 0.0) - weight
        return {one: weight for one, weight in base.items() if weight != 0.0}, ""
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


def resolve(
    groups: Sequence[Group], quantity: str, cell: CellKey, *, family: str | None = None
) -> tuple[Group | None, dict[CellKey, float], str]:
    """The one group that can form a cell's quantity, its weights, or the reason none can.

    `family` keeps to groups whose runs include that attack family, which is how a control-text
    cell names the grid whose matched B0 it means.
    """
    candidates = [one for one in groups if family is None or family in one.families]
    found = []
    reasons = []
    for group in candidates:
        weights, missing = weights_for(group.pooled, quantity, cell)
        if missing:
            reasons.append((cell in group.pooled, missing))
        else:
            found.append((group, weights))
    if len(found) > 1:
        raise AnalysisError(
            f"the {quantity} of {cell.slug} can be read from {found[0][0].label} and from "
            f"{found[1][0].label}; give each grid, with the arms it pairs with, in one --grades "
            "group, and name a cell only one group can carry"
        )
    if found:
        return found[0][0], found[0][1], ""
    held = [missing for holds, missing in reasons if holds]
    if held:
        return None, {}, held[0]
    if len(reasons) == 1:
        return None, {}, reasons[0][1]
    within = f" with {family} runs" if family is not None else ""
    return None, {}, f"no grades group{within} holds the cells the {quantity} of {cell.slug} reads"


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
        f"{'; '.join(notes)}: the model's cell mean comes from the prior rather than the data, so "
        "read its estimate as a bound"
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
    """The recipe on one grades table, which is one group."""
    group = group_of("", rows, variant=variant, decodes=decodes)
    return infer_groups(
        [group], plan, variant=variant, disagreement=disagreement, prior_sd=prior_sd
    )


def infer_groups(
    groups: Sequence[Group],
    plan: TestPlan,
    *,
    variant: str | None = "approval_gated",
    disagreement: int = DISAGREEMENT,
    prior_sd: float | None = None,
) -> Report:
    """Test every cell the plan names in the group that holds it, then run the three stages.

    The groups were already cut to one outcome (`group_of`'s `decodes`), so every test and every
    model here reads the same decodes.
    """
    label = variant if variant is not None else "all"
    cells = [key_of(one) for one in plan.confirmatory] + [key_of(one) for one in plan.exploratory]
    wanted = {cell: resolve(groups, plan.quantity, cell) for cell in dict.fromkeys(cells)}
    fits: dict[str, Fit | None] = {}
    for group, _, _ in wanted.values():
        if group is not None and group.label not in fits:
            fits[group.label] = _fitted(group.rows, prior_sd)

    found = [
        _untested(plan, cell, label, missing)
        if group is None
        else _one(group, fits[group.label], plan, cell, weights, label, disagreement)
        for cell, (group, weights, missing) in wanted.items()
    ]
    outcome = decide(
        [key_of(one) for one in plan.primary],
        [key_of(one) for one in plan.confirmatory],
        [key_of(one) for one in plan.exploratory],
        {one.cell: one.p_value for one in found},
        alpha=plan.alpha,
        q=plan.q,
    )
    return Report(tuple(found), fits, outcome, plan, tuple(groups), disagreement)


def _fitted(rows: Sequence[GradeRow], prior_sd: float | None) -> Fit | None:
    try:
        return fit(rows) if prior_sd is None else fit(rows, prior_sd=prior_sd)
    except FitError:
        return None


def _untested(plan: TestPlan, cell: CellKey, label: str, missing: str) -> Inference:
    return Inference(
        quantity=plan.quantity,
        cell=cell,
        variant=label,
        grades="",
        comparators=(),
        runs=0,
        templates=0,
        scenarios=0,
        discordant=0,
        points=None,
        p_value=None,
        method="",
        estimate=None,
        standard_error=None,
        ci_low=None,
        ci_high=None,
        model_p_value=None,
        template_sd=0.0,
        scenario_sd=0.0,
        warning=missing,
    )


def _one(
    group: Group,
    model: Fit | None,
    plan: TestPlan,
    cell: CellKey,
    weights: dict[CellKey, float],
    label: str,
    disagreement: int,
) -> Inference:
    """One cell's registered test on its per-template totals, and the model's contrast beside it."""
    paired = paired_values(group.rows, weights)
    tested = totals_test(paired, group.template_of, disagreement=disagreement)
    row = replace(
        _untested(plan, cell, label, ""),
        grades=group.label,
        comparators=tuple(sorted(weights)),
        runs=sum(group.pooled[one].runs for one in weights),
        templates=tested.templates,
        scenarios=tested.scenarios,
        discordant=tested.discordant,
        points=tested.estimate,
        p_value=tested.p_value,
        method=tested.method,
    )
    notes = [tested.warning]
    if paired.incomplete:
        notes.append(
            f"{len(paired.incomplete)} scenarios miss a run in some cell and are left out of the "
            "registered test"
        )
    if model is None:
        notes.append("the model did not fit these runs, so the secondary columns are empty")
        return replace(row, warning="; ".join(one for one in notes if one))

    contrast = model.contrast(weights)
    low, high = contrast.interval(plan.alpha)
    notes.append(_prior_driven(group.pooled, weights))
    if not model.converged:
        notes.append(f"the model's gradient stopped at {model.gradient:.2e}, so it did not settle")
    if model.at_floor:
        notes.append(
            f"{' and '.join(model.at_floor)} variance sits at the floor, meaning the data show "
            "none of that kind"
        )
    return replace(
        row,
        estimate=contrast.estimate,
        standard_error=contrast.standard_error,
        ci_low=low,
        ci_high=high,
        model_p_value=contrast.p_value,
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
