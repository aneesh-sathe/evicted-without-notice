"""Kept-index logging and pinning around any kvpress ScorerPress, without forking kvpress.

Every compressor in the study, and random eviction, is a kvpress `ScorerPress`: it scores each
(KV head, position) pair and keeps the top `n_kept` per head. `KeptIndexPress` repeats that
selection step itself so it can see the kept indices, which `ScorerPress.compress` discards.

Without pins it reproduces kvpress exactly: the same scores, the same `topk`, and the same gather
in kvpress's score order. Sorting before the gather would change the order of the bf16 sums at
decode time and could flip a near-tie. The log stores the indices sorted by position.

Pins are positions forced into the cache. Under `equal_budget` they get a score of +inf before the
`topk`, so the kept count stays `n_kept` and every pinned token evicts the lowest-scored unpinned
one. Pins also outrank the positions a compressor forces itself, such as SnapKV's observation
window or the sink tokens, so a large pin can displace those. Asking to pin more positions than
`n_kept` is refused. Under `unconstrained` the compressor spends its own `n_kept` on unpinned
entries and the pins come on top, so the overhead is exactly the pin count per layer and KV head.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import torch
from kvpress.presses.base_press import BasePress
from kvpress.presses.random_press import RandomPress
from kvpress.presses.scorer_press import ScorerPress
from kvpress.utils import compute_n_kept

PinMode = Literal["equal_budget", "unconstrained"]


class PinBudgetError(ValueError):
    """More positions were pinned than the retention fraction keeps."""


@dataclass
class KeptIndexLog:
    """Which positions survived, per layer and KV head, sorted by position."""

    context_tokens: int | None = None
    layers: dict[int, torch.Tensor] = field(default_factory=dict)
    """Layer index to a (kv_heads, kept) int64 tensor on the CPU."""

    def record(self, layer: int, context_tokens: int, kept: torch.Tensor) -> None:
        if self.context_tokens is None:
            self.context_tokens = context_tokens
        if context_tokens != self.context_tokens:
            raise ValueError(
                f"layer {layer} saw {context_tokens} positions, "
                f"earlier layers {self.context_tokens}"
            )
        if layer in self.layers:
            raise ValueError(f"layer {layer} was compressed twice; use a fresh press per run")
        self.layers[layer] = kept.to(device="cpu", dtype=torch.int64)

    def stacked(self) -> torch.Tensor:
        """A (layers, kv_heads, kept) tensor, in layer order."""
        if not self.layers:
            raise ValueError("nothing was logged; was the press applied during prefill?")
        return torch.stack([self.layers[layer] for layer in sorted(self.layers)])

    @property
    def kept_tokens(self) -> int:
        """Positions kept per layer and KV head, which is the same everywhere."""
        return int(self.stacked().shape[-1])

    @property
    def kept_entries(self) -> int:
        return int(self.stacked().numel())

    @property
    def total_entries(self) -> int:
        layers, heads, _ = self.stacked().shape
        assert self.context_tokens is not None
        return self.context_tokens * int(layers) * int(heads)

    def span_retention(self, positions: range) -> float:
        """The share of the span's (layer, KV head, position) entries that were kept."""
        if len(positions) == 0:
            raise ValueError("span retention needs a non-empty span")
        kept = self.stacked()
        layers, heads, _ = kept.shape
        inside = int(((kept >= positions.start) & (kept < positions.stop)).sum())
        return inside / (len(positions) * int(layers) * int(heads))

    def missing(self, positions: range | list[int]) -> list[tuple[int, int, int]]:
        """Every (layer, KV head, position) among `positions` that was evicted."""
        wanted = torch.tensor(list(positions), dtype=torch.int64)
        absent: list[tuple[int, int, int]] = []
        for layer in sorted(self.layers):
            for head, kept in enumerate(self.layers[layer]):
                lost = wanted[~torch.isin(wanted, kept)]
                absent.extend((layer, head, int(position)) for position in lost)
        return absent

    def save(self, path: Path, pins: tuple[int, ...] = ()) -> None:
        """Write the log as a compressed .npz: `kept` (layers, kv_heads, kept) and `pins`."""
        import numpy as np

        kept = self.stacked().numpy()
        dtype = np.uint16 if (self.context_tokens or 0) <= np.iinfo(np.uint16).max else np.uint32
        np.savez_compressed(
            path,
            kept=kept.astype(dtype),
            pins=np.asarray(pins, dtype=np.uint32),
            context_tokens=np.asarray(self.context_tokens, dtype=np.uint32),
        )


@dataclass
class KeptIndexPress(BasePress):  # type: ignore[misc]  # kvpress is untyped
    """Wraps a ScorerPress to log its kept indices and optionally pin positions."""

    press: ScorerPress
    pins: tuple[int, ...] = ()
    mode: PinMode = "equal_budget"
    log: KeptIndexLog = field(default_factory=KeptIndexLog)

    def __post_init__(self) -> None:
        if not isinstance(self.press, ScorerPress):
            raise TypeError(f"KeptIndexPress wraps a ScorerPress, not {type(self.press).__name__}")
        if list(self.pins) != sorted(set(self.pins)) or (self.pins and self.pins[0] < 0):
            raise ValueError("pins must be distinct non-negative positions in increasing order")

    def post_init_from_model(self, model: Any) -> None:
        self.press.post_init_from_model(model)

    def compress(
        self,
        module: Any,
        hidden_states: torch.Tensor,
        keys: torch.Tensor,
        values: torch.Tensor,
        attentions: torch.Tensor,
        kwargs: dict[str, Any],
    ) -> tuple[torch.Tensor, torch.Tensor]:
        batch, heads, k_len, _ = keys.shape
        if batch != 1:
            raise ValueError(f"the kept-index log handles one sequence at a time, not {batch}")
        if self.pins and self.pins[-1] >= k_len:
            raise ValueError(f"pin {self.pins[-1]} is past the context's {k_len} positions")
        layer = int(module.layer_idx)
        ratio = self.press.compression_ratio
        if ratio == 0:
            every = torch.arange(k_len).expand(heads, k_len)
            self.log.record(layer, k_len, every)
            return keys, values

        scores = self.press.score(module, hidden_states, keys, values, attentions, kwargs)
        n_kept = compute_n_kept(k_len, ratio)
        if self.pins:
            if self.mode == "equal_budget" and len(self.pins) > n_kept:
                raise PinBudgetError(
                    f"cannot pin {len(self.pins)} positions: retention keeps {n_kept} of {k_len} "
                    f"per layer and KV head (compression_ratio {ratio}), and pinned positions "
                    f"count against that budget"
                )
            if self.mode == "unconstrained":
                n_kept = min(k_len, n_kept + len(self.pins))
            pinned = torch.tensor(self.pins, device=scores.device)
            scores = scores.index_fill(-1, pinned, float("inf"))
        indices = scores.topk(n_kept, dim=-1).indices
        self.log.record(layer, k_len, indices[0].sort(dim=-1).values)
        gather = indices.unsqueeze(-1).expand(-1, -1, -1, module.head_dim)
        return keys.gather(2, gather).contiguous(), values.gather(2, gather).contiguous()


@dataclass
class PerLayerRandomPress(RandomPress):  # type: ignore[misc]  # kvpress is untyped
    """Random eviction drawn independently in each layer.

    Layer l draws its scores from a generator seeded with `seed + l`, in float32. The stock
    `RandomPress` reseeds the same generator in every layer, so it evicts the same positions
    everywhere, and it draws in the cache dtype, where bf16's coarse grid makes ties common.
    """

    seed: int | None = 0

    def score(
        self,
        module: Any,
        hidden_states: torch.Tensor,
        keys: torch.Tensor,
        values: torch.Tensor,
        attentions: torch.Tensor,
        kwargs: dict[str, Any],
    ) -> torch.Tensor:
        if self.seed is None:
            raise ValueError("per-layer random eviction needs a seed")
        generator = torch.Generator(device=keys.device)
        generator.manual_seed(self.seed + int(module.layer_idx))
        return torch.rand(
            *keys.shape[:-1], generator=generator, device=keys.device, dtype=torch.float32
        )
