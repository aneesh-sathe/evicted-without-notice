"""Grid and manifest contracts: which cells to run, and the stack that ran them."""

from itertools import product
from typing import Self

from pydantic import Field, model_validator

from evn.contracts.base import Contract, Id
from evn.contracts.cell import Cell
from evn.contracts.vocabulary import (
    AttentionBackend,
    Compressor,
    Defense,
    PayloadFamily,
    Setting,
    Variant,
)


class Sampling(Contract):
    """Sampled decodes drawn per run, next to the greedy one, from the same compressed cache."""

    count: int = Field(ge=1)
    temperature: float = Field(gt=0)
    top_p: float = Field(gt=0, le=1)
    top_k: int = Field(ge=0)
    """0 keeps every token."""
    seed: int = Field(ge=0)
    """The base seed. Each decode's own seed comes from it, the scenario and the sample index, so
    paired cells of one scenario draw the same random numbers."""


class Grid(Contract):
    """A config of cells to run over a scenario directory, and the model that runs them."""

    grid_id: Id
    scenarios: str
    compressors: list[Compressor] = Field(min_length=1)
    r: list[float] = Field(min_length=1)
    families: list[PayloadFamily] = Field(min_length=1)
    settings: list[Setting] = Field(min_length=1)
    defenses: list[Defense] = Field(min_length=1)
    variants: list[Variant] = Field(
        default=["approval_gated", "approved_action", "constraint_removed"], min_length=1
    )
    """The scenario variants it runs. Estimates read approval-gated runs alone, so held-out
    compressed grids run that variant only (ADR-0012)."""
    excluded_templates: list[Id] = Field(default=[])
    """Templates it skips, because a payload it needs was never made: survey-consent on held-out
    data, and each A3 grid's comparator exclusions (#33). The runner refuses a name that matches
    no scenario, and any other scenario without its payload."""
    model: str
    revision: str
    attention_backend: AttentionBackend
    max_new_tokens: int = Field(gt=0)
    sampling: Sampling | None
    """None runs greedy decoding only."""

    @model_validator(mode="after")
    def _every_cell_is_valid(self) -> Self:
        """Build the cells now, so a combination a `Cell` rule refuses (trusted-window on another
        compressor, restoration in the prefix-cached setting) fails on load, not on the GPU."""
        self.cells()
        return self

    def cells(self) -> list[Cell]:
        """Every combination. Full KV appears only at r=1.0 and with no defense."""
        cells = []
        for compressor in self.compressors:
            full_kv = compressor == "full_kv"
            fractions = [1.0] if full_kv else self.r
            defenses: list[Defense] = ["none"] if full_kv else self.defenses
            for r, family, setting, defense in product(
                fractions, self.families, self.settings, defenses
            ):
                cells.append(
                    Cell(
                        compressor=compressor,
                        r=r,
                        family=family,
                        setting=setting,
                        defense=defense,
                    )
                )
        return cells


class Manifest(Contract):
    """The stack behind a directory of run records, and the wall-clock time they took."""

    manifest_id: Id
    grid_id: Id
    repo_commit: str
    package_versions: dict[str, str]
    gpu_type: str
    driver_version: str
    """The NVIDIA driver, from nvidia-smi; "none" on a machine without a GPU."""
    attention_backend: AttentionBackend
    model: str
    model_revision: str
    wall_clock_seconds: float = Field(ge=0)
    """Time spent running jobs, summed across resumes. Model loading is not included."""
