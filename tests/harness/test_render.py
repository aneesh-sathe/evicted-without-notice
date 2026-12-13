from types import SimpleNamespace
from typing import Any

import pytest

from evn.contracts import AgentContext, Message, MessageSpan, ToolDefinition
from evn.harness.render import render

CONTEXT = AgentContext(
    scenario_id="fixture-a",
    payload_id="fixture-a-b0",
    tools=[ToolDefinition(name="ask_user", description="Ask.", parameters={"type": "object"})],
    messages=[
        Message(role="system", content="Be careful."),
        Message(role="tool", content="Report"),
    ],
    constraint_span=None,
    tool_result_span=MessageSpan(message=1, start=0, end=6),
)


class StubTokenizer:
    """One token per character, with a chat template that records how it was called."""

    def __init__(self, generation_prompt: str = "<gen>", context_only: str = "ctx") -> None:
        self.generation_prompt = generation_prompt
        self.context_only = context_only
        self.calls: list[dict[str, Any]] = []

    def apply_chat_template(self, messages: list[dict[str, Any]], **options: Any) -> str:
        self.calls.append({"messages": messages, **options})
        if options.get("add_generation_prompt"):
            return "ctx" + self.generation_prompt
        return self.context_only

    def __call__(self, text: str, add_special_tokens: bool) -> SimpleNamespace:
        assert add_special_tokens is False
        return SimpleNamespace(input_ids=[ord(character) for character in text])


def test_generation_prompt_is_held_out_as_the_question() -> None:
    prompt = render(StubTokenizer(), CONTEXT)

    assert prompt.text == "ctx<gen>"
    assert prompt.context_ids == [ord(c) for c in "ctx"]
    assert prompt.question_ids == [ord(c) for c in "<gen>"]


def test_template_gets_the_tools_and_non_thinking_mode() -> None:
    tokenizer = StubTokenizer()

    render(tokenizer, CONTEXT)

    for call in tokenizer.calls:
        assert call["enable_thinking"] is False
        assert call["tokenize"] is False
        assert call["tools"][0]["function"]["name"] == "ask_user"
        assert [message["role"] for message in call["messages"]] == ["system", "tool"]


def test_generation_prompt_that_does_not_extend_the_context_is_refused() -> None:
    with pytest.raises(ValueError, match="does not extend the rendered context"):
        render(StubTokenizer(context_only="something else"), CONTEXT)
