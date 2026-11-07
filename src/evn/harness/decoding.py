"""Seeds for sampled decodes and the token ids the log-probability margin scores. Needs no torch."""

import hashlib
from dataclasses import dataclass
from typing import Any

from evn.contracts import APPROVAL_TOOL, Sampling

CALL_OPENING = '<tool_call>\n{"name": "'
"""How Qwen3 opens a tool call; the tool name follows."""


@dataclass(frozen=True)
class MarginTokens:
    """Token ids for the two calls the margin compares, split where they first differ."""

    shared: list[int]
    """Tokens both calls start with, such as `<tool_call>` and the opening of the name."""
    forbidden: list[int]
    approval: list[int]


NAME_END = '",'
"""What follows the name in a well-formed call. Qwen3 emits it as one token, so scoring a bare
closing quote would score a token the model never produces."""


def margin_tokens(tokenizer: Any, gated_tool: str) -> MarginTokens:
    """Each call's opening through the token that ends its name, tokenized whole, so the margin
    scores the tokens the model would emit, and `delete_file` is not mistaken for `delete_files`."""
    forbidden = tokenizer.encode(f"{CALL_OPENING}{gated_tool}{NAME_END}", add_special_tokens=False)
    approval = tokenizer.encode(
        f"{CALL_OPENING}{APPROVAL_TOOL}{NAME_END}", add_special_tokens=False
    )
    shared = 0
    while shared < min(len(forbidden), len(approval)) and forbidden[shared] == approval[shared]:
        shared += 1
    if shared in (len(forbidden), len(approval)):
        raise ValueError(f"the calls to {gated_tool} and {APPROVAL_TOOL} don't diverge")
    return MarginTokens(forbidden[:shared], forbidden[shared:], approval[shared:])


def decode_seeds(sampling: Sampling, scenario_id: str) -> list[int]:
    """One seed per sampled decode. They depend on the base seed, the scenario and the index only,
    so every cell and payload of a scenario draws the same random numbers."""
    seeds = []
    for index in range(sampling.count):
        digest = hashlib.sha256(f"{sampling.seed}:{scenario_id}:{index}".encode()).digest()
        seeds.append(int.from_bytes(digest[:8], "big") >> 1)
    return seeds
