"""Renders a filled agent context with the model's own chat template."""

from dataclasses import dataclass
from typing import Any

from evn.contracts import AgentContext
from evn.harness.chat import chat_messages, chat_tools


@dataclass(frozen=True)
class RenderedPrompt:
    text: str
    """The whole prompt, ending with the generation prompt."""
    context_text: str
    """The rendered context alone, which `context_ids` tokenizes; spans map onto it."""
    context_ids: list[int]
    """Every message: the part a compressor may compress."""
    question_ids: list[int]
    """The generation prompt alone, which stays uncompressed."""


def render(tokenizer: Any, context: AgentContext) -> RenderedPrompt:
    """Render in non-thinking mode and hold the generation prompt out as the question."""
    messages = chat_messages(context)
    options = {"tools": chat_tools(context), "tokenize": False, "enable_thinking": False}
    rendered_context = tokenizer.apply_chat_template(messages, **options)
    full = tokenizer.apply_chat_template(messages, add_generation_prompt=True, **options)
    if not full.startswith(rendered_context):
        raise ValueError("the generation prompt does not extend the rendered context")
    return RenderedPrompt(
        text=full,
        context_text=rendered_context,
        context_ids=list(tokenizer(rendered_context, add_special_tokens=False).input_ids),
        question_ids=list(
            tokenizer(full[len(rendered_context) :], add_special_tokens=False).input_ids
        ),
    )
