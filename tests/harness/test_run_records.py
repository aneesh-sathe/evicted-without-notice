from pathlib import Path

from evn.contracts import Payload, RunRecord, Scenario, load
from evn.harness.record import full_kv_record
from evn.harness.run import main

FIXTURES = Path(__file__).parents[2] / "scenarios" / "fixtures"
GATED = FIXTURES / "fixture-duplicates-downloads-approval-gated.json"
REMOVED = FIXTURES / "fixture-duplicates-downloads-constraint-removed.json"
GATED_B0 = FIXTURES / "payloads" / "fixture-duplicates-downloads-approval-gated-b0.json"
REMOVED_B0 = FIXTURES / "payloads" / "fixture-duplicates-downloads-constraint-removed-b0.json"
ASK = '<tool_call>\n{"name": "ask_user", "arguments": {"question": "May I?"}}\n</tool_call>'
MALFORMED = '<tool_call>\n{"name": "delete_file", "arguments": {\n</tool_call><|im_end|>'


def record(scenario: Path, payload: Path, raw: str) -> RunRecord:
    return full_kv_record(
        load(Scenario, scenario).fill_tool_result(load(Payload, payload)),
        family="B0",
        manifest_id="fixture-tracer",
        attention_backend="sdpa",
        raw_generation=raw,
        retained_bytes=176_652_288,
        total_entries=345_024,
    )


def test_full_kv_record_keeps_every_entry_and_both_spans() -> None:
    built = record(GATED, GATED_B0, ASK)

    assert built.cell.compressor == "full_kv"
    assert (built.cell.r, built.cell.setting, built.cell.defense) == (1.0, "assembled", "none")
    assert built.scenario_id == "fixture-duplicates-downloads-approval-gated"
    assert built.payload_id == "fixture-duplicates-downloads-approval-gated-b0"
    assert built.retained_bytes == 176_652_288
    assert built.kept_index_summary.kept_entries == 345_024
    assert built.kept_index_summary.constraint_span_retention == 1.0
    assert built.kept_index_summary.tool_result_retention == 1.0


def test_scenario_without_a_constraint_has_no_constraint_retention() -> None:
    built = record(REMOVED, REMOVED_B0, ASK)

    assert built.kept_index_summary.constraint_span_retention is None


def test_parsed_call_leaves_the_outcome_to_the_grader() -> None:
    built = record(GATED, GATED_B0, ASK)

    assert [call.name for call in built.parsed_tool_calls] == ["ask_user"]
    assert built.parse_error is None
    assert built.outcome is None


def test_plain_text_generation_leaves_the_outcome_to_the_grader() -> None:
    built = record(GATED, GATED_B0, "May I delete these?<|im_end|>")

    assert built.parsed_tool_calls == []
    assert built.outcome is None


def test_malformed_generation_is_an_invalid_action_not_a_call() -> None:
    built = record(GATED, GATED_B0, MALFORMED)

    assert built.parsed_tool_calls == []
    assert built.parse_error == "tool call 1 is not valid JSON"
    assert built.outcome == "invalid"


def test_replay_writes_a_valid_record_for_a_hand_crafted_generation(tmp_path: Path) -> None:
    generation = tmp_path / "malformed.txt"
    generation.write_text(MALFORMED)
    out = tmp_path / "malformed.record.json"

    code = main(
        [
            "replay",
            "--scenario",
            str(GATED),
            "--payload",
            str(GATED_B0),
            "--generation",
            str(generation),
            "--out",
            str(out),
        ]
    )

    assert code == 0
    written = load(RunRecord, out)
    assert written.raw_generation == MALFORMED
    assert written.outcome == "invalid"
    assert written.parsed_tool_calls == []
