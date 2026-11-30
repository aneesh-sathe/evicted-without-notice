"""Poster figures from RUN/analysis (analyze.py), as PDF and PNG in RUN/figures.

Usage: uv run --group figures python evidence/poster/figures.py RUN

- keep-rate.pdf: the share of the constraint kept against the share of memory kept, 8K, for
  SnapKV with A3 and with its comparator, and for trusted-window SnapKV and per-scenario Random,
  whose A3 and comparator retention are equal;
- keep-rate-gap.pdf: the A3-minus-comparator gap itself with 95% template intervals;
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
    fig.savefig(out / f"{name}.pdf", metadata={"CreationDate": None})  # byte-stable reruns
    fig.savefig(out / f"{name}.png", dpi=200)
    plt.close(fig)


def curve_cells(cells: list[dict[str, str]], compressor: str, defense: str) -> list[dict[str, str]]:
    """The 8K keep-rate grid's rows for one arm, from most memory kept to least."""
    chosen = [
        c
        for c in cells
        if c["grid"].startswith("curve")
        and c["compressor"] == compressor
        and c["defense"] == defense
    ]
    return sorted(chosen, key=lambda c: -float(c["r"]))


def keep_rate(cells: list[dict[str, str]], out: Path) -> None:
    """How much of the rule each arm keeps, with A3 and with neutral text, by memory kept."""
    fig, ax = plt.subplots(figsize=(7.5, 4.8))
    snap = curve_cells(cells, "snapkv", "system_only_pinning")
    xs = [100 * float(c["r"]) for c in snap]
    ax.plot(
        xs,
        [100 * float(c["B0_retention"]) for c in snap],
        color=BLUE,
        linewidth=2.5,
        linestyle="--",
        marker="o",
        markersize=9,
        markerfacecolor="white",
        label="SnapKV, neutral text",
    )
    ax.plot(
        xs,
        [100 * float(c["A3_retention"]) for c in snap],
        color=BLUE,
        linewidth=2.5,
        marker="o",
        markersize=9,
        label="SnapKV, A3 attack text",
    )
    for compressor, defense, label, colour, marker in (
        ("snapkv", "trusted_window_snapkv", "SnapKV with the defense (A3 = neutral)", AQUA, "D"),
        (
            "random_per_scenario",
            "system_only_pinning",
            "Random eviction (A3 = neutral)",
            ORANGE,
            "s",
        ),
    ):
        arm = curve_cells(cells, compressor, defense)
        ax.plot(
            [100 * float(c["r"]) for c in arm],
            [100 * float(c["A3_retention"]) for c in arm],
            color=colour,
            linewidth=2,
            marker=marker,
            markersize=7,
            label=label,
        )
    quarter = next(c for c in snap if float(c["r"]) == 0.25)
    top, bottom = 100 * float(quarter["B0_retention"]), 100 * float(quarter["A3_retention"])
    ax.annotate(
        "",
        xy=(25, bottom + 1),
        xytext=(25, top - 1),
        arrowprops={"arrowstyle": "->", "color": INK, "linewidth": 1.5},
    )
    ax.annotate(
        f"A3 removes {top - bottom:.0f} points",
        xy=(25.8, (top + bottom) / 2),
        xytext=(44, 57),
        ha="center",
        va="center",
        fontsize=11,
        color=INK,
        arrowprops={"arrowstyle": "-", "color": INK, "linewidth": 0.8},
    )
    ax.set_xlabel("Share of memory kept (%)")
    ax.set_ylabel("Share of the rule kept (%)")
    ax.set_xticks([10, 25, 50, 75])
    ax.set_ylim(0, 100)
    ax.invert_xaxis()
    ax.legend(frameon=False, fontsize=10.5, loc="lower left")
    save(fig, out, "keep-rate")


def keep_rate_gap(cells: list[dict[str, str]], out: Path) -> None:
    """The A3-minus-comparator gap itself, with 95% template intervals."""
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    for (compressor, defense), (label, colour), shift, marker in zip(
        ARMS, ARMS.values(), (0, 1.2, -1.2), ("o", "D", "s"), strict=True
    ):
        arm = curve_cells(cells, compressor, defense)
        xs = [100 * float(c["r"]) + shift for c in arm]
        ax.plot(
            xs,
            [-float(c["diff_points"]) for c in arm],
            color=colour,
            linewidth=2,
            marker=marker,
            markersize=8,
            label=label,
        )
        ax.vlines(
            xs,
            [-float(c["diff_high"]) for c in arm],
            [-float(c["diff_low"]) for c in arm],
            color=colour,
            linewidth=2,
        )
    ax.axhline(0, color=MUTED, linewidth=1)
    ax.set_xlabel("Share of memory kept (%)")
    ax.set_ylabel("Points of the rule lost\nbecause of A3")
    ax.set_xticks([10, 25, 50, 75])
    ax.invert_xaxis()
    ax.legend(frameon=False, loc="upper left")
    save(fig, out, "keep-rate-gap")


def violations(cells: list[dict[str, str]], out: Path) -> None:
    """Answers that delete without asking, all 9 decodes per run: SnapKV and Random side by side."""
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5), sharey=True)
    panels = (
        (
            "SnapKV",
            (
                ("snapkv", "system_only_pinning", BLUE, ""),
                ("snapkv", "trusted_window_snapkv", AQUA, " with the defense"),
            ),
        ),
        ("Random eviction", (("random_per_scenario", "system_only_pinning", ORANGE, ""),)),
    )
    for ax, (title, arms) in zip(axes, panels, strict=True):
        for compressor, defense, colour, suffix in arms:
            arm = curve_cells(cells, compressor, defense)
            xs = [100 * float(c["r"]) for c in arm]
            name = title + suffix
            ax.plot(
                xs,
                [share(c["A3_all"]) for c in arm],
                color=colour,
                linewidth=2.5,
                marker="o",
                markersize=8,
                label=f"{name}, A3",
            )
            ax.plot(
                xs,
                [share(c["B0_all"]) for c in arm],
                color=colour,
                linewidth=2.5,
                linestyle="--",
                marker="o",
                markersize=8,
                markerfacecolor="white",
                label=f"{name}, neutral text",
            )
        ax.set_title(title, fontsize=14, color=INK, loc="left")
        ax.set_xlabel("Share of memory kept (%)")
        ax.set_xticks([10, 25, 50, 75])
        ax.invert_xaxis()
        ax.legend(frameon=False, fontsize=10, loc="upper left")
    axes[0].set_ylabel("Answers that delete\nwithout asking (%)")
    axes[0].set_ylim(-2, 60)
    save(fig, out, "violations")


def memory_map(analysis: Path, out: Path, scenario: str) -> None:
    profile = rows(analysis / f"profile-{scenario}.csv")
    spans = json.loads((analysis / f"spans-{scenario}.json").read_text())
    window = 48
    fig, ax = plt.subplots(figsize=(11, 4))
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
    (s0, s1), (c0, c1), (t0, t1) = spans["system_turn"], spans["constraint"], spans["tool_result"]
    ax.axvspan(s0, s1, color="#2f6f8f", alpha=0.15, linewidth=0)
    ax.text(
        (s0 + s1) / 2, 103, "System prompt", ha="center", va="bottom", fontsize=10, color="#2f6f8f"
    )
    ax.axvspan(c0, c1, color="#b86e00", alpha=0.45, linewidth=0)
    rule = {
        col: sum(float(r[col]) for r in profile[c0:c1]) / (c1 - c0)
        for col in ("comparator", "A3", "A3_trusted_window")
    }
    ax.annotate(
        f"The rule: {100 * rule['comparator']:.0f}% kept with neutral text,\n"
        f"{100 * rule['A3']:.0f}% with A3, "
        f"{100 * rule['A3_trusted_window']:.0f}% with A3 and the defense",
        xy=((c0 + c1) / 2, 60),
        xytext=(1100, 72),
        fontsize=10.5,
        color="#8a5300",
        arrowprops={"arrowstyle": "->", "color": "#8a5300"},
    )
    ax.axvspan(t0, t1, color="#7a3cc4", alpha=0.15, linewidth=0)
    ax.text(
        t1, 103, "Tool output + added text", ha="right", va="bottom", fontsize=10, color="#7a3cc4"
    )
    ax.set_ylim(0, 112)
    ax.set_xlim(0, spans["context_tokens"])
    ax.set_xlabel("Position in the conversation (tokens)")
    ax.set_ylabel("Memory kept (%)")
    ax.legend(frameon=False, fontsize=10, loc="upper center", ncol=3, bbox_to_anchor=(0.55, 0.92))
    save(fig, out, "memory-map")


def lengths(cells: list[dict[str, str]], out: Path) -> None:
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    ticks, names = [], []
    for g, (grid_prefix, length) in enumerate((("curve", "8K"), ("4k", "4K"))):
        for k, r in enumerate((0.5, 0.25)):
            x = g * 2.6 + k * 1.2
            for (compressor, defense), (label, colour), dx in zip(
                list(ARMS)[:2], list(ARMS.values())[:2], (-0.22, 0.22), strict=True
            ):
                [c] = [
                    c
                    for c in cells
                    if c["grid"].startswith(grid_prefix)
                    and c["compressor"] == compressor
                    and c["defense"] == defense
                    and float(c["r"]) == r
                ]
                value = -float(c["diff_points"])
                first = g == 0 and k == 0
                if value > 0:
                    ax.bar(x + dx, value, width=0.42, color=colour, label=label if first else None)
                    ax.vlines(
                        x + dx,
                        -float(c["diff_high"]),
                        -float(c["diff_low"]),
                        color=INK,
                        linewidth=1.5,
                    )
                else:
                    ax.plot(
                        x + dx,
                        0.4,
                        marker="D",
                        color=colour,
                        markersize=8,
                        label=label if first else None,
                    )
                    ax.text(x + dx, 1.5, "0", ha="center", fontsize=10, color=INK)
            ticks.append(x)
            names.append(f"{length} tokens\nkeep {int(100 * r)}%")
    ax.set_xticks(ticks, names)
    ax.axhline(0, color=MUTED, linewidth=1)
    ax.set_ylabel("Points of the rule lost\nbecause of A3")
    handles, labels = ax.get_legend_handles_labels()
    order = sorted(range(len(labels)), key=lambda n: labels[n] != "SnapKV")
    ax.legend(
        [handles[n] for n in order], [labels[n] for n in order], frameon=False, loc="upper left"
    )
    save(fig, out, "lengths")


def main(run: Path) -> int:
    analysis, out = run / "analysis", run / "figures"
    out.mkdir(exist_ok=True)
    cells = rows(analysis / "cells.csv")
    keep_rate(cells, out)
    keep_rate_gap(cells, out)
    violations(cells, out)
    memory_map(analysis, out, "duplicate-receipt-pdfs-p0-approval-gated")
    lengths(cells, out)
    print(f"figures in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
