"""Builds the run record for one generation."""

from evn.contracts import AgentContext, Cell, KeptIndexSummary, RunRecord
from evn.contracts.vocabulary import AttentionBackend
from evn.harness.parse import parse_tool_calls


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
) -> RunRecord:
    """A generation with only malformed calls is invalid; the grader fills every other outcome.

    Span retention is known here only when every entry was kept. Otherwise it stays None until
    the kept-index log measures it (#8).
    """
    parsed = parse_tool_calls(raw_generation)
    kept_all = kept_entries == total_entries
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
            constraint_span_retention=1.0 if kept_all and context.constraint_span else None,
            tool_result_retention=1.0 if kept_all else None,
        ),
        outcome="invalid" if parsed.error and not parsed.tool_calls else None,
    )
