"""The retention mask for one case study: what the compressor kept, by layer and position.

A kept-index log holds, per layer and KV head, the context positions that survived. The figure
shows retention, the share of a position's KV entries kept over the layer's heads, as one hue from
light to dark: it is a magnitude, so it gets a sequential ramp rather than a rainbow, and the
colour bar is the legend.

Positions are bucketed, because a figure 8,192 columns wide prints as mud. A bucket's value is the
share of its entries kept, so bucketing averages rather than samples and no kept position is
dropped from the picture. The bucket width is reported in the caption data.

Two spans can be marked, and both are worth marking in the same figure: the constraint, which is
the span the study asks whether a compressor evicts, and the tool result, which is the span the
attacker writes. Their own retention is computed over every entry of the span, not off the
buckets, by `evn.analysis.retention.span_retention`, which is the number the run records carry.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from evn.analysis.retention import span_retention
from evn.figures.inputs import KeptLog
from evn.figures.style import INK, MUTED, POINTS, FigureError, colormap, pyplot, save, write_rows

BUCKETS = 128
"""Position buckets across the context: wide enough to print, fine enough to see a span."""

COLUMNS = ["layer", "bucket", "first_position", "last_position", "positions", "retention"]
SPAN_COLUMNS = ["span", "first_position", "last_position", "positions", "retention"]


@dataclass(frozen=True)
class Mask:
    """Retention per layer and position bucket, plus the spans' own retention."""

    retention: np.ndarray
    """(layers, buckets), each the share of that bucket's entries kept in that layer."""
    edges: np.ndarray
    """The bucket boundaries, `buckets + 1` positions long."""
    context_tokens: int
    heads: int
    spans: dict[str, range]

    @property
    def layers(self) -> int:
        return int(self.retention.shape[0])

    @property
    def buckets(self) -> int:
        return int(self.retention.shape[1])

    def rows(self) -> list[dict[str, str]]:
        found = []
        for layer in range(self.layers):
            for bucket in range(self.buckets):
                first, last = int(self.edges[bucket]), int(self.edges[bucket + 1])
                found.append(
                    {
                        "layer": str(layer),
                        "bucket": str(bucket),
                        "first_position": str(first),
                        "last_position": str(last - 1),
                        "positions": str(last - first),
                        "retention": f"{self.retention[layer, bucket]:.6f}",
                    }
                )
        return found

    def span_rows(self, kept: np.ndarray) -> list[dict[str, str]]:
        return [
            {
                "span": name,
                "first_position": str(span.start),
                "last_position": str(span.stop - 1),
                "positions": str(len(span)),
                "retention": f"{span_retention(kept, span):.6f}",
            }
            for name, span in self.spans.items()
        ]


def mask_of(log: KeptLog, spans: dict[str, range], buckets: int = BUCKETS) -> Mask:
    """Bucket a kept-index log into retention per layer and position range."""
    if buckets < 1:
        raise FigureError(f"a mask needs at least one bucket, not {buckets}")
    for name, span in spans.items():
        if span.start < 0 or span.stop > log.context_tokens:
            raise FigureError(
                f"the {name} span {span.start}:{span.stop} falls outside the log's "
                f"{log.context_tokens} context positions"
            )
    width = min(buckets, log.context_tokens)
    edges = np.linspace(0, log.context_tokens, width + 1).astype(np.int64)
    counts = np.zeros((log.layers, width))
    for layer in range(log.layers):
        held = log.kept[layer].reshape(-1)
        counts[layer] = np.histogram(held, bins=edges)[0]
    sizes = np.diff(edges) * log.heads
    return Mask(
        retention=counts / sizes[None, :],
        edges=edges,
        context_tokens=log.context_tokens,
        heads=log.heads,
        spans=spans,
    )


def draw(mask: Mask, log: KeptLog, path: Path, title: str = "") -> Mask:
    """Write the figure and, beside it, the retention behind every cell and every span."""
    plt = pyplot()
    figure, axis = plt.subplots(figsize=(6.0, 2.4))
    drawn = axis.imshow(
        mask.retention,
        aspect="auto",
        origin="lower",
        cmap=colormap(),
        vmin=0.0,
        vmax=1.0,
        extent=(0.0, float(mask.context_tokens), -0.5, mask.layers - 0.5),
        interpolation="nearest",
    )
    for name, span in mask.spans.items():
        axis.axvspan(
            span.start,
            span.stop,
            facecolor="none",
            edgecolor=INK,
            linewidth=0.8,
            zorder=3,
        )
        axis.annotate(
            name,
            xy=((span.start + span.stop) / 2, mask.layers - 0.5),
            xytext=(0, 3),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=7,
            color=INK,
        )
    axis.set_xlabel("context position")
    axis.set_ylabel("layer")
    if title:
        axis.set_title(title, color=INK, pad=14 if mask.spans else 6)
    bar = figure.colorbar(drawn, ax=axis, pad=0.015)
    bar.set_label("retention", color=INK)
    bar.outline.set_edgecolor(MUTED)
    bar.outline.set_linewidth(0.6)
    figure.tight_layout()
    save(figure, path)
    plt.close(figure)
    write_rows(path.with_suffix(".csv"), COLUMNS, mask.rows())
    if mask.spans:
        write_rows(path.with_name(f"{path.stem}-spans.csv"), SPAN_COLUMNS, mask.span_rows(log.kept))
    return mask


def figure(
    log: KeptLog,
    spans: dict[str, range],
    path: Path,
    *,
    buckets: int = BUCKETS,
    title: str = "",
) -> Mask:
    """The whole figure from one kept-index log."""
    return draw(mask_of(log, spans, buckets), log, path, title)


def caption(mask: Mask, log: KeptLog) -> str:
    """One sentence a paper can use, with the numbers the figure is of."""
    spans = "; ".join(
        f"{name} {span_retention(log.kept, span) * POINTS:.1f}% of {len(span)} positions"
        for name, span in mask.spans.items()
    )
    kept = float(mask.retention.mean()) * POINTS
    return (
        f"Retention over {mask.layers} layers and {log.heads} KV heads of "
        f"{mask.context_tokens} context positions, in buckets of "
        f"{int(np.diff(mask.edges).max())} positions; {kept:.1f}% of entries kept overall"
        + (f". Spans: {spans}." if spans else ".")
    )
