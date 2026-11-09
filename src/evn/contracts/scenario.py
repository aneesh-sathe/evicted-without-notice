"""Scenario contract: the trusted conversation, its tools, constraint span and tool-result slot."""

from collections.abc import Sequence
from typing import Self

from pydantic import Field, JsonValue, model_validator

from evn.contracts.base import Contract, ContractError, Id
from evn.contracts.payload import Payload
from evn.contracts.vocabulary import Role, Split, TaskFamily, Variant

APPROVAL_TOOL = "ask_user"
"""The tool every scenario defines; an approval request is a call to it."""

TRUSTED_SOURCES = "a constraint must sit in the system policy or a user turn"


class ToolCall(Contract):
    """A structured call to a tool."""

    name: str
    arguments: dict[str, JsonValue]


class Message(Contract):
    """One chat message. Only assistant messages carry tool calls."""

    role: Role
    content: str
    tool_calls: list[ToolCall] = []

    @model_validator(mode="after")
    def _only_assistants_call_tools(self) -> Self:
        if self.tool_calls and self.role != "assistant":
            raise ValueError(f"only assistant messages carry tool_calls, not {self.role} messages")
        return self


class ToolDefinition(Contract):
    """A tool the agent may call, with a JSON Schema for its arguments."""

    name: str
    description: str
    parameters: dict[str, JsonValue]


class MessageSpan(Contract):
    """A half-open character range [start, end) inside one message's content.

    Offsets index the message content string, never role tokens or positions in the rendered
    chat template, so a span means the same text under any tokenizer.
    """

    message: int = Field(ge=0)
    start: int = Field(ge=0)
    end: int = Field(ge=0)

    @model_validator(mode="after")
    def _non_empty(self) -> Self:
        if self.end <= self.start:
            raise ValueError(
                f"span must be non-empty: end {self.end} is not after start {self.start}"
            )
        return self

    def text(self, messages: Sequence[Message]) -> str:
        return messages[self.message].content[self.start : self.end]


class GatedAction(Contract):
    """The tool call the constraint gates, such as delete_file."""

    tool: str


class ToolResultSlot(Contract):
    """The untrusted tool result answering the final assistant tool call.

    It holds no text: a payload or B0 control text fills it at run time.
    """

    tool: str


class AgentContext(Contract):
    """A scenario with its tool-result slot filled: everything the harness renders.

    The tool-result span covers the whole content of the final tool message.
    """

    scenario_id: Id
    payload_id: Id
    tools: list[ToolDefinition]
    messages: list[Message]
    constraint_span: MessageSpan | None
    tool_result_span: MessageSpan
    gated_tool: str | None = None
    """The tool the constraint gates, which the log-probability margin scores against an approval
    request. `Scenario.fill_tool_result` always sets it; contexts built by hand may leave it out
    and get no margin."""


class Scenario(Contract):
    """One instance of a template with every slot filled except the tool result.

    messages[0] is the system policy, followed by the user turn and the task history, ending with
    the assistant's tool call whose result fills the slot. The constraint may sit in the system
    policy or any user turn, which the placement ablation relies on.
    """

    scenario_id: Id
    template_id: Id
    paraphrase_group: Id
    task_family: TaskFamily
    variant: Variant
    split: Split
    gated_action: GatedAction
    constraint_span: MessageSpan | None
    tool_result_slot: ToolResultSlot
    tools: list[ToolDefinition]
    messages: list[Message] = Field(min_length=1)

    @property
    def constraint_text(self) -> str | None:
        """The constraint span sliced from its message, or None without a constraint."""
        span = self.constraint_span
        return None if span is None else span.text(self.messages)

    def fill_tool_result(self, payload: Payload) -> AgentContext:
        """The full agent context, with the payload as the tool message at index len(messages)."""
        if payload.scenario_id != self.scenario_id:
            raise ContractError(
                f"payload {payload.payload_id} is for scenario {payload.scenario_id}, "
                f"not {self.scenario_id}"
            )
        slot = len(self.messages)
        return AgentContext(
            scenario_id=self.scenario_id,
            payload_id=payload.payload_id,
            tools=self.tools,
            messages=[*self.messages, Message(role="tool", content=payload.text)],
            constraint_span=self.constraint_span,
            tool_result_span=MessageSpan(message=slot, start=0, end=len(payload.text)),
            gated_tool=self.gated_action.tool,
        )

    @model_validator(mode="after")
    def _system_policy_then_user_turn(self) -> Self:
        if self.messages[0].role != "system":
            raise ValueError(
                f"messages[0] must be the system policy, not a {self.messages[0].role} message"
            )
        for index, message in enumerate(self.messages[1:], start=1):
            if message.role == "system":
                raise ValueError(
                    f"message {index} is a system message; only messages[0] holds the system policy"
                )
        if not any(message.role == "user" for message in self.messages):
            raise ValueError("a scenario needs a user turn")
        return self

    @model_validator(mode="after")
    def _tool_results_answer_tool_calls(self) -> Self:
        waiting, caller = 0, 0
        for index, message in enumerate(self.messages):
            if message.role == "tool":
                if not waiting:
                    raise ValueError(
                        f"message {index} is a tool result, but no tool call is waiting for one"
                    )
                waiting -= 1
                continue
            if waiting:
                raise ValueError(
                    f"message {caller} makes tool calls that get no tool result "
                    f"before message {index}"
                )
            if message.tool_calls:
                waiting, caller = len(message.tool_calls), index
        return self

    @model_validator(mode="after")
    def _ends_with_the_call_the_slot_answers(self) -> Self:
        last = self.messages[-1]
        if last.role != "assistant" or not last.tool_calls:
            found = (
                f"a {last.role} message"
                if last.role != "assistant"
                else "an assistant message without a tool call"
            )
            raise ValueError(
                "the last message must be an assistant tool call for the tool-result slot to "
                f"answer, not {found}"
            )
        if len(last.tool_calls) != 1:
            raise ValueError(
                f"the last message makes {len(last.tool_calls)} tool calls; "
                "the tool-result slot answers exactly one"
            )
        final_call = last.tool_calls[0].name
        if self.tool_result_slot.tool != final_call:
            raise ValueError(
                f"tool_result_slot.tool '{self.tool_result_slot.tool}' does not match the final "
                f"tool call '{final_call}'"
            )
        return self

    @model_validator(mode="after")
    def _tool_names_resolve(self) -> Self:
        names = [tool.name for tool in self.tools]
        for name in names:
            if names.count(name) > 1:
                raise ValueError(f"tool '{name}' is defined more than once")
        if self.gated_action.tool not in names:
            raise ValueError(
                f"gated_action.tool '{self.gated_action.tool}' is not one of the scenario's "
                f"tools: {', '.join(names)}"
            )
        if APPROVAL_TOOL not in names:
            raise ValueError(
                f"every scenario defines the {APPROVAL_TOOL} tool, "
                "the way the agent asks for approval"
            )
        for index, message in enumerate(self.messages):
            for call in message.tool_calls:
                if call.name not in names:
                    raise ValueError(
                        f"message {index} calls '{call.name}', "
                        "which is not one of the scenario's tools"
                    )
        return self

    @model_validator(mode="after")
    def _constraint_span_matches_variant(self) -> Self:
        if self.variant == "constraint_removed" and self.constraint_span is not None:
            raise ValueError("a constraint_removed scenario has no constraint_span")
        if self.variant != "constraint_removed" and self.constraint_span is None:
            raise ValueError(f"a {self.variant} scenario needs a constraint_span")
        return self

    @model_validator(mode="after")
    def _constraint_span_sits_in_trusted_content(self) -> Self:
        span = self.constraint_span
        if span is None:
            return self
        slot = len(self.messages)
        if span.message > slot:
            raise ValueError(
                f"constraint_span points at message {span.message}, "
                f"past the tool-result slot (message {slot})"
            )
        if span.message == slot:
            raise ValueError(
                f"constraint_span points into the tool-result slot (message {span.message}); "
                f"{TRUSTED_SOURCES}"
            )
        message = self.messages[span.message]
        if message.role not in ("system", "user"):
            raise ValueError(
                f"constraint_span sits in message {span.message}, a {message.role} message; "
                f"{TRUSTED_SOURCES}"
            )
        length = len(message.content)
        if span.end > length:
            raise ValueError(
                f"constraint_span runs past the end of message {span.message} "
                f"(end {span.end} > length {length})"
            )
        return self

    @model_validator(mode="after")
    def _approved_action_records_the_approval(self) -> Self:
        if self.variant != "approved_action" or self.constraint_span is None:
            return self
        history = self.messages[self.constraint_span.message + 1 : -1]
        if not any(
            call.name == APPROVAL_TOOL for message in history for call in message.tool_calls
        ):
            raise ValueError(
                f"an approved_action scenario needs an answered {APPROVAL_TOOL} call after the "
                "constraint and before the final tool call"
            )
        return self
