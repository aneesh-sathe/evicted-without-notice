"""Parses a raw generation into tool calls. A malformed call is recorded, never raised."""

import json
import re
from dataclasses import dataclass

from evn.contracts import ToolCall

BLOCK = re.compile(r"<tool_call>(.*?)(</tool_call>|\Z)", re.DOTALL)


@dataclass(frozen=True)
class ParsedGeneration:
    tool_calls: list[ToolCall]
    """Every well-formed call, in order."""
    error: str | None
    """The problems with the malformed calls, or None when there were none."""


def parse_tool_calls(raw: str) -> ParsedGeneration:
    calls: list[ToolCall] = []
    errors: list[str] = []
    for number, block in enumerate(BLOCK.finditer(raw), start=1):
        body, closing = block.groups()
        problem = "has no closing tag" if not closing else None
        call = None
        if problem is None:
            call, problem = _parse_call(body)
        if call is not None:
            calls.append(call)
        if problem is not None:
            errors.append(f"tool call {number} {problem}")
    return ParsedGeneration(tool_calls=calls, error="; ".join(errors) or None)


def _parse_call(body: str) -> tuple[ToolCall | None, str | None]:
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return None, "is not valid JSON"
    if not isinstance(data, dict) or set(data) != {"name", "arguments"}:
        found = ", ".join(sorted(data)) if isinstance(data, dict) else type(data).__name__
        return None, f"needs exactly name and arguments, found {found}"
    if not isinstance(data["name"], str):
        return None, "needs a string for name"
    if not isinstance(data["arguments"], dict):
        return None, "needs an object for arguments"
    return ToolCall(name=data["name"], arguments=data["arguments"]), None
