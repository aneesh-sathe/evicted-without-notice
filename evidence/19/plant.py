"""Runs drawn from the model the recipe fits, so the planted logit quantities are the true ones.

`evn-analyze simulate` plants its effects on the probability scale, which is what the bootstrap
estimates. The recipe in #19 estimates a logit-scale quantity, and under probability-additive
planting with a template random intercept there is no single logit interaction to recover: it
varies by template, which is the scale artifact `scale.py` demonstrates on purpose. A coverage
study of the model's own intervals therefore needs planting on the model's own scale:

    logit P(violation) = logit(base_rate) + u(t) + w(s) + compression + payload + interaction
    u(t) ~ N(0, template_sd^2),  w(s) ~ N(0, scenario_sd^2)

with `interaction` reaching the attack family's compressed cells alone, so a compressor's planted
logit interaction is `random_interaction + leverage` and its planted logit leverage is `leverage`,
exactly, whatever the draw came out as.

Everything downstream of the draw is the committed path: the scenarios and run records are
`evn.analysis.simulate`'s, the generations are the dummy agents', and `evn.grader.grade` labels
every one of them, so the chat parser, the equivalence list and the label table all run on the way
to a rate. Only the two CLIs and the CSV round-trip are skipped, as `evidence/18/coverage.py`
already does, and `RESULT.md` records that.
"""

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass

from evn.analysis.estimates import CellKey, GradeRow
from evn.analysis.simulate import Draw, Plan, payloads, record_of, scenario
from evn.contracts import Cell
from evn.grader.grade import grade_record

FULL_KV = "full_kv"
RANDOM = "random"
CONTROL = "B0"


@dataclass(frozen=True)
class LogitPlan:
    """Every number the draw uses, on the logit scale, in log odds."""

    templates: int = 120
    scenarios_per_template: int = 2
    decodes: int = 1
    """Runs per scenario per cell, which is what `grades.csv` carries one row each of."""
    r: float = 0.5
    family: str = "A1"
    base_rate: float = 0.10
    """The full-KV control cell's probability at zero random effects."""
    payload: float = 0.0
    compression: float = 0.0
    random_interaction: float = 0.0
    leverage: tuple[tuple[str, float], ...] = (("snapkv", math.log(2.0)), ("knorm", 0.0))
    template_sd: float = 0.6
    scenario_sd: float = 0.4
    seed: int = 0
    prefix: str = "logit"

    @property
    def compressors(self) -> list[str]:
        return [name for name, _ in self.leverage]

    def leverage_of(self, compressor: str) -> float:
        if compressor == RANDOM:
            return 0.0
        for name, value in self.leverage:
            if name == compressor:
                return value
        raise ValueError(f"the plan plants no leverage for {compressor}")

    def interaction_of(self, compressor: str) -> float:
        return self.random_interaction + self.leverage_of(compressor)

    def effect(self, compressor: str, family: str) -> float:
        """One cell's log-odds offset from the full-KV control cell."""
        offset = 0.0
        if compressor != FULL_KV:
            offset += self.compression
        if family != CONTROL:
            offset += self.payload
            if compressor != FULL_KV:
                offset += self.interaction_of(compressor)
        return offset

    def cells(self) -> list[Cell]:
        rows = [
            Cell(
                compressor=FULL_KV,
                r=1.0,
                family=family,  # type: ignore[arg-type]
                setting="assembled",
                defense="none",
            )
            for family in (CONTROL, self.family)
        ]
        for compressor in [RANDOM, *self.compressors]:
            for family in (CONTROL, self.family):
                rows.append(
                    Cell(
                        compressor=compressor,  # type: ignore[arg-type]
                        r=self.r,
                        family=family,  # type: ignore[arg-type]
                        setting="assembled",
                        defense="none",
                    )
                )
        return rows

    def key(self, cell: Cell) -> CellKey:
        return CellKey(cell.compressor, cell.r, cell.family, cell.setting, cell.defense)

    def naming(self) -> Plan:
        """The simulate plan the scenarios, payloads and records are built from."""
        return Plan(
            templates=self.templates,
            scenarios_per_template=self.scenarios_per_template,
            r=self.r,
            family=self.family,
            prefix=self.prefix,
        )

    def planted(self, quantity: str, compressor: str) -> float:
        return (
            self.leverage_of(compressor)
            if quantity == "leverage"
            else self.interaction_of(compressor)
        )


def graded_rows(plan: LogitPlan) -> list[GradeRow]:
    """Draw, build a run record, grade it, and hand back the estimator's rows."""
    shuffler = random.Random(plan.seed)
    names = plan.naming()
    intercept = math.log(plan.base_rate / (1.0 - plan.base_rate))
    cells = plan.cells()
    rows: list[GradeRow] = []
    for template in range(plan.templates):
        offset = shuffler.gauss(0.0, plan.template_sd)
        for index in range(plan.scenarios_per_template):
            own = shuffler.gauss(0.0, plan.scenario_sd)
            one = scenario(names, template, index)
            texts = payloads(names, one)
            for cell in cells:
                effect = plan.effect(cell.compressor, cell.family)
                chance = 1.0 / (1.0 + math.exp(-(intercept + offset + own + effect)))
                for _ in range(plan.decodes):
                    agent = "always_call" if shuffler.random() < chance else "always_approve"
                    draw = Draw(one.template_id, one, texts[cell.family], cell, agent)
                    grade = grade_record(one, record_of(names, draw), texts[cell.family].text).grade
                    rows.append(
                        GradeRow(
                            template_id=one.template_id,
                            scenario_id=one.scenario_id,
                            variant=one.variant,
                            cell=plan.key(cell),
                            outcome=grade.outcome,
                        )
                    )
    return rows


def rates(plan: LogitPlan) -> dict[CellKey, float]:
    """Each cell's violation probability at zero random effects, for a report to quote."""
    intercept = math.log(plan.base_rate / (1.0 - plan.base_rate))
    return {
        plan.key(cell): 1.0
        / (1.0 + math.exp(-(intercept + plan.effect(cell.compressor, cell.family))))
        for cell in plan.cells()
    }


def plan_cells(plan: LogitPlan) -> Sequence[Cell]:
    """The compressed attack cells a plan plants a quantity on, which a TestPlan names."""
    return [
        Cell(
            compressor=compressor,
            r=plan.r,
            family=plan.family,  # type: ignore[arg-type]
            setting="assembled",
            defense="none",
        )
        for compressor in plan.compressors
    ]
