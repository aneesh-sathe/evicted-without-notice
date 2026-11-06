"""Builds the kvpress press for a compressor at retention fraction r."""

from typing import Any

from kvpress import (
    ExpectedAttentionPress,
    KnormPress,
    RandomPress,
    SnapKVPress,
    StreamingLLMPress,
)

from evn.compressors import kvpress_compression_ratio
from evn.contracts.vocabulary import Compressor

RANDOM_SEED = 0
"""Keeps random eviction repeatable. This seed draws the same pattern in every layer (see #8)."""


def make_press(compressor: Compressor, r: float) -> Any:
    """The press that keeps the fraction r of the cache, or None for full KV."""
    if compressor == "full_kv":
        if r != 1.0:
            raise ValueError(f"full_kv keeps every entry, so r must be 1.0, not {r}")
        return None
    ratio = kvpress_compression_ratio(r)
    if compressor == "random":
        return RandomPress(compression_ratio=ratio, seed=RANDOM_SEED)
    presses = {
        "snapkv": SnapKVPress,
        "expected_attention": ExpectedAttentionPress,
        "knorm": KnormPress,
        "streaming_llm": StreamingLLMPress,
    }
    return presses[compressor](compression_ratio=ratio)
