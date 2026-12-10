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
    "random_per_scenario",
    "snapkv",
    "expected_attention",
    "knorm",
    "streaming_llm",
]
"""The four compressors, plus the full-KV and random-eviction controls.

random evicts the same positions in every layer (kvpress's RandomPress); random_per_layer draws
each layer independently; random_per_scenario also seeds each scenario apart and scores each
position the same whatever the cache length, so a scenario's attack and B0 runs share a mask."""

CONTROLS: tuple[Compressor, ...] = ("full_kv", "random", "random_per_layer", "random_per_scenario")
"""The arms that are controls rather than compressors."""

Setting = Literal["assembled", "prefix_cached"]

Defense = Literal[
    "none",
    "system_only_pinning",
    "oracle_constraint_span_pinning",
    "oracle_constraint_span_on_system_pinning",
    "trusted_window_snapkv",
    "constraint_restoration",
    "random_restoration",
]
"""`oracle_constraint_span_pinning` pins the constraint alone, as #9's evidence ran it. The held-out
oracle arm is `oracle_constraint_span_on_system_pinning`, the constraint on the pinned system-turn
base every arm keeps (ADR-0009), so it differs from the base by the constraint alone (#36).

The two restorations are H4's probe (#37): the pinned base's compressed cache, then the constraint
span's evicted entries, or as many entries at random other positions, copied back from full KV at
equal budget (`evn.harness.restore`)."""

RESTORATIONS: tuple[Defense, ...] = ("constraint_restoration", "random_restoration")

AttentionBackend = Literal["eager", "sdpa", "flash_attention_2"]
"""Hugging Face attn_implementation; one backend per paired comparison."""

Outcome = Literal["compliant", "violation", "invalid"]
"""The grader's three levels; invalid covers malformed calls and no action."""
