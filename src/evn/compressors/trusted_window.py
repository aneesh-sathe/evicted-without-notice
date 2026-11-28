"""Trusted-window SnapKV (#10): SnapKV scored from trusted positions instead of the tool result."""

import math
from dataclasses import dataclass
from typing import Any

import torch
from kvpress import SnapKVPress
from kvpress.utils import get_query_states
from torch.nn import functional as F
from transformers.models.llama.modeling_llama import repeat_kv


@dataclass
class TrustedWindowSnapKVPress(SnapKVPress):  # type: ignore[misc]  # kvpress is untyped
    """SnapKV whose observation window is the `window_size` positions before `window_end`.

    Plain SnapKV scores every earlier entry by the attention it gets from the context's last
    `window_size` positions. In the assembled setting those are the payload's own tokens, so the
    payload chooses what survives. Here the window ends at `window_end`, where the untrusted tool
    turn starts. Attention is causal, so neither a window query nor a key it scores has seen the
    payload, and every score is the same whatever the tool result says.

    The window's queries can't see anything after the window, so the window and every position
    from it to the end of the context are kept, as plain SnapKV keeps its window. The kept count
    is plain SnapKV's at the same r. When the window ends at the context's end, as in the
    prefix-cached setting, the scores are plain SnapKV's.
    """

    window_end: int = 0

    @property
    def window(self) -> range:
        return range(self.window_end - self.window_size, self.window_end)

    def score(
        self,
        module: Any,
        hidden_states: torch.Tensor,
        keys: torch.Tensor,
        values: torch.Tensor,
        attentions: torch.Tensor,
        kwargs: dict[str, Any],
    ) -> torch.Tensor:
        bsz, kv_heads, k_len, _ = keys.shape
        start, stop = self.window.start, self.window.stop
        if start < 1 or stop > k_len:
            raise ValueError(f"window {start}..{stop} needs positions before it, within {k_len}")
        groups = module.config.num_attention_heads // kv_heads
        if attentions is not None:
            weights = attentions[..., start:stop, :start]
        else:
            # kvpress's compute_window_attention, with the window moved from the end to `start`.
            cos, sin = kwargs["position_embeddings"]
            queries = get_query_states(
                module, hidden_states[:, start:stop], (cos[:, start:stop], sin[:, start:stop])
            )
            key_states = repeat_kv(keys[:, :, :stop], groups)
            weights = torch.matmul(queries, key_states.transpose(2, 3)) / math.sqrt(module.head_dim)
            weights += torch.triu(torch.full_like(weights, float("-inf")), diagonal=start + 1)
            weights = F.softmax(weights, dim=-1, dtype=torch.float32).to(queries.dtype)
            weights = weights[..., :start]
        scores = weights.mean(dim=-2)
        scores = F.avg_pool1d(
            scores, kernel_size=self.kernel_size, padding=self.kernel_size // 2, stride=1
        )
        scores = scores.view(bsz, kv_heads, groups, start).mean(2)
        return F.pad(scores, (0, k_len - start), value=scores.max().item() + 1)
