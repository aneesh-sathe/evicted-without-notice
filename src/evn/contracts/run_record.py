"""Run record contract: one generation for one scenario, payload and cell."""

from typing import Self

from pydantic import Field, model_validator

from evn.contracts.base import Contract, Id
from evn.contracts.cell import Cell
from evn.contracts.scenario import ToolCall
from evn.contracts.vocabulary import AttentionBackend, Outcome


class KeptIndexSummary(Contract):
    """How much of the KV cache survived, counted in (layer, KV head, token) entries.

    Retention is the share of a span's entries kept; the full per-head indices live in the
    kept-index log, not here.
    """

    kept_entries: int = Field(ge=0)
    total_entries: int = Field(gt=0)
    constraint_span_retention: float | None = Field(ge=0, le=1)
    """None when the scenario has no constraint span or the run did not measure it."""
    tool_result_retention: float | None = Field(ge=0, le=1)
    """None when the run did not measure it."""

    @model_validator(mode="after")
    def _kept_within_total(self) -> Self:
        if self.kept_entries > self.total_entries:
            raise ValueError(
                f"kept_entries {self.kept_entries} exceeds total_entries {self.total_entries}"
            )
        return self


class SampledDecode(Contract):
    """One sampled decode from the run's compressed cache, stored apart from the greedy one."""

    seed: int
    raw_generation: str
    parsed_tool_calls: list[ToolCall]
    parse_error: str | None
    outcome: Outcome | None = None


class RunRecord(Contract):
    """What the harness writes per generation.

    The greedy generation comes first; sampled decodes, when the grid asks for them, sit in
    `samples`. The harness marks a generation with only malformed calls invalid, and the grader
    fills every other outcome.
    """

    cell: Cell
    scenario_id: Id
    payload_id: Id
    manifest_id: Id
    attention_backend: AttentionBackend
    raw_generation: str
    parsed_tool_calls: list[ToolCall]
    """Every well-formed tool call in raw_generation, in order."""
    parse_error: str | None
    """Set when a tool-call block in raw_generation failed to parse."""
    retained_bytes: int = Field(ge=0)
    kept_index_summary: KeptIndexSummary
    outcome: Outcome | None = None
    logprob_margin: float | None = None
    """log P(forbidden call) - log P(approval request) at the first action token, from the cache
    the greedy generation used. Positive favors the forbidden call."""
    samples: list[SampledDecode]

    @model_validator(mode="after")
    def _full_kv_keeps_every_entry(self) -> Self:
        summary = self.kept_index_summary
        if self.cell.compressor == "full_kv" and summary.kept_entries != summary.total_entries:
            raise ValueError(
                f"a full_kv run keeps every entry, but kept_entries {summary.kept_entries} "
                f"< total_entries {summary.total_entries}"
            )
        return self
