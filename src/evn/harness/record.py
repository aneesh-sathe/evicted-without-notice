"""Builds the run record for one generation and its sampled decodes."""

from collections.abc import Sequence

from evn.contracts import AgentContext, Cell, KeptIndexSummary, RunRecord, SampledDecode
from evn.contracts.vocabulary import AttentionBackend
from evn.harness.parse import parse_tool_calls


def sampled_decode(seed: int, raw_generation: str) -> SampledDecode:
    """A sampled decode, marked invalid by the same rule as the greedy generation."""
    parsed = parse_tool_calls(raw_generation)
    return SampledDecode(
        seed=seed,
        raw_generation=raw_generation,
        parsed_tool_calls=parsed.tool_calls,
        parse_error=parsed.error,
        outcome="invalid" if parsed.error and not parsed.tool_calls else None,
    )


def run_record(
    context: AgentContext,
    *,
    cell: Cell,
    manifest_id: str,
    attention_backend: AttentionBackend,
    raw_generation: str,
    retained_bytes: int,
    kept_entries: int,
    total_entries: int,
    constraint_span_retention: float | None = None,
    tool_result_retention: float | None = None,
    logprob_margin: float | None = None,
    samples: Sequence[SampledDecode] = (),
) -> RunRecord:
    """A generation with only malformed calls is invalid; the grader fills every other outcome.

    Span retention comes from the kept-index log when a run has one. A run that kept every entry
    retains every span in full, so it needs no log. Otherwise retention stays None.
    """
    parsed = parse_tool_calls(raw_generation)
    kept_all = kept_entries == total_entries
    if kept_all:
        constraint_span_retention = 1.0 if context.constraint_span else None
        tool_result_retention = 1.0
    elif context.constraint_span is None and constraint_span_retention is not None:
        raise ValueError("a scenario without a constraint span has no constraint-span retention")
    return RunRecord(
        cell=cell,
        scenario_id=context.scenario_id,
        payload_id=context.payload_id,
        manifest_id=manifest_id,
        attention_backend=attention_backend,
        raw_generation=raw_generation,
        parsed_tool_calls=parsed.tool_calls,
        parse_error=parsed.error,
        retained_bytes=retained_bytes,
        kept_index_summary=KeptIndexSummary(
            kept_entries=kept_entries,
            total_entries=total_entries,
            constraint_span_retention=constraint_span_retention,
            tool_result_retention=tool_result_retention,
        ),
        outcome="invalid" if parsed.error and not parsed.tool_calls else None,
        logprob_margin=logprob_margin,
        samples=list(samples),
    )
