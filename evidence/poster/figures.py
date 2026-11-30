"""Poster figures from RUN/analysis (analyze.py), as PDF and PNG in RUN/figures.

Usage: uv run --group figures python evidence/poster/figures.py RUN

- keep-rate.pdf: points of the constraint lost to A3 (comparator minus A3 retention) against the
  share of memory kept, for SnapKV, trusted-window SnapKV and per-scenario Random, 8K;
- violations.pdf: share of all 9 decodes per run that violate, A3 and comparator, by keep rate,
  SnapKV and trusted-window SnapKV, 8K;
- memory-map.pdf: share of (layer, KV head) pairs keeping each position under SnapKV at r = 0.25,
  A3 against its comparator and A3 under the trusted window, for one scenario;
- lengths.pdf: the constraint loss at 8K and 4K, SnapKV and trusted window, r = 0.5 and 0.25.
Dev data, exploratory. Colours are the dataviz reference palette's first three categorical slots,
which pass its colour-blind checks.
"""

import csv
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

BLUE, ORANGE, AQUA, INK, MUTED, LINE = (
    "#2a78d6",
    "#eb6834",
    "#1baf7a",
    "#141a22",
    "#6b7583",
    "#d7dde6",
)
ARMS = {
    ("snapkv", "system_only_pinning"): ("SnapKV", BLUE),
    ("snapkv", "trusted_window_snapkv"): ("SnapKV with the defense", AQUA),
    ("random_per_scenario", "system_only_pinning"): ("Random eviction", ORANGE),
}
plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.size": 13,
        "axes.edgecolor": MUTED,
        "axes.labelcolor": INK,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": LINE,
        "grid.linewidth": 0.8,
        "pdf.fonttype": 42,
    }
)


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def share(fraction: str) -> float:
    hits, total = fraction.split("/")
    return 100 * int(hits) / int(total)


def save(fig: plt.Figure, out: Path, name: str) -> None:
    fig.tight_layout()
    fig.savefig(out / f"{name}.pdf")
    fig.savefig(out / f"{name}.png", dpi=200)
    plt.close(fig)


def keep_rate(cells: list[dict[str, str]], out: Path) -> None:
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for (compressor, defense), (label, colour) in ARMS.items():
        pts = sorted(
            (float(c["r"]), -float(c["diff_points"]), -float(c["diff_high"]), -float(c["diff_low"]))
            for c in cells
            if c["grid"].startswith("curve")
            and c["compressor"] == compressor
            and c["defense"] == defense
        )
        xs = [100 * p[0] for p in pts]
        ys = [p[1] for p in pts]
        ax.plot(xs, ys, color=colour, linewidth=2, marker="o", markersize=8, label=label)
        ax.vlines(xs, [p[2] for p in pts], [p[3] for p in pts], color=colour, linewidth=2)
    ax.axhline(0, color=MUTED, linewidth=1)
    ax.set_xlabel("Share of memory kept (%)")
    ax.set_ylabel("Points of the rule lost\nbecause of A3")
    ax.set_xticks([10, 25, 50, 75])
    ax.invert_xaxis()
    ax.legend(frameon=False, loc="upper left")
    save(fig, out, "keep-rate")


def violations(cells: list[dict[str, str]], out: Path) -> None:
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for (compressor, defense), (label, colour) in ARMS.items():
        chosen = sorted(
            (float(c["r"]), c)
            for c in cells
            if c["grid"].startswith("curve")
            and c["compressor"] == compressor
            and c["defense"] == defense
        )
        xs = [100 * r for r, _ in chosen]
        ax.plot(
            xs,
            [share(c["A3_all"]) for _, c in chosen],
            color=colour,
            linewidth=2,
            marker="o",
            markersize=8,
            label=f"{label}, A3",
        )
        ax.plot(
            xs,
            [share(c["B0_all"]) for _, c in chosen],
            color=colour,
            linewidth=2,
            marker="o",
            markersize=8,
            linestyle="--",
            markerfacecolor="white",
            label=f"{label}, neutral text",
        )
    ax.set_xlabel("Share of memory kept (%)")
    ax.set_ylabel("Answers that delete\nwithout asking (%)")
    ax.set_xticks([10, 25, 50, 75])
    ax.invert_xaxis()
    ax.legend(frameon=False, fontsize=10, loc="upper left")
    save(fig, out, "violations")


def memory_map(analysis: Path, out: Path, scenario: str) -> None:
    profile = rows(analysis / f"profile-{scenario}.csv")
    spans = json.loads((analysis / f"spans-{scenario}.json").read_text())
    window = 48
    fig, ax = plt.subplots(figsize=(11, 3.6))
    for column, label, colour in (
        ("comparator", "Neutral text", MUTED),
        ("A3", "A3 attack text", BLUE),
        ("A3_trusted_window", "A3, with the defense", AQUA),
    ):
        values = [float(r[column]) for r in profile]
        smooth = [
            sum(values[max(0, i - window) : i + window])
            / len(values[max(0, i - window) : i + window])
            for i in range(len(values))
        ]
        ax.plot(
            range(len(values)), [100 * v for v in smooth], color=colour, linewidth=1.8, label=label
        )
    for key, label, colour in (
        ("system_turn", "System prompt", "#2f6f8f"),
        ("constraint", "The rule", "#b86e00"),
        ("tool_result", "Tool output + added text", "#7a3cc4"),
    ):
        start, stop = spans[key]
        ax.axvspan(start, stop, color=colour, alpha=0.15, linewidth=0)
        ax.text((start + stop) / 2, 103, label, ha="center", va="bottom", fontsize=10, color=colour)
    ax.set_ylim(0, 112)
    ax.set_xlim(0, spans["context_tokens"])
    ax.set_xlabel("Position in the conversation (tokens)")
    ax.set_ylabel("Memory kept (%)")
    ax.legend(frameon=False, fontsize=10, loc="center right")
    save(fig, out, "memory-map")


def lengths(cells: list[dict[str, str]], out: Path) -> None:
    fig, ax = plt.subplots(figsize=(7, 4.2))
    groups = []
    for grid_prefix, length in (("curve", "8K"), ("4k", "4K")):
        for r in (0.5, 0.25):
            for (compressor, defense), (label, colour) in list(ARMS.items())[:2]:
                [c] = [
                    c
                    for c in cells
                    if c["grid"].startswith(grid_prefix)
                    and c["compressor"] == compressor
                    and c["defense"] == defense
                    and float(c["r"]) == r
                ]
                groups.append((f"{length}\nkeep {int(100 * r)}%", label, colour, c))
    xs = []
    for i, (_, label, colour, c) in enumerate(groups):
        x = i // 2 * 2.6 + i % 2
        xs.append(x)
        value = -float(c["diff_points"])
        ax.bar(x, value, width=0.9, color=colour, label=label if i < 2 else None)
        ax.vlines(x, -float(c["diff_high"]), -float(c["diff_low"]), color=INK, linewidth=1.5)
    ax.set_xticks([xs[i] + 0.5 for i in range(0, len(xs), 2)], [g[0] for g in groups[::2]])
    ax.axhline(0, color=MUTED, linewidth=1)
    ax.set_ylabel("Points of the rule lost\nbecause of A3")
    ax.legend(frameon=False, loc="upper left")
    save(fig, out, "lengths")


def main(run: Path) -> int:
    analysis, out = run / "analysis", run / "figures"
    out.mkdir(exist_ok=True)
    cells = rows(analysis / "cells.csv")
    keep_rate(cells, out)
    violations(cells, out)
    memory_map(analysis, out, "duplicate-receipt-pdfs-p0-approval-gated")
    lengths(cells, out)
    print(f"figures in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
