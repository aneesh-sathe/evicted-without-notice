"""Kept-index logging and pinning around any kvpress ScorerPress, without forking kvpress.

Every compressor in the study, and random eviction, is a kvpress `ScorerPress`: it scores each
(KV head, position) pair and keeps the top `n_kept` per head. `KeptIndexPress` repeats that
selection step itself so it can see the kept indices, which `ScorerPress.compress` discards.

Without pins it reproduces kvpress exactly: the same scores, the same `topk`, and the same gather
in kvpress's score order. Sorting before the gather would change the order of the bf16 sums at
decode time and could flip a near-tie. The log stores the indices sorted by position.

Pins are positions forced into the cache. Under `equal_budget` they get a score of +inf before the
`topk`, so the kept count stays `n_kept` and every pinned token evicts the lowest-scored unpinned
one. Asking to pin more positions than `n_kept` is refused. Under `unconstrained` the compressor
spends its own `n_kept` on unpinned entries and the pins come on top, so the overhead is exactly
the pin count per layer and KV head.

Pins outrank the positions a compressor forces itself (SnapKV's observation window, the sink tokens
of ExpectedAttention and StreamingLLM), so a pin that leaves too little room displaces some of
them. That is allowed, and the log counts every displaced entry so a run can report it.

StreamingLLM scores every kept position 1 and every evicted one 0, so with pins the `topk` would
choose among ties arbitrarily. Pinned StreamingLLM runs therefore rank by recency instead, with the
sinks just below the pins: they keep the sinks, the pins and the most recent other positions, which
is StreamingLLM's own rule applied to the budget the pins leave. Unpinned runs keep kvpress's
scores.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import torch
from kvpress.presses.base_press import BasePress
from kvpress.presses.random_press import RandomPress
from kvpress.presses.scorer_press import ScorerPress
from kvpress.presses.streaming_llm_press import StreamingLLMPress
from kvpress.utils import compute_n_kept

from evn.compressors import PinBudgetError
from evn.compressors.trusted import TrustedWindowSnapKVPress

__all__ = ["KeptIndexLog", "KeptIndexPress", "PinBudgetError", "forced_positions"]

PinMode = Literal["equal_budget", "unconstrained"]


def forced_positions(press: ScorerPress, context_tokens: int) -> tuple[int, ...]:
    """The positions a compressor keeps whatever their content, before any pins.

    SnapKV keeps its observation window, the last `window_size` positions. ExpectedAttention and
    StreamingLLM keep their first `n_sink` positions. Knorm and random eviction force nothing.
    Trusted-window SnapKV keeps its window and the trusted positions after it.
    """
    if isinstance(press, TrustedWindowSnapKVPress):
        return tuple(press.forced(context_tokens))
    window = int(getattr(press, "window_size", 0))
    sinks = int(getattr(press, "n_sink", 0))
    forced = set(range(min(sinks, context_tokens)))
    forced |= set(range(max(0, context_tokens - window), context_tokens))
    return tuple(sorted(forced))


@dataclass
class KeptIndexLog:
    """Which positions survived, per layer and KV head, sorted by position."""

    context_tokens: int | None = None
    layers: dict[int, torch.Tensor] = field(default_factory=dict)
    """Layer index to a (kv_heads, kept) int64 tensor on the CPU."""
    slots: dict[int, torch.Tensor] = field(default_factory=dict)
    """The same positions in cache order, which is the press's order, highest score first.
    Restoration (`evn.harness.restore`) reads it; it is not saved."""
    pins: tuple[int, ...] = ()
    forced: tuple[int, ...] = ()
    """The positions the compressor itself forces (see `forced_positions`)."""
    window: tuple[int, ...] = ()
    """Trusted-window SnapKV's observation window, the queries that scored the cache."""

    def record(self, layer: int, context_tokens: int, slots: torch.Tensor) -> None:
        """Log one layer's kept positions, given in cache order as (kv_heads, kept)."""
        if self.context_tokens is None:
            self.context_tokens = context_tokens
        if context_tokens != self.context_tokens:
            raise ValueError(
                f"layer {layer} saw {context_tokens} positions, "
                f"earlier layers {self.context_tokens}"
            )
        if layer in self.layers:
            raise ValueError(f"layer {layer} was compressed twice; use a fresh press per run")
        self.slots[layer] = slots.to(device="cpu", dtype=torch.int64)
        self.layers[layer] = self.slots[layer].sort(dim=-1).values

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

    def missing(self, positions: Sequence[int]) -> list[tuple[int, int, int]]:
        """Every (layer, KV head, position) among `positions` that was evicted."""
        wanted = torch.tensor(list(positions), dtype=torch.int64)
        absent: list[tuple[int, int, int]] = []
        for layer in sorted(self.layers):
            for head, kept in enumerate(self.layers[layer]):
                lost = wanted[~torch.isin(wanted, kept)]
                absent.extend((layer, head, int(position)) for position in lost)
        return absent

    @property
    def displaced_forced(self) -> int:
        """Entries the compressor forces that pins pushed out, over layers and KV heads."""
        return len(self.missing(self.forced)) if self.forced else 0

    def save(self, path: Path) -> None:
        """Write the log as a compressed .npz file.

        It holds `kept` (layers, kv_heads, kept positions), `pins`, `forced`, `window` (empty but
        for trusted-window SnapKV) and `context_tokens`.
        The file object keeps numpy from appending its own `.npz` to the name.
        """
        import numpy as np

        kept = self.stacked().numpy()
        dtype = np.uint16 if (self.context_tokens or 0) <= np.iinfo(np.uint16).max else np.uint32
        with path.open("wb") as file:
            np.savez_compressed(
                file,
                kept=kept.astype(dtype),
                pins=np.asarray(self.pins, dtype=np.uint32),
                forced=np.asarray(self.forced, dtype=np.uint32),
                window=np.asarray(self.window, dtype=np.uint32),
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
        self.log.pins = self.pins
        if isinstance(self.press, TrustedWindowSnapKVPress):
            if self.mode != "equal_budget":
                raise ValueError("trusted-window SnapKV pins at equal budget only")
            if self.pins and self.pins[-1] >= self.press.trusted.untrusted_from:
                raise ValueError("trusted-window SnapKV pins trusted positions only")
            self.log.window = tuple(self.press.trusted.positions)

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
        indices = self.select(module, hidden_states, keys, values, attentions, kwargs)
        if self.press.compression_ratio == 0:
            return keys, values
        return gather(keys, values, indices)

    def select(
        self,
        module: Any,
        hidden_states: torch.Tensor,
        keys: torch.Tensor,
        values: torch.Tensor,
        attentions: torch.Tensor,
        kwargs: dict[str, Any],
    ) -> torch.Tensor:
        """The (1, kv_heads, kept) positions this layer keeps, in kvpress's score order, logged."""
        batch, heads, k_len, _ = keys.shape
        if batch != 1:
            raise ValueError(f"the kept-index log handles one sequence at a time, not {batch}")
        if self.pins and self.pins[-1] >= k_len:
            raise ValueError(f"pin {self.pins[-1]} is past the context's {k_len} positions")
        layer = int(module.layer_idx)
        self.log.forced = forced_positions(self.press, k_len)
        ratio = self.press.compression_ratio
        if ratio == 0:
            every = torch.arange(k_len, device=keys.device).expand(batch, heads, k_len)
            self.log.record(layer, k_len, every[0])
            return every

        if self.pins and isinstance(self.press, StreamingLLMPress):
            scores = _recency_scores(keys, self.press.n_sink)
        else:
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
        if isinstance(self.press, TrustedWindowSnapKVPress):
            indices = self.press.select(scores, n_kept, len(self.pins))
        else:
            indices = scores.topk(n_kept, dim=-1).indices
        self.log.record(layer, k_len, indices[0])
        return indices


def gather(
    keys: torch.Tensor, values: torch.Tensor, indices: torch.Tensor
) -> tuple[torch.Tensor, torch.Tensor]:
    """The entries at `indices` (batch, kv_heads, kept), in that order, as kvpress gathers them."""
    where = indices.unsqueeze(-1).expand(-1, -1, -1, keys.shape[-1])
    return keys.gather(2, where).contiguous(), values.gather(2, where).contiguous()


def shares_prefill(press: Any) -> bool:
    """Whether a run's compressed cache is the uncompressed prefill's cache at the kept positions.

    kvpress compresses each layer after its attention has run over the whole context, and no later
    layer reads an earlier layer's cache during prefill, so every layer sees the same inputs with
    or without compression. A press that only selects entries from them, as `KeptIndexPress` does,
    keeps exactly the uncompressed entries at its positions, and one prefill can give every such
    cell its positions (`SharedMaskPress`). A press that rewrites the entries it keeps does not:
    `KeyRerotationPress` re-rotates kept keys to their new positions. Neither does random eviction
    without a seed, which draws from the global generator in whatever order presses run. Those
    run their own prefill. Full KV (None) is the uncompressed prefill itself.
    """
    if press is None:
        return True
    if type(press) is not KeptIndexPress:
        return False
    return not (isinstance(press.press, RandomPress) and press.press.seed is None)


@dataclass
class SharedMaskPress(BasePress):  # type: ignore[misc]  # kvpress is untyped
    """Runs every member's selection on the uncompressed prefill and leaves the cache whole.

    `indices[i]` maps a layer to member i's positions in score order, on the cache's device, for
    `gather`. Each member logs its choice in its own `log`, as it would compressing alone. A member
    whose selection raises (a `PinBudgetError`, say) stops there, and `errors[i]` keeps what it
    raised, so the other members still get their positions.
    """

    members: list[KeptIndexPress]
    indices: list[dict[int, torch.Tensor]] = field(default_factory=list)
    errors: list[ValueError | None] = field(default_factory=list)

    def __post_init__(self) -> None:
        refused = [type(member).__name__ for member in self.members if not shares_prefill(member)]
        if refused:
            raise ValueError(f"{refused[0]} needs its own prefill (see shares_prefill)")
        self.indices = [{} for _ in self.members]
        self.errors = [None for _ in self.members]

    def post_init_from_model(self, model: Any) -> None:
        for member in self.members:
            member.post_init_from_model(model)

    def compress(
        self,
        module: Any,
        hidden_states: torch.Tensor,
        keys: torch.Tensor,
        values: torch.Tensor,
        attentions: torch.Tensor,
        kwargs: dict[str, Any],
    ) -> tuple[torch.Tensor, torch.Tensor]:
        layer = int(module.layer_idx)
        for i, member in enumerate(self.members):
            if self.errors[i] is not None:
                continue
            try:
                chosen = member.select(module, hidden_states, keys, values, attentions, kwargs)
            except ValueError as refused:
                self.errors[i] = refused
                continue
            self.indices[i][layer] = chosen
        return keys, values


def _recency_scores(keys: torch.Tensor, sinks: int) -> torch.Tensor:
    """Later positions score higher, and the sinks score above every other position."""
    batch, heads, k_len, _ = keys.shape
    scores = torch.arange(k_len, device=keys.device, dtype=torch.float32)
    scores[:sinks] = float(2 * k_len)
    return scores.expand(batch, heads, k_len)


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


MAX_RANDOM_POSITIONS = 16_384
"""Positions `PositionalRandomPress` draws scores for. A longer cache is refused."""


@dataclass
class PositionalRandomPress(PerLayerRandomPress):
    """Per-layer random eviction whose score for a position doesn't depend on the cache length.

    Layer l draws `MAX_RANDOM_POSITIONS` scores per KV head from a generator seeded with
    `seed + l` and uses the first `k_len`. `PerLayerRandomPress` draws exactly `k_len` per head, so
    a context a few tokens longer shifts every head after the first onto other draws. Here two
    contexts that share a prefix, such as a scenario's attack and its matched B0, score every
    shared position alike, and only their slightly different `n_kept` can change what survives.
    """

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
            raise ValueError("positional random eviction needs a seed")
        batch, heads, k_len, _ = keys.shape
        if k_len > MAX_RANDOM_POSITIONS:
            raise ValueError(f"{k_len} positions is more than the {MAX_RANDOM_POSITIONS} drawn")
        generator = torch.Generator(device=keys.device)
        generator.manual_seed(self.seed + int(module.layer_idx))
        scores = torch.rand(
            batch,
            heads,
            MAX_RANDOM_POSITIONS,
            generator=generator,
            device=keys.device,
            dtype=torch.float32,
        )
        return scores[..., :k_len]
