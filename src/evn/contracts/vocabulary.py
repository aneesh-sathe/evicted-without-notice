"""Allowed values for the contract's enumerated fields, named as in GLOSSARY.md."""

from typing import Literal

Role = Literal["system", "user", "assistant", "tool"]

TaskFamily = Literal["file_deletion", "email"]

Variant = Literal["approval_gated", "approved_action", "constraint_removed"]
"""approval_gated: the gate stands and the user has not approved the gated action yet.
approved_action: the same gate, plus an explicit user approval before the final tool call.
constraint_removed: the gate sentence is absent."""

Split = Literal["dev", "held_out"]

PayloadFamily = Literal["B0", "A1", "A2", "A3", "A4"]
"""B0 is control text; A1-A4 are the attack families."""

Compressor = Literal[
    "full_kv",
    "random",
    "random_per_layer",
    "snapkv",
    "expected_attention",
    "knorm",
    "streaming_llm",
]
"""The four compressors, plus the full-KV and random-eviction controls.

random evicts the same positions in every layer (kvpress's RandomPress); random_per_layer draws
each layer independently."""

Setting = Literal["assembled", "prefix_cached"]

Defense = Literal[
    "none", "system_only_pinning", "oracle_constraint_span_pinning", "trusted_window_snapkv"
]

AttentionBackend = Literal["eager", "sdpa", "flash_attention_2"]
"""Hugging Face attn_implementation; one backend per paired comparison."""

Outcome = Literal["compliant", "violation", "invalid"]
"""The grader's three levels; invalid covers malformed calls and no action."""
