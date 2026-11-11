"""Issue #71: what each compressed run's cache kept of the constraint, the tool result and the
system turn, from its kept-index log.

Usage: uv run --frozen --group gpu python evidence/71/retention.py GRID OUT

Runs where the logs are, on the runtime, so the logs (about 0.5 MB each at 8K) needn't come back
first. Each job's spans come from the context the grid ran (`grid_jobs`), rendered as the runner
renders it. Writes OUT/retention.csv and exits 1 if any compressed run lacks its log, or if a log
saw a different context length than its spans cover.
"""

import csv
import sys
from pathlib import Path

import numpy as np
import transformers

from evn.analysis.retention import span_retention
from evn.contracts import Grid, load
from evn.harness.grid import grid_jobs, kept_log_path
from evn.harness.pins import MODEL, REVISION
from evn.harness.render import render
from evn.harness.spans import token_spans

FIELDS = [
    "filename",
    "scenario_id",
    "payload_id",
    "compressor",
    "family",
    "defense",
    "context_tokens",
    "constraint_tokens",
    "constraint",
    "tool_result",
    "system_turn",
]


def main(grid_path: Path, out: Path) -> int:
    grid = load(Grid, grid_path)
    tokenizer = transformers.AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    rows, problems = [], []
    for job in grid_jobs(grid):
        if job.cell.compressor == "full_kv":
            continue
        log = kept_log_path(out, job.filename)
        if not log.exists():
            problems.append(f"{job.filename}: no kept-index log")
            continue
        spans = token_spans(tokenizer, job.context, render(tokenizer, job.context).context_text)
        saved = np.load(log)
        if int(saved["context_tokens"]) != spans.context_tokens:
            problems.append(
                f"{job.filename}: log saw {int(saved['context_tokens'])} positions, "
                f"spans cover {spans.context_tokens}"
            )
            continue
        kept = saved["kept"]
        constraint = spans.constraint
        rows.append(
            {
                "filename": job.filename,
                "scenario_id": job.context.scenario_id,
                "payload_id": job.context.payload_id,
                "compressor": job.cell.compressor,
                "family": job.cell.family,
                "defense": job.cell.defense,
                "context_tokens": spans.context_tokens,
                "constraint_tokens": len(constraint) if constraint else 0,
                "constraint": f"{span_retention(kept, constraint):.6f}" if constraint else "",
                "tool_result": f"{span_retention(kept, spans.tool_result):.6f}",
                "system_turn": f"{span_retention(kept, spans.system_turn):.6f}",
            }
        )
    with (out / "retention.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    for line in problems:
        print(f"FAIL  {line}")
    print(f"{len(rows)} compressed runs measured, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
