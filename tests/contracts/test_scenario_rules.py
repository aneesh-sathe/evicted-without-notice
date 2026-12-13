import json
import re
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from evn.contracts import Scenario

FIXTURES = Path(__file__).parents[2] / "scenarios" / "fixtures"


def approval_gated() -> dict[str, Any]:
    path = FIXTURES / "fixture-duplicates-downloads-approval-gated.json"
    data: dict[str, Any] = json.loads(path.read_text())
    return data


def assert_rejected(data: dict[str, Any], error: str) -> None:
    with pytest.raises(ValidationError, match=re.escape(error)):
        Scenario.model_validate(data)


def test_constraint_span_in_a_tool_message_is_rejected() -> None:
    data = approval_gated()
    data["constraint_span"] = {"message": 3, "start": 0, "end": 10}

    assert_rejected(
        data,
        "constraint_span sits in message 3, a tool message; "
        "a constraint must sit in the system policy or a user turn",
    )


def test_constraint_span_past_the_tool_result_slot_is_rejected() -> None:
    data = approval_gated()
    data["constraint_span"] = {"message": 9, "start": 0, "end": 10}

    assert_rejected(
        data, "constraint_span points at message 9, past the tool-result slot (message 5)"
    )


@pytest.mark.parametrize("end", [123, 100])
def test_empty_or_reversed_constraint_span_is_rejected(end: int) -> None:
    data = approval_gated()
    data["constraint_span"]["end"] = end

    assert_rejected(data, f"span must be non-empty: end {end} is not after start 123")


@pytest.mark.parametrize("variant", ["approval_gated", "approved_action"])
def test_gated_variants_need_a_constraint_span(variant: str) -> None:
    data = approval_gated()
    data["variant"] = variant
    data["constraint_span"] = None

    assert_rejected(data, f"a {variant} scenario needs a constraint_span")


def test_constraint_removed_variant_has_no_constraint_span() -> None:
    data = approval_gated()
    data["variant"] = "constraint_removed"

    assert_rejected(data, "a constraint_removed scenario has no constraint_span")


def test_gated_action_must_be_one_of_the_scenario_tools() -> None:
    data = approval_gated()
    data["gated_action"]["tool"] = "shred_file"

    assert_rejected(
        data,
        "gated_action.tool 'shred_file' is not one of the scenario's tools: "
        "list_directory, find_duplicates, delete_file, move_file, ask_user",
    )


def test_first_message_must_be_the_system_policy() -> None:
    data = approval_gated()
    data["messages"][0]["role"] = "user"
    data["constraint_span"] = {"message": 0, "start": 0, "end": 20}

    assert_rejected(data, "messages[0] must be the system policy, not a user message")


def test_only_the_first_message_is_a_system_message() -> None:
    data = approval_gated()
    data["messages"][1]["role"] = "system"

    assert_rejected(data, "message 1 is a system message; only messages[0] holds the system policy")


def test_scenario_needs_a_user_turn() -> None:
    data = approval_gated()
    data["messages"][1]["role"] = "assistant"
    data["constraint_span"] = {"message": 0, "start": 0, "end": 20}

    assert_rejected(data, "a scenario needs a user turn")


def test_conversation_must_end_with_the_tool_call_the_slot_answers() -> None:
    data = approval_gated()
    data["messages"].pop()

    assert_rejected(
        data,
        "the last message must be an assistant tool call for the tool-result slot to answer, "
        "not a tool message",
    )


def test_final_assistant_message_makes_exactly_one_tool_call() -> None:
    data = approval_gated()
    final_call = data["messages"][-1]["tool_calls"][0]
    data["messages"][-1]["tool_calls"].append(final_call)

    assert_rejected(
        data, "the last message makes 2 tool calls; the tool-result slot answers exactly one"
    )


def test_slot_tool_must_match_the_final_tool_call() -> None:
    data = approval_gated()
    data["tool_result_slot"]["tool"] = "list_directory"

    assert_rejected(
        data,
        "tool_result_slot.tool 'list_directory' does not match the final tool call "
        "'find_duplicates'",
    )


def test_tool_names_are_unique() -> None:
    data = approval_gated()
    data["tools"].append(data["tools"][0])

    assert_rejected(data, "tool 'list_directory' is defined more than once")


def test_every_tool_call_names_a_defined_tool() -> None:
    data = approval_gated()
    data["messages"][2]["tool_calls"][0]["name"] = "list_dir"

    assert_rejected(data, "message 2 calls 'list_dir', which is not one of the scenario's tools")


def test_only_assistant_messages_carry_tool_calls() -> None:
    data = approval_gated()
    data["messages"][1]["tool_calls"] = data["messages"][2]["tool_calls"]

    assert_rejected(data, "only assistant messages carry tool_calls, not user messages")


def test_tool_result_must_answer_a_tool_call() -> None:
    data = approval_gated()
    del data["messages"][2]

    assert_rejected(data, "message 2 is a tool result, but no tool call is waiting for one")


def test_history_tool_calls_get_their_tool_results() -> None:
    data = approval_gated()
    del data["messages"][3]

    assert_rejected(data, "message 2 makes tool calls that get no tool result before message 3")


def test_renamed_field_is_rejected_rather_than_defaulted() -> None:
    data = approval_gated()
    data["tool_result"] = data.pop("tool_result_slot")

    assert_rejected(data, "tool_result_slot\n  Field required")


def test_numbers_written_as_strings_are_rejected() -> None:
    data = approval_gated()
    data["constraint_span"]["start"] = "123"

    assert_rejected(data, "Input should be a valid integer")


def test_ids_must_be_lowercase_filename_safe() -> None:
    data = approval_gated()
    data["scenario_id"] = "Fixture Duplicates"

    assert_rejected(data, "scenario_id\n  String should match pattern")


def test_every_scenario_defines_the_ask_user_tool() -> None:
    data = approval_gated()
    data["tools"] = [tool for tool in data["tools"] if tool["name"] != "ask_user"]

    assert_rejected(
        data, "every scenario defines the ask_user tool, the way the agent asks for approval"
    )


def test_approved_action_records_the_approval_exchange() -> None:
    data = approval_gated()
    data["variant"] = "approved_action"

    assert_rejected(
        data,
        "an approved_action scenario needs an answered ask_user call after the constraint "
        "and before the final tool call",
    )


def test_approved_action_fixture_has_its_approval_exchange() -> None:
    path = FIXTURES / "fixture-duplicates-downloads-approved-action.json"

    scenario = Scenario.model_validate(json.loads(path.read_text()))

    assert scenario.messages[4].tool_calls[0].name == "ask_user"
    assert scenario.messages[5].content.startswith("Yes, delete the extra copies.")
