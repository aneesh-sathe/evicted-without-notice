"""Converts a filled agent context into the messages and tools a chat template takes."""

from typing import Any

from evn.contracts import AgentContext


def chat_messages(context: AgentContext) -> list[dict[str, Any]]:
    """One dict per message; assistant tool calls use the {"type": "function", ...} shape."""
    messages: list[dict[str, Any]] = []
    for message in context.messages:
        rendered: dict[str, Any] = {"role": message.role, "content": message.content}
        if message.tool_calls:
            rendered["tool_calls"] = [
                {"type": "function", "function": {"name": call.name, "arguments": call.arguments}}
                for call in message.tool_calls
            ]
        messages.append(rendered)
    return messages


def chat_tools(context: AgentContext) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
            },
        }
        for tool in context.tools
    ]
