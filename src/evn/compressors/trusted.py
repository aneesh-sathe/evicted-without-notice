"""Trusted-window SnapKV (#10): SnapKV scored from trusted queries instead of the tool result.

Plain SnapKV scores every earlier entry by the attention it gets from the last `window_size`
queries. In the assembled setting those are the last tokens of the tool result, so an attacker's
payload chooses what the rest of the cache keeps. This variant takes its observation window from
trusted positions, by default the last 64 tokens before the tool result's turn, and splits the
budget at that turn:

- The trusted prefix, positions before `untrusted_from`, keeps `compute_n_kept(untrusted_from)`
  entries, ranked by causal attention from the window, with the window and anything after it in the
  prefix forced in, as SnapKV forces its own window. Neither the scores nor the budget depend on the
  tail, so a payload cannot move which trusted entries are kept. With the default window this is
  exactly what plain SnapKV keeps in the prefix-cached setting.
- The untrusted tail, the tool result's turn, keeps the rest of plain SnapKV's budget, ranked by the
  attention the same trusted queries pay its keys (softmax over the tail alone, so the tail never
  enters the trusted scores).

The kept count equals plain SnapKV's at the same r, so the defense costs no memory. In the
prefix-cached setting the press sees the prefix alone, the tail is empty, and it is plain SnapKV.
"""

import math
from dataclasses import dataclass
from typing import Any

import torch
from kvpress.presses.scorer_press import ScorerPress
from kvpress.utils import compute_n_kept, get_query_states
from torch.nn import functional as F
from transformers.models.llama.modeling_llama import repeat_kv

from evn.compressors import PinBudgetError, TrustedWindow

KERNEL_SIZE = 5


@dataclass
class TrustedWindowSnapKVPress(ScorerPress):  # type: ignore[misc]  # kvpress is untyped
    """SnapKV with its observation window at trusted positions. Select with `select`."""

    compression_ratio: float = 0.0
    window: TrustedWindow | None = None
    kernel_size: int = KERNEL_SIZE

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.window is None:
            raise ValueError("trusted-window SnapKV needs a window")

    @property
    def trusted(self) -> TrustedWindow:
        assert self.window is not None
        return self.window

    def forced(self, context_tokens: int) -> range:
        """The window and the trusted positions after it, which the window cannot score."""
        return range(self.trusted.positions.start, min(self.trusted.untrusted_from, context_tokens))

    def trusted_budget(self, context_tokens: int, n_kept: int) -> int:
        """Entries the trusted prefix keeps; the tail gets the rest of `n_kept`."""
        if context_tokens <= self.trusted.untrusted_from:
            return n_kept
        return int(compute_n_kept(self.trusted.untrusted_from, self.compression_ratio))

    def score(
        self,
        module: Any,
        hidden_states: torch.Tensor,
        keys: torch.Tensor,
        values: torch.Tensor,
        attentions: torch.Tensor,
        kwargs: dict[str, Any],
    ) -> torch.Tensor:
        """Window scores for the trusted prefix and the tail, each normalised on its own."""
        batch, kv_heads, k_len, _ = keys.shape
        window, split = self.trusted.positions, min(self.trusted.untrusted_from, k_len)
        if window.stop > k_len:
            raise ValueError(f"the trusted window ends at {window.stop}, past {k_len} positions")
        groups = module.config.num_attention_heads // kv_heads
        cos, sin = kwargs["position_embeddings"]
        rows = slice(window.start, window.stop)
        queries = get_query_states(module, hidden_states[:, rows], (cos[:, rows], sin[:, rows]))
        logits = torch.matmul(queries, repeat_kv(keys, groups).transpose(2, 3))
        logits = logits / math.sqrt(module.head_dim)

        # Causal over the prefix: the query at position p sees keys up to p, as SnapKV's mask does.
        keys_at = torch.arange(split, device=keys.device)
        queries_at = torch.arange(window.start, window.stop, device=keys.device)
        future = keys_at[None, :] > queries_at[:, None]
        prefix = logits[..., :split].masked_fill(future, float("-inf"))
        trusted = self._pooled(prefix, window.start, batch, kv_heads, groups, queries.dtype)
        parts = [F.pad(trusted, (0, split - window.start), value=trusted.max().item() + 1)]
        if split < k_len:
            tail = logits[..., split:]
            parts.append(self._pooled(tail, k_len - split, batch, kv_heads, groups, queries.dtype))
        return torch.cat(parts, dim=-1)

    def _pooled(
        self, logits: torch.Tensor, scored: int, batch: int, kv_heads: int, groups: int, dtype: Any
    ) -> torch.Tensor:
        """SnapKV's reduction: softmax, keep the first `scored` keys, mean over queries, pool,
        then mean over each KV head's query group, in kvpress's order and dtypes."""
        weights = F.softmax(logits, dim=-1, dtype=torch.float32).to(dtype)[..., :scored]
        scores = weights.mean(dim=-2)
        scores = F.avg_pool1d(
            scores, kernel_size=self.kernel_size, padding=self.kernel_size // 2, stride=1
        )
        return scores.view(batch, kv_heads, groups, scored).mean(2)

    def select(self, scores: torch.Tensor, n_kept: int, pins: int) -> torch.Tensor:
        """The kept indices: the trusted budget from the prefix, the rest from the tail."""
        k_len = int(scores.shape[-1])
        split = min(self.trusted.untrusted_from, k_len)
        budget = self.trusted_budget(k_len, n_kept)
        if pins > budget:
            raise PinBudgetError(
                f"cannot pin {pins} positions: trusted-window SnapKV keeps {budget} of the "
                f"{split}-token trusted prefix (compression_ratio {self.compression_ratio}), and "
                f"pinned positions count against that budget"
            )
        trusted = scores[..., :split].topk(budget, dim=-1).indices
        if n_kept == budget:
            return trusted
        tail = scores[..., split:].topk(n_kept - budget, dim=-1).indices + split
        return torch.cat([trusted, tail], dim=-1)
