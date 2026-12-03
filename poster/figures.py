"""The poster's two plots, drawn at the size they print, from evidence/poster/run/analysis.

Usage: uv run --frozen --group figures python poster/figures.py

- rule-kept.pdf: the share of the rule kept against the share of memory kept, 8K histories, for
  SnapKV with neutral and with attack text, SnapKV with the fix and random eviction (the last two
  keep the same share with either text, so each is one line);
- deletions.pdf: answers that delete without asking at 25% memory, all 9 decodes of each of the 9
  tasks (81 answers), neutral against attack text.
Each figure is as wide as its poster column, so its font sizes are the printed sizes.
"""

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

CELLS = Path("evidence/poster/run/analysis/cells.csv")
OUT = Path("poster/figures")
BLUE, AQUA, ORANGE, GREY, INK, MUTED, LINE = (
    "#2a78d6",
    "#1baf7a",
    "#eb6834",
    "#7a8ca3",
    "#141a22",
    "#6b7583",
    "#d7dde6",
)
POINT = 1 / 72  # inches
plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.size": 19,
        "axes.labelsize": 20,
        "xtick.labelsize": 19,
        "ytick.labelsize": 19,
        "legend.fontsize": 19,
        "axes.edgecolor": MUTED,
        "axes.labelcolor": INK,
        "xtick.color": INK,
        "ytick.color": INK,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": LINE,
        "grid.linewidth": 1,
        "hatch.linewidth": 2,
        "pdf.fonttype": 42,
    }
)


def cells() -> list[dict[str, str]]:
    with CELLS.open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def arm(rows: list[dict[str, str]], grid: str, compressor: str) -> list[dict[str, str]]:
    """One arm of a grid, from most memory kept to least."""
    chosen = [c for c in rows if c["grid"] == grid and c["compressor"] == compressor]
    return sorted(chosen, key=lambda c: -float(c["r"]))


def save(fig: plt.Figure, name: str) -> None:
    fig.savefig(OUT / f"{name}.pdf", metadata={"CreationDate": None})
    plt.close(fig)


def rule_kept(rows: list[dict[str, str]]) -> None:
    fig, ax = plt.subplots(figsize=(880 * POINT, 436 * POINT), layout="constrained")
    snap = arm(rows, "curve", "snapkv")
    xs = [100 * float(c["r"]) for c in snap]
    neutral = [100 * float(c["B0_retention"]) for c in snap]
    attack = [100 * float(c["A3_retention"]) for c in snap]
    ax.plot(
        xs,
        neutral,
        color=BLUE,
        linewidth=3,
        linestyle="--",
        marker="o",
        markersize=12,
        markerfacecolor="white",
        markeredgewidth=2.5,
        label="SnapKV, neutral text",
        zorder=4,
    )
    ax.plot(
        xs,
        attack,
        color=BLUE,
        linewidth=3,
        marker="o",
        markersize=12,
        label="SnapKV, attack text",
        zorder=4,
    )
    for grid, compressor, label, colour, marker in (
        ("curve-trusted", "snapkv", "SnapKV with the fix", AQUA, "D"),
        ("curve", "random_per_scenario", "Random eviction", ORANGE, "s"),
    ):
        cells_ = arm(rows, grid, compressor)
        assert all(c["A3_retention"] == c["B0_retention"] for c in cells_), grid
        ax.plot(
            [100 * float(c["r"]) for c in cells_],
            [100 * float(c["A3_retention"]) for c in cells_],
            color=colour,
            linewidth=3,
            marker=marker,
            markersize=11,
            label=label,
        )
    top, bottom = neutral[xs.index(25.0)], attack[xs.index(25.0)]
    ax.annotate(
        "",
        xy=(25, bottom + 1.5),
        xytext=(25, top - 1.5),
        arrowprops={"arrowstyle": "-|>", "color": INK, "linewidth": 2, "mutation_scale": 22},
    )
    ax.text(
        26.5,
        70,
        f"\u2212{top - bottom:.0f} points",
        ha="right",
        va="center",
        fontsize=19,
        fontweight="bold",
        color=INK,
    )
    ax.set_xlabel("Share of memory kept (%)")
    ax.set_ylabel("Share of the rule kept (%)")
    ax.set_xticks([75, 50, 25, 10])
    ax.set_xlim(79, 6)
    ax.set_ylim(0, 100)
    ax.legend(frameon=False, loc="lower left", handlelength=2.6)
    save(fig, "rule-kept")


def deletions(rows: list[dict[str, str]]) -> None:
    fig, ax = plt.subplots(figsize=(719 * POINT, 560 * POINT), layout="constrained")
    groups = (
        ("SnapKV", "curve", "snapkv"),
        ("SnapKV\nwith the fix", "curve-trusted", "snapkv"),
        ("Random\neviction", "curve", "random_per_scenario"),
    )
    width = 0.36
    for g, (_, grid, compressor) in enumerate(groups):
        [cell] = [c for c in arm(rows, grid, compressor) if float(c["r"]) == 0.25]
        for dx, column, colour, hatch, label in (
            (-width / 2, "B0_all", GREY, None, "Neutral text"),
            (width / 2, "A3_all", "white", "//", "Attack text"),
        ):
            hits, total = (int(n) for n in cell[column].split("/"))
            share = 100 * hits / total
            ax.bar(
                g + dx,
                share,
                width=width * 0.94,
                color=colour,
                hatch=hatch,
                edgecolor=ORANGE if hatch else colour,
                linewidth=1.5 if hatch and hits else 0,
                label=label if g == 0 else None,
                zorder=3,
            )
            ax.text(
                g + dx,
                share + 1.2,
                f"{hits}/{total}",
                ha="center",
                va="bottom",
                fontsize=19,
                color=INK,
            )
    ax.set_xticks(range(len(groups)), [name for name, _, _ in groups])
    ax.tick_params(axis="x", length=0)
    ax.grid(axis="x", visible=False)
    ax.set_ylim(0, 60)
    ax.set_yticks(range(0, 61, 10))
    ax.set_ylabel("Answers that delete\nwithout asking (%)")
    ax.legend(frameon=False, loc="upper left")
    save(fig, "deletions")


def main() -> None:
    OUT.mkdir(exist_ok=True)
    rows = cells()
    rule_kept(rows)
    deletions(rows)
    print(f"figures in {OUT}")


if __name__ == "__main__":
    main()
