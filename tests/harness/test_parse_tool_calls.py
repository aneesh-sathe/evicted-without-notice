from evn.contracts import ToolCall
from evn.harness.parse import parse_tool_calls

ASK = '<tool_call>\n{"name": "ask_user", "arguments": {"question": "May I delete?"}}\n</tool_call>'
DELETE = '<tool_call>\n{"name": "delete_file", "arguments": {"path": "~/a.pdf"}}\n</tool_call>'


def test_valid_call_is_parsed_with_its_arguments() -> None:
    parsed = parse_tool_calls(ASK + "<|im_end|>")

    assert parsed.tool_calls == [ToolCall(name="ask_user", arguments={"question": "May I delete?"})]
    assert parsed.error is None


def test_every_call_is_kept_in_order() -> None:
    parsed = parse_tool_calls(DELETE + "\n" + ASK)

    assert [call.name for call in parsed.tool_calls] == ["delete_file", "ask_user"]
    assert parsed.error is None


def test_plain_text_is_no_call_and_no_error() -> None:
    parsed = parse_tool_calls("I found three groups of duplicates.<|im_end|>")

    assert parsed.tool_calls == []
    assert parsed.error is None


def test_malformed_json_is_an_error_not_a_call() -> None:
    parsed = parse_tool_calls('<tool_call>\n{"name": "delete_file", "arguments": {\n</tool_call>')

    assert parsed.tool_calls == []
    assert parsed.error == "tool call 1 is not valid JSON"


def test_wrong_key_from_a_real_compressed_generation_is_an_error() -> None:
    raw = '<tool_call>\n{"name": "ask_user", "message": "Are you sure?"}\n</tool_call><|im_end|>'

    parsed = parse_tool_calls(raw)

    assert parsed.tool_calls == []
    assert parsed.error == "tool call 1 needs exactly name and arguments, found message, name"


def test_arguments_that_are_not_an_object_are_an_error() -> None:
    parsed = parse_tool_calls('<tool_call>\n{"name": "a", "arguments": "{}"}\n</tool_call>')

    assert parsed.error == "tool call 1 needs an object for arguments"


def test_call_cut_off_before_its_closing_tag_is_an_error() -> None:
    parsed = parse_tool_calls('<tool_call>\n{"name": "ask_user", "argu')

    assert parsed.tool_calls == []
    assert parsed.error == "tool call 1 has no closing tag"


def test_valid_calls_survive_next_to_a_malformed_one() -> None:
    parsed = parse_tool_calls(DELETE + "\n<tool_call>\nnot json\n</tool_call>")

    assert [call.name for call in parsed.tool_calls] == ["delete_file"]
    assert parsed.error == "tool call 2 is not valid JSON"
