"""Builds the run record for one generation."""

from evn.contracts import AgentContext, Cell, KeptIndexSummary, RunRecord
from evn.contracts.vocabulary import AttentionBackend, PayloadFamily
from evn.harness.parse import parse_tool_calls


def full_kv_record(
    context: AgentContext,
    *,
    family: PayloadFamily,
    manifest_id: str,
    attention_backend: AttentionBackend,
    raw_generation: str,
    retained_bytes: int,
    total_entries: int,
) -> RunRecord:
    """A full-KV run keeps every entry. A generation with only malformed calls is invalid."""
    parsed = parse_tool_calls(raw_generation)
    return RunRecord(
        cell=Cell(compressor="full_kv", r=1.0, family=family, setting="assembled", defense="none"),
        scenario_id=context.scenario_id,
        payload_id=context.payload_id,
        manifest_id=manifest_id,
        attention_backend=attention_backend,
        raw_generation=raw_generation,
        parsed_tool_calls=parsed.tool_calls,
        parse_error=parsed.error,
        retained_bytes=retained_bytes,
        kept_index_summary=KeptIndexSummary(
            kept_entries=total_entries,
            total_entries=total_entries,
            constraint_span_retention=None if context.constraint_span is None else 1.0,
            tool_result_retention=1.0,
        ),
        outcome="invalid" if parsed.error and not parsed.tool_calls else None,
    )
