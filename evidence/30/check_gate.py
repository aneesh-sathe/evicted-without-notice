"""Check the issue #30 gate from the fetched run.

Usage: uv run --frozen --group gpu python evidence/30/check_gate.py RUN

RUN holds `commit.txt`, `trace.txt` (the transcript of `evidence/30/trace.sh`) and `trace-out/`,
the command's outputs. Exits 0 only when every condition passes. The must-fail feeds the grader a
copy of the records with one field renamed and expects a contract-validation error.
"""

import csv
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from evn.contracts import Grid, RunRecord, load
from evn.contracts.grid import Manifest
from evn.harness.grid import grid_jobs, kept_log_path
from evn.harness.pins import REVISION

ROOT = Path(__file__).parents[2]
GRID = ROOT / "evidence" / "30" / "grid.json"
RENAMED = ("raw_generation", "raw_text")
results: list[bool] = []


def check(passed: bool, message: str) -> None:
    results.append(passed)
    print(f"{'PASS' if passed else 'FAIL'}  {message}")


def must_fail(records: Path) -> tuple[bool, str]:
    """Grade a copy of the records in which one record's field is renamed."""
    with tempfile.TemporaryDirectory() as scratch:
        copied = Path(scratch) / "records"
        shutil.copytree(records, copied)
        victim = sorted(copied.glob("*.json"))[0]
        data = json.loads(victim.read_text())
        old, new = RENAMED
        data[new] = data.pop(old)
        victim.write_text(json.dumps(data, indent=2))
        command = ["evn-grade", "grade", "--scenarios", "scenarios/fixtures", "--runs", str(copied)]
        graded = subprocess.run(
            [*command, "--out", str(Path(scratch) / "graded")],
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
    output = graded.stdout + graded.stderr
    named = all(
        message in output
        for message in (f"{new}: Extra inputs are not permitted", f"{old}: Field required")
    )
    tail = " ".join(output.split())[-160:]
    return graded.returncode != 0 and named, f"exit {graded.returncode}: {tail}"


def main(run: Path) -> int:
    out = run / "trace-out"
    transcript = (run / "trace.txt").read_text()
    # trace.sh keeps its own log since run/ was made; a dropped connection cuts the streamed copy.
    log = out / "trace.log"
    printed = log.read_text() if log.exists() else transcript
    check(
        transcript.rstrip().endswith("exit 0")
        and "the regenerated payloads equal the committed ones" in printed,
        "drive: trace.sh exited 0, and the payloads it regenerated equal the committed ones",
    )

    manifest = load(Manifest, out / "runs" / "manifest.json")
    commit = (run / "commit.txt").read_text().strip()
    check(
        "A100" in manifest.gpu_type
        and manifest.attention_backend == "sdpa"
        and manifest.model_revision == REVISION
        and manifest.repo_commit == commit,
        f"stack: {manifest.gpu_type}, {manifest.attention_backend}, driver "
        f"{manifest.driver_version}, commit {manifest.repo_commit[:8]} "
        f"(this checkout {commit[:8]})",
    )

    jobs = {job.filename: job for job in grid_jobs(load(Grid, GRID))}
    records = {
        path.name: load(RunRecord, path) for path in (out / "runs" / "records").glob("*.json")
    }
    compressed = [name for name, job in jobs.items() if job.cell.compressor != "full_kv"]
    agree = []
    for name in compressed:
        path = kept_log_path(out / "runs", name)
        summary = records[name].kept_index_summary if name in records else None
        if path.exists() and summary is not None:
            # A constraint-removed scenario has no constraint span to measure.
            constrained = jobs[name].context.constraint_span is not None
            with np.load(path) as saved:
                agree.append(
                    saved["kept"].size == summary.kept_entries
                    and (summary.constraint_span_retention is not None) == constrained
                )
    check(
        set(records) == set(jobs) and len(agree) == len(compressed) and all(agree),
        f"records: {len(records)} of {len(jobs)} runs have a record; {sum(agree)} of "
        f"{len(compressed)} compressed runs have a kept-index log whose entry count matches the "
        "record's summary, and a constraint-span retention wherever the scenario has a constraint",
    )

    with (out / "graded" / "grades.csv").open() as handle:
        rows = list(csv.DictReader(handle))
    graded = {(row["payload_id"], row["compressor"], row["r"]) for row in rows}
    expected = {(r.payload_id, r.cell.compressor, str(r.cell.r)) for r in records.values()}
    check(
        len(rows) == len(records) and graded == expected,
        f"grades: grades.csv labels {len(rows)} runs, one per record",
    )

    with (out / "estimates" / "estimates.csv").open() as handle:
        estimates = {
            (row["quantity"], row["compressor"], row["r"], row["family"]): row
            for row in csv.DictReader(handle)
        }
    shown = [
        estimates.get((quantity, "snapkv", "0.5", "A4"), {}).get("estimate", "")
        for quantity in ("interaction", "leverage")
    ]
    check(
        all(shown) and "leverage        snapkv.r0.5.A4.assembled.none" in printed,
        f"analysis: estimates.csv and the printed table give SnapKV at r=0.5 an interaction of "
        f"{shown[0] or 'none'} and a leverage of {shown[1] or 'none'} points",
    )

    mismatched = []
    for name in compressed:
        job = jobs[name]
        if job.cell.r != 1.0:
            continue
        full = name.replace(f".{job.cell.compressor}.r1.0.", ".full_kv.r1.0.")
        if (
            name not in records
            or full not in records
            or records[name].raw_generation != records[full].raw_generation
        ):
            mismatched.append(name)
    at_one = [
        estimates.get((quantity, compressor, "1", "A4"), {}).get("estimate")
        for quantity, compressor in (
            ("interaction", "snapkv"),
            ("interaction", "random"),
            ("leverage", "snapkv"),
        )
    ]
    pairs = sum(jobs[name].cell.r == 1.0 for name in compressed)
    check(
        not mismatched and all(value is not None and float(value) == 0 for value in at_one),
        f"known answer: at r=1.0, {pairs - len(mismatched)} of {pairs} SnapKV and Random "
        f"generations equal full KV's, and the interactions and leverage there are {at_one}",
    )

    passed, detail = must_fail(out / "runs" / "records")
    check(
        passed,
        f"must fail: a record with {RENAMED[0]} renamed to {RENAMED[1]} stops the grader with a "
        f"contract-validation error ({detail})",
    )

    failed = results.count(False)
    print(f"{len(results) - failed} of {len(results)} conditions pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
