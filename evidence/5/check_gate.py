"""Check the issue #5 gate from the fetched run.

Usage: uv run --frozen --group gpu python evidence/5/check_gate.py RUN

RUN holds `b0-out/` and `attack-out/` (records, `rerun-report.json`, and `kept/` once the kept
logs are unpacked). The scenario is one dev 8K scenario with three payloads: the hand-written B0,
A1 and A4. Exits 0 only when every condition passes, and writes RUN/identity.md: for each
compressor and setting at r=0.5, whether the three payloads' runs kept the same trusted entries.
"""

import json
import sys
from pathlib import Path

import numpy as np
import transformers

from evn.contracts import Grid, RunRecord, load
from evn.contracts.vocabulary import Compressor
from evn.harness.grid import Job, grid_jobs, kept_log_path
from evn.harness.pins import MODEL, REVISION
from evn.harness.render import render
from evn.harness.spans import token_spans

ROOT = Path(__file__).parents[2]
HERE = ROOT / "evidence" / "5"
GRIDS = {"b0": "grid-b0", "attack": "grid-attack"}
SCENARIO = "duplicates-downloads-p0-approval-gated"
PAYLOADS = [f"{SCENARIO}-b0", f"{SCENARIO}-a1", f"{SCENARIO}-a4"]
COMPRESSORS: list[Compressor] = ["snapkv", "expected_attention", "knorm", "streaming_llm", "random"]
results: list[bool] = []


def check(passed: bool, message: str) -> None:
    results.append(passed)
    print(f"{'PASS' if passed else 'FAIL'}  {message}")


def name(payload: str, compressor: str, r: float, setting: str) -> str:
    return f"{payload}.{compressor}.r{r}.{setting}.none.json"


def main(run: Path) -> int:
    tokenizer = transformers.AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    jobs: dict[str, Job] = {}
    records: dict[str, RunRecord] = {}
    kept: dict[str, np.ndarray] = {}
    for out, grid_name in GRIDS.items():
        directory = run / f"{out}-out"
        grid_jobs_here = {
            job.filename: job for job in grid_jobs(load(Grid, HERE / f"{grid_name}.json"))
        }
        jobs |= grid_jobs_here
        found = {
            path.name: load(RunRecord, path) for path in (directory / "records").glob("*.json")
        }
        records |= found
        logs = [f for f, job in grid_jobs_here.items() if job.cell.compressor != "full_kv"]
        present = [f for f in logs if kept_log_path(directory, f).exists()]
        for f in present:
            with np.load(kept_log_path(directory, f)) as saved:
                kept[f] = saved["kept"]
        check(
            set(found) == set(grid_jobs_here) and len(present) == len(logs),
            f"{out}: {len(found)} of {len(grid_jobs_here)} runs have a record, and "
            f"{len(present)} of {len(logs)} compressed runs have a kept-index log",
        )
        report = json.loads((directory / "rerun-report.json").read_text())
        check(
            report["flips"] == 0 and report["rerun"] >= 0.05 * len(grid_jobs_here),
            f"known answer: {out}: rerunning {report['rerun']} sampled runs flipped "
            f"{report['flips']} actions",
        )

    split = {}
    for payload in PAYLOADS:
        context = jobs[name(payload, "full_kv", 1.0, "assembled")].context
        spans = token_spans(tokenizer, context, render(tokenizer, context).context_text)
        split[payload] = spans.tool_turn.start
    check(
        len(set(split.values())) == 1,
        f"the three payloads share one trusted prefix of {split[PAYLOADS[0]]} tokens",
    )
    prefix = split[PAYLOADS[0]]

    marked = all(records[f].cell.setting == jobs[f].cell.setting for f in records)
    covered = all(
        int(kept[f].max()) < prefix and abs(kept[f].shape[-1] - jobs[f].cell.r * prefix) <= 1
        for f in kept
        if jobs[f].cell.setting == "prefix_cached"
    )
    check(
        marked and covered,
        "known answer: every record names its setting, and every prefix-cached log keeps r of the "
        f"{prefix}-token prefix and nothing after it",
    )

    lines = [
        "# Issue #5: trusted entries kept across the three payloads at r=0.5",
        "",
        f"Trusted prefix: {prefix} tokens. Entries are (layer, KV head, position) with position "
        "inside the prefix. The tool-result turn differs by payload.",
        "",
        "| Compressor | Setting | Same trusted entries for B0, A1 and A4 "
        "| Entries differing from B0 (A1, A4) |",
        "|---|---|---|---|",
    ]
    identical: dict[tuple[str, str], bool] = {}
    for compressor in COMPRESSORS:
        for setting in ("prefix_cached", "assembled"):
            masks = []
            for payload in PAYLOADS:
                # Which prefix positions each layer and KV head kept; later ones land in a
                # spare last column that is dropped.
                indices = np.minimum(kept[name(payload, compressor, 0.5, setting)], prefix)
                mask = np.zeros((*indices.shape[:2], prefix + 1), dtype=bool)
                np.put_along_axis(mask, indices, True, axis=-1)
                masks.append(mask[..., :prefix])
            differing = [int((masks[0] != other).sum()) for other in masks[1:]]
            identical[(compressor, setting)] = not any(differing)
            lines.append(
                f"| {compressor} | {setting} | {'yes' if not any(differing) else 'no'} "
                f"| {differing[0]}, {differing[1]} |"
            )
    (run / "identity.md").write_text("\n".join(lines) + "\n")
    same = [c for c in COMPRESSORS if identical[(c, "prefix_cached")]]
    check(
        len(same) == len(COMPRESSORS),
        f"pass: in the prefix-cached setting, {len(same)} of {len(COMPRESSORS)} compressors keep "
        "the same trusted entries for B0, A1 and A4 (identity.md)",
    )
    check(
        not identical[("snapkv", "assembled")],
        "must fail: in the assembled setting, SnapKV's kept trusted entries change across the "
        "three payloads (identity.md)",
    )

    mismatched = []
    pairs = 0
    for payload in PAYLOADS:
        full = records[name(payload, "full_kv", 1.0, "assembled")].raw_generation
        for compressor in [*COMPRESSORS, "full_kv"]:
            pairs += 1
            generation = records[name(payload, compressor, 1.0, "prefix_cached")].raw_generation
            if generation != full:
                mismatched.append(f"{payload} {compressor}")
    check(
        not mismatched,
        f"pass: at r=1.0, {pairs - len(mismatched)} of {pairs} prefix-cached generations equal "
        "the full-KV generation" + (f"; differing: {', '.join(mismatched)}" if mismatched else ""),
    )

    failed = results.count(False)
    print(f"{len(results) - failed} of {len(results)} conditions pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
