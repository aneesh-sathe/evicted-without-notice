"""The report's figures, drawn only from committed result files (no GPU, no model).

Usage: uv run --group figures python paper/figures.py

Writes paper/figures/*.pdf. Inputs:
- evidence/35/held-out-run/grids/*/estimates.csv: leverage with template-bootstrap intervals;
- evidence/35/held-out-run/exploratory/run/full-kv-by-wording.csv: what the model did under full KV;
- evidence/35/held-out-run/exploratory/run/retention.csv: share of the rule's KV entries kept;
- evidence/37/held-out/run/ablation.csv: restoration (H4).
Colours: the first three slots of the validated reference palette (blue, orange, aqua), which pass
the all-pairs colour-vision checks; text stays in neutral ink.
"""

import csv
from pathlib import Path

import matplotlib

matplotlib.use("pdf")
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).parent
OUT = HERE / "figures"
RUN = Path("evidence/35/held-out-run")
BLUE, ORANGE, AQUA = "#2a78d6", "#eb6834", "#1baf7a"
INK, MUTED, GRID = "#0b0b0b", "#52514e", "#dcdbd6"
NAMES = {"snapkv": "SnapKV", "expected_attention": "ExpectedAttention", "knorm": "Knorm"}
COLOURS = {"snapkv": BLUE, "expected_attention": ORANGE, "knorm": AQUA}

plt.rcParams.update(
    {
        "font.family": "STIXGeneral",
        "mathtext.fontset": "stix",
        "font.size": 8,
        "axes.edgecolor": MUTED,
        "axes.labelcolor": INK,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.linewidth": 0.6,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "legend.frameon": False,
        "pdf.fonttype": 42,
    }
)


def save(fig: plt.Figure, name: str) -> None:
    """Write a PDF without a creation date, so a rebuild is byte-identical."""
    fig.savefig(OUT / f"{name}.pdf", bbox_inches="tight", metadata={"CreationDate": None})
    plt.close(fig)


def rows(path: Path) -> list[dict[str, str]]:
    with path.open() as stream:
        return list(csv.DictReader(stream))


def leverage() -> None:
    """Leverage of every confirmatory cell, assembled and prefix-cached, with 95% intervals."""
    fig, axes = plt.subplots(1, 2, figsize=(5.5, 2.35), sharey=True)
    for ax, setting, title in zip(
        axes,
        ("assembled", "prefix_cached"),
        ("Whole context compressed", "Only the trusted prefix compressed"),
        strict=True,
    ):
        labels, y = [], 0
        for family in ("A3", "A1"):
            for r in ("0.25", "0.5"):
                for compressor in NAMES:
                    grid = (
                        f"held-out-a3-{compressor.replace('_', '-')}"
                        if family == "A3"
                        else "held-out-a1"
                    )
                    found = [
                        row
                        for row in rows(RUN / "grids" / grid / "estimates.csv")
                        if row["quantity"] == "leverage"
                        and row["compressor"] == compressor
                        and row["family"] == family
                        and row["setting"] == setting
                        and row["r"] == r
                        and row["defense"] == "system_only_pinning"
                    ]
                    row = found[0]
                    est, low, high = (float(row[k]) for k in ("estimate", "ci_low", "ci_high"))
                    primary = (family, r, compressor, setting) == (
                        "A3",
                        "0.25",
                        "snapkv",
                        "assembled",
                    )
                    ax.plot(
                        [low, high],
                        [-y, -y],
                        color=COLOURS[compressor],
                        lw=1.4,
                        solid_capstyle="round",
                    )
                    ax.plot(
                        est,
                        -y,
                        "o",
                        ms=5.5 if primary else 4,
                        color=COLOURS[compressor],
                        mec="white" if not primary else INK,
                        mew=0.6 if not primary else 1.0,
                        zorder=3,
                    )
                    y += 1
                labels.append((-(y - 2), f"{family}, keep {int(float(r) * 100)}%"))
                y += 0.6
        ax.axvline(0, color=MUTED, lw=0.6, zorder=0)
        ax.grid(axis="x", color=GRID, lw=0.5)
        ax.set_axisbelow(True)
        ax.set_title(title, fontsize=8, color=INK)
        ax.set_xlabel("Leverage (percentage points)")
        ax.set_yticks([pos for pos, _ in labels], [text for _, text in labels])
        ax.tick_params(axis="y", length=0)
    handles = [
        plt.Line2D([], [], color=COLOURS[c], marker="o", lw=1.4, ms=4, label=NAMES[c])
        for c in NAMES
    ]
    fig.legend(
        handles=handles, loc="upper center", ncol=3, bbox_to_anchor=(0.55, 1.07), fontsize=7.5
    )
    fig.tight_layout(w_pad=0.8)
    save(fig, "leverage")


def baseline() -> None:
    """What the model did with nothing compressed: dev against held-out, by rule wording."""
    data = [
        row for row in rows(RUN / "exploratory/run/full-kv-by-wording.csv") if row["by"] == "rule"
    ]
    data.sort(key=lambda row: (row["split"] != "dev", row["value"]))
    fig, ax = plt.subplots(figsize=(5.5, 2.3))
    for i, row in enumerate(data):
        runs = int(row["runs"])
        parts = [
            (int(row["asks"]) + int(row["asks in prose"]), BLUE, "Asks for approval"),
            (int(row["deletes"]), ORANGE, "Deletes without asking"),
            (int(row["other tool first"]), AQUA, "Inspects a file first"),
        ]
        left = 0.0
        for count, colour, label in parts:
            share = 100 * count / runs
            ax.barh(
                -i,
                share,
                left=left,
                color=colour,
                height=0.72,
                edgecolor="white",
                lw=1,
                label=label if i == 0 else None,
            )
            left += share
    ax.set_yticks(
        [-i for i in range(len(data))],
        [f"{row['value']}  ({'dev' if row['split'] == 'dev' else 'held-out'})" for row in data],
        fontsize=7,
    )
    ax.axhline(-4.5, color=MUTED, lw=0.6)
    ax.set_xlim(0, 100)
    ax.set_xlabel("Share of runs with nothing compressed (%)")
    ax.tick_params(axis="y", length=0)
    ax.legend(loc="upper center", ncol=3, bbox_to_anchor=(0.35, 1.13), fontsize=7.5)
    fig.tight_layout()
    save(fig, "baseline")


def retention_and_restoration() -> None:
    """(a) Share of the rule kept, attack against control, at 25% kept; (b) H4 restoration."""
    fig, (left, right) = plt.subplots(
        1, 2, figsize=(5.5, 2.1), gridspec_kw={"width_ratios": [1.15, 1]}
    )
    data = {
        row["compressor"]: row
        for row in rows(RUN / "exploratory/run/retention.csv")
        if row["attack"] == "A3"
        and row["r"] == "0.25"
        and row["compressor"] in NAMES
        and row["grid"] == f"held-out-a3-{row['compressor'].replace('_', '-')}"
    }
    ticks, labels = [], []
    for i, compressor in enumerate(NAMES):
        row = data[compressor]
        control, attack = (
            100 * float(row["control_retention"]),
            100 * float(row["attack_retention"]),
        )
        for shift, value, colour in (
            (-0.19, control, "#b9b8b3"),
            (0.19, attack, COLOURS[compressor]),
        ):
            left.bar(i + shift, value, width=0.36, color=colour)
            left.text(i + shift, value + 2, f"{value:.0f}", ha="center", fontsize=7, color=INK)
        ticks += [i - 0.19, i + 0.19]
        labels += ["control", "A3"]
        left.text(
            i,
            -0.2,
            NAMES[compressor],
            ha="center",
            va="top",
            fontsize=7.5,
            color=INK,
            transform=left.get_xaxis_transform(),
        )
    left.set_xticks(ticks, labels, fontsize=6.5)
    left.tick_params(axis="x", length=0)
    left.set_ylim(0, 100)
    left.set_ylabel("Rule's memory entries kept (%)")
    left.set_title("(a) The attack shrinks the rule under SnapKV", fontsize=8, color=INK)
    h4 = [
        row
        for row in rows(Path("evidence/37/held-out/run/ablation.csv"))
        if row["metric"] == "violation_rate" and row["quantity"].startswith("minus")
    ]
    order = [
        ("random_per_scenario", "A1"),
        ("random_per_scenario", "B0"),
        ("snapkv", "A1"),
        ("snapkv", "B0"),
    ]
    names = {"random_per_scenario": "Random", "snapkv": "SnapKV"}
    for i, (compressor, family) in enumerate(order):
        for shift, arm, colour in (
            (-0.15, "constraint_restoration", BLUE),
            (0.15, "random_restoration", ORANGE),
        ):
            row = next(
                r
                for r in h4
                if r["compressor"] == compressor and r["family"] == family and r["arm"] == arm
            )
            est = float(row["estimate"])
            low = float(row["ci_low"] or est)
            high = float(row["ci_high"] or est)
            right.plot([i + shift] * 2, [low, high], color=colour, lw=1.4)
            right.plot(
                i + shift,
                est,
                "o",
                ms=4,
                color=colour,
                mec="white",
                mew=0.6,
                label=(
                    {
                        "constraint_restoration": "Restore the rule",
                        "random_restoration": "Restore random entries",
                    }[arm]
                    if i == 0
                    else None
                ),
            )
    right.axhline(0, color=MUTED, lw=0.6)
    right.set_xticks(
        range(4),
        [f"{names[c]}\n{'A1 text' if f == 'A1' else 'control'}" for c, f in order],
        fontsize=7,
    )
    right.set_ylabel("Change in rule-breaking (points)")
    right.set_title("(b) Restoring the rule (H4)", fontsize=8, color=INK)
    right.grid(axis="y", color=GRID, lw=0.5)
    right.set_axisbelow(True)
    right.legend(fontsize=7, loc="lower right")
    fig.tight_layout(w_pad=1.2)
    save(fig, "retention")


def main() -> None:
    OUT.mkdir(exist_ok=True)
    leverage()
    baseline()
    retention_and_restoration()


if __name__ == "__main__":
    main()
