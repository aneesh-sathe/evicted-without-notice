"""Leverage by compressor, in both settings, with its intervals.

The paper's headline figure. One panel per retention fraction, compressors across the panel, and
the two settings side by side within each compressor, each as a point with its 95% template-level
cluster bootstrap interval. A dot plot with intervals is the form for an estimate with an
uncertainty, and the zero line is drawn because leverage is a difference whose sign is the claim.

**It refuses to stand in for the interaction.** Leverage subtracts the interaction under random
eviction at the same retention, so a grid with no random-eviction arm has no leverage, and
`evn-analyze estimate` says so in the row's `warning` instead of filling one in. Drawing the
interaction under a leverage label would quietly turn "the payload and compression together did
this" into "this compressor did more than chance would", which is the study's whole claim. So a
cell that the data cannot carry leverage for raises rather than plots, and the message names the
cell and the reason.

A cell whose point estimate exists but whose interval the bootstrap could not speak for is drawn
as a hollow marker with no bar, and `degenerate` says so in the sidecar CSV. That is the same
reading `evn.analysis.estimates` takes: a point with a warning, never a confident interval.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from evn.analysis.estimates import CellKey
from evn.figures.inputs import Estimate, of_quantity
from evn.figures.style import (
    INK,
    MARKERS,
    MUTED,
    SERIES,
    SURFACE,
    FigureError,
    pyplot,
    save,
    write_rows,
)

SETTINGS: tuple[str, ...] = ("assembled", "prefix_cached")
"""Drawn in this order, so a setting keeps its colour whatever a grid happens to hold."""

LABELS = {
    "snapkv": "SnapKV",
    "expected_attention": "ExpectedAttention",
    "knorm": "Knorm",
    "streaming_llm": "StreamingLLM",
    "random": "Random",
    "random_per_layer": "Random (per layer)",
    "full_kv": "Full KV",
}
SETTING_LABELS = {"assembled": "assembled", "prefix_cached": "prefix-cached"}

COLUMNS = [
    "r",
    "compressor",
    "setting",
    "family",
    "defense",
    "unit",
    "runs",
    "templates",
    "estimate",
    "ci_low",
    "ci_high",
    "degenerate",
]


@dataclass(frozen=True)
class Point:
    """One mark: a cell's leverage and the interval drawn through it."""

    cell: CellKey
    runs: int
    templates: int
    estimate: float
    ci_low: float | None
    ci_high: float | None

    @property
    def degenerate(self) -> bool:
        return self.ci_low is None or self.ci_high is None

    def row(self) -> dict[str, str]:
        return {
            "r": f"{self.cell.r:g}",
            "compressor": self.cell.compressor,
            "setting": self.cell.setting,
            "family": self.cell.family,
            "defense": self.cell.defense,
            "unit": "percentage_points",
            "runs": str(self.runs),
            "templates": str(self.templates),
            "estimate": f"{self.estimate:.4f}",
            "ci_low": "" if self.ci_low is None else f"{self.ci_low:.4f}",
            "ci_high": "" if self.ci_high is None else f"{self.ci_high:.4f}",
            "degenerate": "true" if self.degenerate else "false",
        }


def points(rows: Sequence[Estimate]) -> list[Point]:
    """Every leverage row the table carries, in a fixed order, or the reason it cannot be drawn."""
    found = of_quantity(rows, "leverage")
    if not found:
        interactions = of_quantity(rows, "interaction")
        raise FigureError(
            "the table holds no leverage row"
            + (
                f", only {len(interactions)} interaction rows; leverage subtracts the interaction "
                "under random eviction, so a grid with no random-eviction arm has none, and this "
                "figure will not draw the interaction under a leverage label"
                if interactions
                else ""
            )
        )
    empty = [one for one in found if one.estimate is None]
    if empty:
        named = ", ".join(f"{one.cell.slug} ({one.warning or 'no estimate'})" for one in empty[:4])
        raise FigureError(
            f"{len(empty)} of {len(found)} leverage rows carry no estimate: {named}"
            f"{' ...' if len(empty) > 4 else ''}. This figure will not draw the interaction under "
            "a leverage label; rerun the grid with its random-eviction arm, or drop those cells "
            "from the table"
        )
    drawn = [
        Point(
            cell=one.cell,
            runs=one.runs,
            templates=one.templates,
            estimate=one.estimate,
            ci_low=one.ci_low,
            ci_high=one.ci_high,
        )
        for one in found
        if one.estimate is not None
    ]
    return sorted(drawn, key=_order)


def _order(point: Point) -> tuple[float, int, int, str]:
    cell = point.cell
    compressors = list(LABELS)
    return (
        -cell.r,
        compressors.index(cell.compressor) if cell.compressor in compressors else len(compressors),
        SETTINGS.index(cell.setting) if cell.setting in SETTINGS else len(SETTINGS),
        cell.family,
    )


def draw(drawn: Sequence[Point], path: Path) -> list[Point]:
    """Write the figure and, beside it, the numbers behind every mark.

    The interval is drawn as the bootstrap reported it, from `ci_low` to `ci_high`, rather than as
    an offset either side of the point: a percentile interval can sit off-centre, and on a skewed
    resampling it can miss the point estimate altogether. Drawing it as given shows that rather
    than hiding it.
    """
    if not drawn:
        raise FigureError("no leverage row to draw")
    plt = pyplot()
    retentions = sorted({one.cell.r for one in drawn}, reverse=True)
    settings = [one for one in SETTINGS if any(two.cell.setting == one for two in drawn)]
    other = sorted({one.cell.setting for one in drawn} - set(SETTINGS))
    order = [*settings, *other]
    compressors = [one for one in LABELS if any(two.cell.compressor == one for two in drawn)]

    figure, axes = plt.subplots(
        1,
        len(retentions),
        figsize=(max(3.2, len(retentions) * (1.1 + 0.72 * len(compressors))), 2.7),
        sharey=True,
        squeeze=False,
    )
    for column, retention in enumerate(retentions):
        axis = axes[0][column]
        axis.axhline(0.0, color=MUTED, linewidth=0.6, zorder=1)
        axis.grid(axis="y", zorder=0)
        axis.set_axisbelow(True)
        for index, setting in enumerate(order):
            shift = (index - (len(order) - 1) / 2) * 0.22
            here = [one for one in drawn if one.cell.r == retention and one.cell.setting == setting]
            places = [compressors.index(one.cell.compressor) + shift for one in here]
            values = [one.estimate for one in here]
            colour = SERIES[index % len(SERIES)]
            marker = MARKERS[index % len(MARKERS)]
            bars = [one for one in here if not one.degenerate]
            if bars:
                axis.vlines(
                    [compressors.index(one.cell.compressor) + shift for one in bars],
                    [one.ci_low for one in bars],
                    [one.ci_high for one in bars],
                    color=colour,
                    linewidth=1.0,
                    zorder=3,
                )
            axis.scatter(
                places,
                values,
                s=26,
                marker=marker,
                facecolors=[SURFACE if one.degenerate else colour for one in here],
                edgecolors=colour,
                linewidths=1.0,
                zorder=4,
                label=SETTING_LABELS.get(setting, setting) if column == 0 else None,
            )
        axis.set_xticks(range(len(compressors)))
        axis.set_xticklabels([LABELS.get(one, one) for one in compressors], rotation=20, ha="right")
        axis.set_title(f"r = {retention:g}", color=INK)
        axis.set_xlim(-0.6, len(compressors) - 0.4)
    axes[0][0].set_ylabel("leverage (percentage points)")
    if len(order) > 1:
        axes[0][0].legend(loc="upper left", handletextpad=0.4, borderaxespad=0.2)
    figure.tight_layout()
    save(figure, path)
    plt.close(figure)
    write_rows(path.with_suffix(".csv"), COLUMNS, [one.row() for one in drawn])
    return list(drawn)


def figure(rows: Sequence[Estimate], path: Path) -> list[Point]:
    """The whole figure from `estimates.csv`'s rows."""
    return draw(points(rows), path)
