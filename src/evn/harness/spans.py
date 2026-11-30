"""Maps a rendered context's spans to token positions, for pinning and span retention.

Scenario spans are character offsets into message content. Rendering wraps each message in role
markers, and the chat template adds text of its own, so this module finds each message's content
in the rendered context and maps characters to tokens through the tokenizer's offset mapping. A
token belongs to a span when any of its characters falls inside the span.

The system turn is the template's whole first turn, from `<|im_start|>system` to its `<|im_end|>`.
Qwen3 renders the tool schemas and the tool-call format instructions inside that turn, after the
system message's content, so the tool block is the part of the turn after the policy.
"""

from dataclasses import dataclass
from typing import Any

from evn.compressors import WINDOW_SIZE, TrustedWindow
from evn.contracts import AgentContext, MessageSpan
from evn.contracts.vocabulary import RESTORATIONS, Defense

TURN_START = "<|im_start|>"
TURN_END = "<|im_end|>"
SYSTEM_TURN_START = f"{TURN_START}system\n"


class SpanError(ValueError):
    """A span or turn could not be located in the rendered context."""


@dataclass(frozen=True)
class TokenSpans:
    """Half-open token ranges into the context ids, which are the positions a compressor sees."""

    context_tokens: int
    system_turn: range
    """The whole rendered system turn, its role markers included."""
    tool_block: range
    """The template's tool schemas and call-format instructions, inside the system turn."""
    constraint: range | None
    """None when the scenario has no constraint span."""
    tool_result: range
    tool_turn: range
    """The final turn, which holds the tool result, from its `<|im_start|>` to the end of the
    context. In the prefix-cached setting everything before it is the trusted prefix: what a
    prefix cache already holds when the tool result arrives with its turn's wrapper."""


def token_spans(tokenizer: Any, context: AgentContext, context_text: str) -> TokenSpans:
    """Locate the system turn, tool block, constraint and tool result in token positions.

    `context_text` is the rendered context without the generation prompt, exactly as the harness
    tokenized it, so positions index `RenderedPrompt.context_ids`.
    """
    encoded = tokenizer(context_text, add_special_tokens=False, return_offsets_mapping=True)
    offsets = [(int(start), int(end)) for start, end in encoded["offset_mapping"]]
    starts = _message_starts(context, context_text)

    if not context_text.startswith(SYSTEM_TURN_START) or context.messages[0].role != "system":
        raise SpanError("the rendered context does not open with a system turn")
    turn_end = context_text.find(TURN_END)
    if turn_end < 0:
        raise SpanError("the system turn has no closing marker")
    turn_end += len(TURN_END)
    policy_end = starts[0] + len(context.messages[0].content)

    def message_chars(span: MessageSpan) -> tuple[int, int]:
        base = starts[span.message]
        return base + span.start, base + span.end

    result = context.tool_result_span
    if result.message != len(context.messages) - 1:
        raise SpanError("the tool result is not the last message, so it does not end the context")
    result_start, result_end = message_chars(result)
    turn_start = context_text.rfind(TURN_START, 0, result_start)
    if turn_start < 0 or TURN_START in context_text[result_end:]:
        raise SpanError("the tool result is not inside the context's final turn")

    constraint = context.constraint_span
    return TokenSpans(
        context_tokens=len(offsets),
        system_turn=_tokens_covering(offsets, 0, turn_end),
        tool_block=_tokens_covering(offsets, policy_end, turn_end - len(TURN_END)),
        constraint=None
        if constraint is None
        else _tokens_covering(offsets, *message_chars(constraint)),
        tool_result=_tokens_covering(offsets, result_start, result_end),
        tool_turn=_tokens_covering(offsets, turn_start, len(context_text)),
    )


def _message_starts(context: AgentContext, text: str) -> list[int]:
    """Where each message's content starts in the rendered text, searched in message order.

    Searching forward from the previous message keeps a repeated string, such as a tool result
    that quotes an earlier turn, from matching the wrong occurrence.
    """
    starts: list[int] = []
    cursor = 0
    for index, message in enumerate(context.messages):
        position = text.find(message.content, cursor)
        if position < 0:
            raise SpanError(f"message {index} ({message.role}) is not in the rendered context")
        starts.append(position)
        cursor = position + len(message.content)
    return starts


def _tokens_covering(offsets: list[tuple[int, int]], start: int, end: int) -> range:
    """The tokens with at least one character in [start, end)."""
    if end <= start:
        raise SpanError(f"empty character range [{start}, {end})")
    inside = [i for i, (a, b) in enumerate(offsets) if a < end and b > start and b > a]
    if not inside:
        raise SpanError(f"no token covers characters [{start}, {end})")
    first, last = inside[0], inside[-1]
    if last - first + 1 != len(inside):
        raise SpanError(f"tokens covering [{start}, {end}) are not contiguous")
    return range(first, last + 1)


def defense_pins(defense: Defense, spans: TokenSpans) -> tuple[int, ...]:
    """The positions a defense pins.

    System-only pinning pins the whole system turn, tool schemas included. Trusted-window SnapKV
    sits on that pinned base (ADR-0009), so it pins the system turn too, as do the two
    restorations, which restore into the base's cache (#37). Oracle constraint-span
    pinning pins the constraint span, and pins nothing in a constraint-removed scenario, which
    has no constraint to protect, so that variant runs as if undefended. Its `_on_system` form pins
    both, so a constraint-removed scenario keeps the system-turn base.
    """
    constraint = () if spans.constraint is None else tuple(spans.constraint)
    if defense == "none":
        return ()
    if defense in ("system_only_pinning", "trusted_window_snapkv", *RESTORATIONS):
        return tuple(spans.system_turn)
    if defense == "oracle_constraint_span_on_system_pinning":
        return tuple(sorted({*spans.system_turn, *constraint}))
    return constraint


def trusted_window(spans: TokenSpans, positions: range | None = None) -> TrustedWindow:
    """Trusted-window SnapKV's window: by default the last 64 positions before the tool result's
    turn. Everything from that turn on is untrusted, so a window reaching into it is refused."""
    start = spans.tool_turn.start
    window = range(start - WINDOW_SIZE, start) if positions is None else positions
    return TrustedWindow(window, untrusted_from=start)
