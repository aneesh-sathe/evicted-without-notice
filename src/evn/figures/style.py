"""One place for the figures' look, their file format, and the sidecar data every one writes.

Three rules this module exists to keep.

**Every figure writes the numbers it drew.** A PDF cannot be checked by a gate or re-read by a
reviewer, so each figure saves a CSV of exactly the values behind its marks, beside the PDF and
with the same stem. `evidence/20/check_gate.py` reads those CSVs, not the pictures.

**Regenerating gives byte-identical files.** Matplotlib stamps a PDF with the time it was written,
which would make every re-run differ; `save` clears that field. Nothing else in a figure depends
on the clock, the locale or a dictionary's order.

**Colour follows the method in the `dataviz` skill, not taste.** The two categorical hues are its
reference palette's first two slots, in fixed order, and its validator passes them on a white page
(worst adjacent pair: Delta E 24.7 under protanopia, 33.6 at normal vision, both above the floor).
Marker shape repeats the distinction, so identity never rests on colour alone in print. The
retention mask is a magnitude, so it uses one hue light to dark from the same palette's sequential
ramp, never a rainbow.
"""

import csv
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

SURFACE = "#ffffff"
"""The paper's page, which is what the palette was validated against."""

SERIES: tuple[str, ...] = ("#2a78d6", "#eb6834")
"""Categorical slots 1 and 2, assigned in this fixed order and never cycled."""

MARKERS: tuple[str, ...] = ("o", "s")
"""The secondary encoding, so a colourblind or greyscale reader still separates the series."""

SEQUENTIAL: tuple[str, ...] = (
    "#cde2fb",
    "#9ec5f4",
    "#6da7ec",
    "#3987e5",
    "#2a78d6",
    "#1c5cab",
    "#104281",
)
"""One hue, light to dark: the magnitude ramp for the retention mask."""

INK = "#0b0b0b"
MUTED = "#5c5c5a"
GRID = "#dcdcd8"
"""Text and rules stay in ink, never in a series colour."""

POINTS = 100.0
"""Rates are stored as proportions and reported in percentage points."""


class FigureError(Exception):
    """The data handed in cannot carry this figure."""


def rc() -> dict[str, Any]:
    """Recessive axes, thin marks, one font, and no interactive backend."""
    return {
        "figure.dpi": 200,
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.02,
        "font.family": "DejaVu Sans",
        "font.size": 8,
        "axes.titlesize": 9,
        "axes.labelsize": 8,
        "axes.edgecolor": MUTED,
        "axes.linewidth": 0.6,
        "axes.facecolor": SURFACE,
        "axes.labelcolor": INK,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.facecolor": SURFACE,
        "grid.color": GRID,
        "grid.linewidth": 0.5,
        "legend.frameon": False,
        "legend.fontsize": 8,
        "lines.linewidth": 1.0,
        "text.color": INK,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "xtick.labelsize": 7.5,
        "ytick.labelsize": 7.5,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "pdf.fonttype": 42,
    }


def pyplot() -> Any:
    """Matplotlib with a file-only backend and this project's settings applied.

    Imported here rather than at module scope, so a checkout without the `figures` group can
    still import `evn.figures` and get a clear error only when a figure is actually drawn.
    """
    try:
        import matplotlib
    except ModuleNotFoundError as error:  # pragma: no cover - the group is installed in the gate
        raise FigureError(
            "matplotlib is not installed; figures need the figures group: "
            "`uv run --group figures evn-figures ...`"
        ) from error
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update(rc())
    return plt


def colormap() -> Any:
    """The sequential ramp as a matplotlib colormap, light to dark in one hue."""
    from matplotlib.colors import LinearSegmentedColormap

    return LinearSegmentedColormap.from_list("evn-sequential", SEQUENTIAL)


def save(figure: Any, path: Path) -> None:
    """Write a PDF with no creation date, so a re-run produces the same bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, format="pdf", metadata={"CreationDate": None})


def write_rows(path: Path, columns: Sequence[str], rows: Sequence[Mapping[str, str]]) -> None:
    """The numbers behind a figure's marks, beside the figure."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(columns))
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
