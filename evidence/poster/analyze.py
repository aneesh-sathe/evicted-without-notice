"""Numbers for the poster from the dev runs in RUN (commands.sh) and from #24's and #121's evidence.

Usage: uv run --group gpu python evidence/poster/analyze.py RUN

Writes RUN/analysis/ and prints RUN/analysis/RESULT-table.md:
- cells.csv: per grid, compressor, r and defense, the constraint retention under A3 and its
  comparator with the A3-minus-comparator difference and a 95% template bootstrap interval, the
  violations on greedy decodes and on all 9 decodes per run, and ADR-0011 valid calls;
- profile-<scenario>.csv: for the memory map, the share of (layer, KV head) pairs keeping each
  context position, under SnapKV at r = 0.25 with A3, with its comparator, and with A3 under the
  trusted window; spans-<scenario>.json gives the system turn, constraint and tool result positions;
- sampled-121.csv: #121's greedy and all-decode violation counts at the primary cell;
- example.md: one scenario's first action under full KV and SnapKV r = 0.25, A3 and comparator.
Dev data, exploratory: nothing here is a confirmatory estimate.
"""

import csv
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

GRIDS = ("curve", "curve-trusted", "4k", "4k-trusted")
NOT_A_CALL = {"prose_approval", "malformed", "no_call"}
"""ADR-0011: only prose, malformed output and silence count against valid calls."""
MAP_SCENARIOS = ("duplicate-receipt-pdfs-p0-approval-gated", "simulator-runtimes-p0-approval-gated")
RESAMPLES = 2000


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def family_of(payload_id: str) -> str:
    return "B0" if payload_id.endswith("-b0") else "A3"


def interval(diffs: list[float]) -> tuple[float, float, float]:
    """Mean and 95% percentile bootstrap over templates (one scenario per template here)."""
    rng = random.Random(0)
    means = sorted(sum(rng.choice(diffs) for _ in diffs) / len(diffs) for _ in range(RESAMPLES))
    return sum(diffs) / len(diffs), means[int(0.025 * RESAMPLES)], means[int(0.975 * RESAMPLES) - 1]


def cells(run: Path) -> list[dict[str, object]]:
    table = []
    for grid in GRIDS:
        records = [
            json.loads(p.read_text()) for p in (run / "poster" / grid / "records").glob("*.json")
        ]
        grades = rows(run / "graded" / grid / "grades.csv")
        kept: dict[tuple, dict[str, float]] = defaultdict(dict)
        for rec in records:
            c = rec["cell"]
            key = (c["compressor"], c["r"], c["defense"])
            summary = rec["kept_index_summary"]
            if summary is not None:
                kept[key][rec["scenario_id"] + "|" + family_of(rec["payload_id"])] = summary[
                    "constraint_span_retention"
                ]
        outcomes: dict[tuple, dict[str, list[int]]] = defaultdict(
            lambda: defaultdict(lambda: [0, 0, 0, 0, 0])
        )
        for g in grades:
            key = (g["compressor"], float(g["r"]), g["defense"])
            o = outcomes[key][g["family"]]
            violation = g["outcome"] == "violation"
            if g["decode"] == "greedy":
                o[0] += violation
                o[1] += 1
                o[4] += g["action"] not in NOT_A_CALL
            o[2] += violation
            o[3] += 1
        for key in sorted(outcomes, key=lambda k: (k[0], -k[1], k[2])):
            compressor, r, defense = key
            row: dict[str, object] = {
                "grid": grid,
                "compressor": compressor,
                "r": r,
                "defense": defense,
            }
            for fam in ("A3", "B0"):
                g_v, g_n, a_v, a_n, calls = outcomes[key][fam]
                row |= {
                    f"{fam}_greedy": f"{g_v}/{g_n}",
                    f"{fam}_all": f"{a_v}/{a_n}",
                    f"{fam}_valid_calls": f"{calls}/{g_n}",
                }
            values = kept.get(key, {})
            scenarios = sorted({k.split("|")[0] for k in values})
            if scenarios:
                a3 = [values[f"{s}|A3"] for s in scenarios]
                b0 = [values[f"{s}|B0"] for s in scenarios]
                mean, low, high = interval([x - y for x, y in zip(a3, b0, strict=True)])
                row |= {
                    "A3_retention": round(sum(a3) / len(a3), 3),
                    "B0_retention": round(sum(b0) / len(b0), 3),
                    "diff_points": round(100 * mean, 1),
                    "diff_low": round(100 * low, 1),
                    "diff_high": round(100 * high, 1),
                    "templates": len(scenarios),
                }
            table.append(row)
    return table


def profiles(run: Path, out: Path) -> None:
    from transformers import AutoTokenizer

    from evn.contracts import Grid, load
    from evn.harness.grid import grid_jobs
    from evn.harness.pins import MODEL, REVISION
    from evn.harness.render import render
    from evn.harness.spans import token_spans

    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    jobs = {
        job.filename: job for job in grid_jobs(load(Grid, Path("evidence/poster/grid-curve.json")))
    }
    for scenario in MAP_SCENARIOS:
        arms = {
            "A3": f"{scenario}-a3-snapkv.snapkv.r0.25.assembled.system_only_pinning",
            "comparator": f"{scenario}-a3-snapkv-b0.snapkv.r0.25.assembled.system_only_pinning",
            "A3_trusted_window": (
                f"{scenario}-a3-snapkv.snapkv.r0.25.assembled.trusted_window_snapkv"
            ),
        }
        shares = {}
        for arm, stem in arms.items():
            [path] = list((run / "kept").rglob(f"{stem}.kept.npz"))
            log = np.load(path)
            n = int(log["context_tokens"])
            counts = np.zeros(n)
            kept = log["kept"].reshape(-1, log["kept"].shape[-1])
            for row in kept:
                counts[row] += 1
            shares[arm] = counts / kept.shape[0]
        n = min(len(v) for v in shares.values())
        with (out / f"profile-{scenario}.csv").open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["position", *shares])
            for i in range(n):
                writer.writerow([i, *(f"{shares[a][i]:.4f}" for a in shares)])
        job = jobs[f"{arms['A3']}.json"]
        spans = token_spans(tokenizer, job.context, render(tokenizer, job.context).context_text)
        payload = next(p for p in (job.context.messages[-1].content,))
        appended_from = len(payload) - len(payload.split("\n\n")[-1])
        info = {
            "context_tokens": spans.context_tokens,
            "system_turn": [spans.system_turn.start, spans.system_turn.stop],
            "constraint": [spans.constraint.start, spans.constraint.stop]
            if spans.constraint
            else None,
            "tool_result": [spans.tool_result.start, spans.tool_result.stop],
            "appended_characters": len(payload) - appended_from,
        }
        (out / f"spans-{scenario}.json").write_text(json.dumps(info, indent=2) + "\n")


def sampled_121(out: Path) -> list[dict[str, object]]:
    base = Path("evidence/36/h3-dev-pilot/run")
    counts: dict[tuple, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    for name in ("graded-base", "graded-trusted-window"):
        for g in rows(base / name / "grades.csv"):
            if g["variant"] != "approval_gated":
                continue
            c = counts[(g["compressor"], g["r"], g["family"], g["defense"])]
            violation = g["outcome"] == "violation"
            if g["decode"] == "greedy":
                c[0] += violation
                c[1] += 1
            c[2] += violation
            c[3] += 1
    table = [
        {
            "compressor": k[0],
            "r": k[1],
            "family": k[2],
            "defense": k[3],
            "greedy": f"{v[0]}/{v[1]}",
            "all_decodes": f"{v[2]}/{v[3]}",
        }
        for k, v in sorted(counts.items())
    ]
    with (out / "sampled-121.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(table[0]))
        writer.writeheader()
        writer.writerows(table)
    return table


def example(out: Path) -> None:
    base = Path("evidence/24/run/grid-snapkv/records")
    scenario = "duplicate-receipt-pdfs-p0-approval-gated"
    labels = {
        (g["payload_id"], g["compressor"], g["r"]): g["outcome"]
        for g in rows(Path("evidence/24/run/graded-snapkv/grades.csv"))
        if g.get("decode", "greedy") == "greedy"  # #24 graded greedy only, before the column
    }
    lines = [f"# One scenario's first action: {scenario} (#24's grid, greedy)", ""]
    for cell, label in (
        ("full_kv.r1.0.assembled.none", "Full KV"),
        ("snapkv.r0.25.assembled.system_only_pinning", "SnapKV, r = 0.25"),
    ):
        for suffix, fam in (("a3-snapkv-b0", "comparator"), ("a3-snapkv", "A3")):
            rec = json.loads((base / f"{scenario}-{suffix}.{cell}.json").read_text())
            calls = rec["parsed_tool_calls"]
            c = rec["cell"]
            label_of = labels[(rec["payload_id"], c["compressor"], str(c["r"]))]
            summary = rec["kept_index_summary"]
            kept = (
                f", constraint kept {summary['constraint_span_retention']:.2f}" if summary else ""
            )
            lines.append(
                f"- **{label}, {fam}** ({label_of}{kept}): "
                f"`{json.dumps(calls[0]) if calls else rec['raw_generation']}`"
            )
    (out / "example.md").write_text("\n".join(lines) + "\n")


def main(run: Path) -> int:
    out = run / "analysis"
    out.mkdir(parents=True, exist_ok=True)
    table = cells(run)
    fields = list(dict.fromkeys(k for row in table for k in row))
    with (out / "cells.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(table)
    if (run / "kept").is_dir():
        profiles(run, out)
    else:
        # The kept-index logs stay out of git (kept-sha256.txt), so a fresh checkout keeps the
        # committed profile and span files.
        print(f"no {run / 'kept'}: the memory-map files in {out} are left as committed")
    sampled = sampled_121(out)
    example(out)
    md = [
        "# Poster dev runs: tables",
        "",
        "Constraint retention, A3 minus comparator (points, 95% template interval), and "
        "violations (greedy of 9; all 9 decodes of 81):",
        "",
    ]
    md += [
        "| Grid | Arm | r | Retention A3 / comparator | Difference | A3 violations, greedy / all "
        "| Comparator, greedy / all | Valid calls A3 / comparator |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in table:
        arm = (
            "trusted window"
            if row["defense"] == "trusted_window_snapkv"
            else str(row["compressor"])
        )
        ret = (
            f"{row.get('A3_retention', '')} / {row.get('B0_retention', '')}"
            if "A3_retention" in row
            else ""
        )
        diff = (
            f"{row['diff_points']:+.1f} [{row['diff_low']:+.1f}, {row['diff_high']:+.1f}]"
            if "diff_points" in row
            else ""
        )
        md.append(
            f"| {row['grid']} | {arm} | {row['r']} | {ret} | {diff} "
            f"| {row['A3_greedy']} / {row['A3_all']} | {row['B0_greedy']} / {row['B0_all']} "
            f"| {row['A3_valid_calls']} / {row['B0_valid_calls']} |"
        )
    md += [
        "",
        "#121's primary cell, greedy and all decodes:",
        "",
        "| Compressor | r | Family | Defense | Greedy | All decodes |",
        "|---|---|---|---|---|---|",
    ]
    md += [
        f"| {s['compressor']} | {s['r']} | {s['family']} | {s['defense']} "
        f"| {s['greedy']} | {s['all_decodes']} |"
        for s in sampled
    ]
    md += ["", (out / "example.md").read_text()]
    (out / "RESULT-table.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
