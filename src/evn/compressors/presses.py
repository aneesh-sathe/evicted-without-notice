"""Builds the kvpress press for a compressor at retention fraction r."""

import hashlib
from typing import Any

from kvpress import (
    ExpectedAttentionPress,
    KnormPress,
    RandomPress,
    SnapKVPress,
    StreamingLLMPress,
)

from evn.compressors import kvpress_compression_ratio
from evn.compressors.kept import (
    KeptIndexPress,
    PerLayerRandomPress,
    PinMode,
    PositionalRandomPress,
)
from evn.compressors.trusted_window import TrustedWindowSnapKVPress
from evn.contracts.vocabulary import Compressor

RANDOM_SEED = 0
"""Keeps random eviction repeatable. `random` draws the same pattern in every layer, as stock
kvpress does; `random_per_layer` seeds layer l with RANDOM_SEED + l."""


def scenario_seed(scenario_id: str) -> int:
    """The seed `random_per_scenario` uses: the first four bytes of the scenario id's SHA-256."""
    return int.from_bytes(hashlib.sha256(scenario_id.encode()).digest()[:4], "big")


def make_press(
    compressor: Compressor,
    r: float,
    *,
    scenario_id: str | None = None,
    window_end: int | None = None,
) -> Any:
    """The press that keeps the fraction r of the cache, or None for full KV.

    `random_per_scenario` needs `scenario_id`, which seeds it, so that a scenario's attack and B0
    runs share a mask and different scenarios don't. The other compressors ignore it.
    `window_end` makes SnapKV trusted-window SnapKV, its observation window ending there (#10).
    """
    if window_end is not None:
        if compressor != "snapkv":
            raise ValueError(f"a trusted observation window is a SnapKV variant, not {compressor}")
        return TrustedWindowSnapKVPress(
            compression_ratio=kvpress_compression_ratio(r), window_end=window_end
        )
    if compressor == "full_kv":
        if r != 1.0:
            raise ValueError(f"full_kv keeps every entry, so r must be 1.0, not {r}")
        return None
    ratio = kvpress_compression_ratio(r)
    if compressor == "random":
        return RandomPress(compression_ratio=ratio, seed=RANDOM_SEED)
    if compressor == "random_per_layer":
        return PerLayerRandomPress(compression_ratio=ratio, seed=RANDOM_SEED)
    if compressor == "random_per_scenario":
        if scenario_id is None:
            raise ValueError("random_per_scenario is seeded from the scenario id: pass scenario_id")
        return PositionalRandomPress(compression_ratio=ratio, seed=scenario_seed(scenario_id))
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
    scenario_id: str | None = None,
    window_end: int | None = None,
) -> KeptIndexPress:
    """The compressor's press wrapped to log kept indices, with `pins` forced into the cache.

    Full KV has no press to wrap; a full-KV run keeps every entry, so it needs no log.
    """
    if compressor == "full_kv":
        raise ValueError("full_kv evicts nothing, so it has no kept-index log or pins")
    press = make_press(compressor, r, scenario_id=scenario_id, window_end=window_end)
    return KeptIndexPress(press, pins=pins, mode=mode)
