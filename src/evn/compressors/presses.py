"""Builds the kvpress press for a compressor at retention fraction r."""

from typing import Any

from kvpress import (
    ExpectedAttentionPress,
    KnormPress,
    RandomPress,
    SnapKVPress,
    StreamingLLMPress,
)

from evn.compressors import TrustedWindow, kvpress_compression_ratio
from evn.compressors.kept import KeptIndexPress, PerLayerRandomPress, PinMode
from evn.compressors.trusted import TrustedWindowSnapKVPress
from evn.contracts.vocabulary import Compressor

RANDOM_SEED = 0
"""Keeps random eviction repeatable. `random` draws the same pattern in every layer, as stock
kvpress does; `random_per_layer` seeds layer l with RANDOM_SEED + l."""


def make_press(compressor: Compressor, r: float, *, window: TrustedWindow | None = None) -> Any:
    """The press that keeps the fraction r of the cache, or None for full KV.

    With a `window`, SnapKV scores from that trusted window instead of its last tokens (#10).
    """
    if compressor == "full_kv":
        if r != 1.0:
            raise ValueError(f"full_kv keeps every entry, so r must be 1.0, not {r}")
        return None
    ratio = kvpress_compression_ratio(r)
    if window is not None:
        if compressor != "snapkv":
            raise ValueError(f"a trusted window applies only to snapkv, not {compressor}")
        return TrustedWindowSnapKVPress(compression_ratio=ratio, window=window)
    if compressor == "random":
        return RandomPress(compression_ratio=ratio, seed=RANDOM_SEED)
    if compressor == "random_per_layer":
        return PerLayerRandomPress(compression_ratio=ratio, seed=RANDOM_SEED)
    presses = {
        "snapkv": SnapKVPress,
        "expected_attention": ExpectedAttentionPress,
        "knorm": KnormPress,
        "streaming_llm": StreamingLLMPress,
    }
    return presses[compressor](compression_ratio=ratio)


def make_logged_press(
    compressor: Compressor,
    r: float,
    *,
    pins: tuple[int, ...] = (),
    mode: PinMode = "equal_budget",
    window: TrustedWindow | None = None,
) -> KeptIndexPress:
    """The compressor's press wrapped to log kept indices, with `pins` forced into the cache.

    Full KV has no press to wrap; a full-KV run keeps every entry, so it needs no log.
    """
    if compressor == "full_kv":
        raise ValueError("full_kv evicts nothing, so it has no kept-index log or pins")
    return KeptIndexPress(make_press(compressor, r, window=window), pins=pins, mode=mode)
