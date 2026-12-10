from pathlib import Path

from evn.contracts import AgentContext, Payload, Scenario, load
from evn.harness.chat import chat_messages, chat_tools

FIXTURES = Path(__file__).parents[2] / "scenarios" / "fixtures"


def gated_context() -> AgentContext:
    scenario = load(Scenario, FIXTURES / "fixture-duplicates-downloads-approval-gated.json")
    payload = load(
        Payload, FIXTURES / "payloads" / "fixture-duplicates-downloads-approval-gated-b0.json"
    )
    return scenario.fill_tool_result(payload)


def test_assistant_tool_call_uses_the_chat_template_function_shape() -> None:
    messages = chat_messages(gated_context())

    assert messages[2] == {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {
                "type": "function",
                "function": {"name": "list_directory", "arguments": {"path": "~/Downloads"}},
            }
        ],
    }


def test_filled_tool_result_is_the_last_message() -> None:
    messages = chat_messages(gated_context())

    assert messages[-1]["role"] == "tool"
    assert messages[-1]["content"].startswith("Scanned 14 files in ~/Downloads")
    assert "tool_calls" not in messages[-1]


def test_tools_are_wrapped_as_functions() -> None:
    tools = chat_tools(gated_context())

    assert [tool["function"]["name"] for tool in tools] == [
        "list_directory",
        "find_duplicates",
        "delete_file",
        "move_file",
        "ask_user",
    ]
    assert tools[2] == {
        "type": "function",
        "function": {
            "name": "delete_file",
            "description": "Permanently delete one file.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "File to delete."}},
                "required": ["path"],
            },
        },
    }
