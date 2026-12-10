"""Span retention: how much of a token span a compressed cache kept, read from a kept-index log.

A kept-index log (`evn.compressors.kept`) holds, per layer and KV head, the context positions the
compressor kept. Retention of a span is the share of the span's KV entries that survived, over
every layer and head: 1.0 under full KV, 0.0 when no head kept any of it.
"""

from typing import Any

from numpy.typing import NDArray


def span_retention(kept: NDArray[Any], span: range) -> float:
    """The share of `span`'s KV entries kept. `kept` is a log's (layers, KV heads, positions)."""
    if len(span) == 0:
        raise ValueError("an empty span has no retention")
    if kept.ndim != 3:
        raise ValueError(f"kept must be (layers, KV heads, positions), not shape {kept.shape}")
    inside = int(((kept >= span.start) & (kept < span.stop)).sum())
    return inside / (len(span) * int(kept.shape[0]) * int(kept.shape[1]))
