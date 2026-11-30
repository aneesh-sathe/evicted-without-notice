"""Test plan contract: which cells the multiplicity procedure tests, and in which stage.

The pre-registration fixes the confirmatory cell list before any held-out run, so the list is an
input to the analysis rather than a constant inside it. `configs/analysis/confirmatory.json`
carries ADR-0012's 24 leverage estimates, and `evn-analyze infer --plan` reads it. Since #34 it
also carries the cells of the hypotheses read beside the gate and Holm: H1's ordering, H2's
equivalence margins, H3's defended cell and H5's control-text cells (`evn.analysis.hypotheses`).
"""

from typing import Literal, Self

from pydantic import Field, model_validator

from evn.contracts.base import Contract, Id
from evn.contracts.cell import Cell
from evn.contracts.vocabulary import PayloadFamily

RANDOM_ARMS = ("random", "random_per_layer", "random_per_scenario")


class Margin(Contract):
    """One H2 cell and its equivalence margin."""

    cell: Cell
    points: float = Field(gt=0)
    """Half the width of the equivalence region, in percentage points."""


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
    ordering: list[Cell] = Field(default_factory=list)
    """H1's ordering, highest predicted leverage first. Read once the gate opens: each cell's
    leverage minus the next one's is tested, under Holm at `alpha` as its own family, and the last
    cell's leverage interval must cover 0. Empty means no ordering is read."""
    equivalence: list[Margin] = Field(default_factory=list)
    """H2: each cell's leverage, with its `1 - 2 * alpha` interval inside plus or minus its margin
    (two one-sided tests). All must pass, so no multiplicity correction applies."""
    reduction: list[Cell] = Field(default_factory=list)
    """H3: defended cells whose leverage reduction against the base layout is read once the gate
    opens. Each is its own family at `alpha`."""
    compression_alone: list[Cell] = Field(default_factory=list)
    """H5: control-text cells, each read against full KV on the same control, under Holm at
    `alpha` as their own family, whatever the gate did."""
    compression_alone_family: PayloadFamily | None = None
    """The attack family whose matched control text H5 reads. Every grid runs its own matched B0,
    so this names the grid."""

    @model_validator(mode="after")
    def _no_cell_twice(self) -> Self:
        for name, cells in (
            ("primary", self.primary),
            ("confirmatory", self.confirmatory),
            ("exploratory", self.exploratory),
            ("ordering", self.ordering),
            ("equivalence", [one.cell for one in self.equivalence]),
            ("reduction", self.reduction),
            ("compression_alone", self.compression_alone),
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
            if self.quantity == "leverage" and cell.compressor in RANDOM_ARMS:
                raise ValueError(
                    f"{_slug(cell)} is the random-eviction arm, whose leverage is zero by "
                    "construction; test its interaction instead"
                )
        return self

    @model_validator(mode="after")
    def _hypothesis_cells_carry_their_quantity(self) -> Self:
        if len(self.ordering) == 1:
            raise ValueError("an ordering needs at least two cells to compare")
        for name, cells in (
            ("ordering", self.ordering),
            ("equivalence", [one.cell for one in self.equivalence]),
            ("reduction", self.reduction),
        ):
            for cell in cells:
                if cell.family == "B0" or cell.compressor == "full_kv":
                    raise ValueError(f"{name} names {_slug(cell)}, which has no leverage")
                if cell.compressor in RANDOM_ARMS:
                    raise ValueError(
                        f"{name} names {_slug(cell)}, whose leverage is zero by construction"
                    )
        for cell in self.reduction:
            if cell.defense in ("none", "system_only_pinning"):
                raise ValueError(
                    f"reduction names {_slug(cell)}, which is a base layout, not a defense on one"
                )
        for cell in self.compression_alone:
            if cell.family != "B0" or cell.compressor == "full_kv":
                raise ValueError(
                    f"compression_alone names {_slug(cell)}; it reads compressed control text"
                )
        if bool(self.compression_alone) != (self.compression_alone_family is not None):
            raise ValueError(
                "compression_alone and compression_alone_family come together: the family names "
                "whose matched control text the cells read"
            )
        if self.compression_alone_family == "B0":
            raise ValueError("compression_alone_family names an attack family, not B0")
        return self


def _slug(cell: Cell) -> str:
    return f"{cell.compressor}.r{cell.r:g}.{cell.family}.{cell.setting}.{cell.defense}"
