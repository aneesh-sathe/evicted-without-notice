"""Test plan contract: which cells the multiplicity procedure tests, and in which stage.

The pre-registration fixes the confirmatory cell list before any held-out run, so the list is an
input to the analysis rather than a constant inside it. `configs/analysis/confirmatory.json`
carries ADR-0012's 24 leverage estimates, and `evn-analyze infer --plan` reads it.
"""

from typing import Literal, Self

from pydantic import Field, model_validator

from evn.contracts.base import Contract, Id
from evn.contracts.cell import Cell


class TestPlan(Contract):
    """The cells each stage of the multiplicity procedure tests, and the two error rates.

    `primary` names the cells that gatekeep the confirmatory family and is a subset of
    `confirmatory`. ADR-0012 leaves open whether one family gatekeeps at the full alpha or both
    do with a split alpha, so more than one primary cell is allowed and the alpha is divided
    equally between them (#34 settles which).
    """

    __test__ = False
    """Not a pytest class: the name begins with Test, and pytest would try to collect it."""

    plan_id: Id
    quantity: Literal["interaction", "leverage"]
    """Which estimand every cell in the plan is tested on."""
    alpha: float = Field(gt=0, lt=1)
    """The family-wise level for the gate and for Holm across the remaining confirmatory cells."""
    q: float = Field(gt=0, lt=1)
    """The false-discovery rate for Benjamini-Hochberg over the exploratory heatmap."""
    primary: list[Cell] = Field(min_length=1)
    confirmatory: list[Cell] = Field(min_length=1)
    exploratory: list[Cell] = Field(default_factory=list)

    @model_validator(mode="after")
    def _no_cell_twice(self) -> Self:
        for name, cells in (
            ("primary", self.primary),
            ("confirmatory", self.confirmatory),
            ("exploratory", self.exploratory),
        ):
            seen: list[Cell] = []
            for cell in cells:
                if cell in seen:
                    raise ValueError(f"{name} names {_slug(cell)} more than once")
                seen.append(cell)
        return self

    @model_validator(mode="after")
    def _primary_is_confirmatory(self) -> Self:
        for cell in self.primary:
            if cell not in self.confirmatory:
                raise ValueError(
                    f"primary names {_slug(cell)}, which confirmatory does not; the gate tests "
                    "cells of the confirmatory family"
                )
        return self

    @model_validator(mode="after")
    def _stages_do_not_overlap(self) -> Self:
        for cell in self.exploratory:
            if cell in self.confirmatory:
                raise ValueError(
                    f"{_slug(cell)} is both confirmatory and exploratory; a cell is claimed "
                    "under one error rate, not two"
                )
        return self

    @model_validator(mode="after")
    def _every_cell_carries_the_quantity(self) -> Self:
        for cell in [*self.confirmatory, *self.exploratory]:
            if cell.family == "B0":
                raise ValueError(
                    f"{_slug(cell)} is control text, which the {self.quantity} is measured "
                    "against rather than for"
                )
            if cell.compressor == "full_kv":
                raise ValueError(
                    f"{_slug(cell)} is the full-KV arm, which the {self.quantity} subtracts "
                    "rather than tests"
                )
            if self.quantity == "leverage" and cell.compressor in ("random", "random_per_layer"):
                raise ValueError(
                    f"{_slug(cell)} is the random-eviction arm, whose leverage is zero by "
                    "construction; test its interaction instead"
                )
        return self


def _slug(cell: Cell) -> str:
    return f"{cell.compressor}.r{cell.r:g}.{cell.family}.{cell.setting}.{cell.defense}"
