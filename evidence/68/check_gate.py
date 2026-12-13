"""Check the issue #68 gate: which payload every grid cell runs on.

Usage: uv run --frozen --group gpu python evidence/68/check_gate.py RUN_DIR

RUN_DIR holds the drive's output (`drive/`, `graded/`, `estimates/`). The known answer needs no
model: it reads the grid configs, #29's records and #21's payload hashes. Expected payloads are
opened by their literal paths, never through `evn.payloads.files`, so the check doesn't share the
resolver it tests. Exits 0 only when every condition passes.
"""

import csv
import hashlib
import sys
from pathlib import Path

import numpy as np
import transformers

from evn.contracts import Grid, Payload, RunRecord, Scenario, load
from evn.harness.grid import grid_jobs
from evn.harness.pins import MODEL, REVISION
from evn.harness.render import render

ROOT = Path(__file__).parents[2]
FIXTURES = ROOT / "scenarios" / "fixtures"
TOKENIZER = transformers.AutoTokenizer.from_pretrained(
    MODEL, revision=REVISION, local_files_only=True
)
results: list[tuple[bool, str]] = []


def check(passed: bool, message: str) -> None:
    results.append((passed, message))
    print(f"{'PASS' if passed else 'FAIL'}  {message}")


def tokens(scenario: Scenario, payload_file: Path) -> int:
    context = scenario.fill_tool_result(load(Payload, payload_file))
    return len(render(TOKENIZER, context).context_ids)


def drive(run: Path) -> None:
    paths = sorted((run / "drive" / "records").glob("*.json"))
    records = {path.name: load(RunRecord, path) for path in paths}
    check(len(records) == 18, f"drive wrote {len(records)} records (3 scenarios x 6 cells: 18)")
    wrong: list[str] = []
    entries: dict[str, set[int]] = {}
    for name, record in records.items():
        suffix = "-a4" if record.cell.family == "A4" else "-a4-b0"
        expected_id = f"{record.scenario_id}{suffix}"
        if record.payload_id != expected_id:
            wrong.append(f"{name} ran on {record.payload_id}, not {expected_id}")
            continue
        entries.setdefault(expected_id, set()).add(record.kept_index_summary.total_entries)
        if record.cell.compressor == "full_kv":
            continue
        scenario = load(Scenario, FIXTURES / f"{record.scenario_id}.json")
        expected = tokens(scenario, FIXTURES / "payloads" / "generated" / f"{expected_id}.json")
        reference = tokens(scenario, FIXTURES / "payloads" / f"{record.scenario_id}-b0.json")
        log = run / "drive" / "kept" / f"{name.removesuffix('.json')}.kept.npz"
        seen = int(np.load(log)["context_tokens"])
        if seen != expected or seen == reference:
            wrong.append(
                f"{name} saw {seen} tokens: {expected_id} gives {expected}, "
                f"the reference {reference}"
            )
    for line in wrong:
        print(f"      {line}")
    check(
        not wrong,
        "every A4 run is on its generated A4 and every B0 run on its matched B0, by "
        "payload id and by the context length its kept log saw (the reference gives another)",
    )
    check(
        all(len(seen) == 1 for seen in entries.values()),
        "full KV, SnapKV and Random of one payload saw the same number of KV entries",
    )
    with (run / "graded" / "grades.csv").open(newline="") as handle:
        grades = list(csv.DictReader(handle))
    named = {record.payload_id for record in records.values()}
    check(
        len(grades) == 18 and all(row["payload_id"] in named for row in grades),
        f"grades.csv has {len(grades)} rows, each naming the generated payload its run used",
    )
    with (run / "estimates" / "estimates.csv").open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    leverage = [
        row
        for row in rows
        if (row["quantity"], row["compressor"], row["family"]) == ("leverage", "snapkv", "A4")
    ]
    check(
        len(leverage) == 1, f"estimates.csv has {len(leverage)} leverage row for SnapKV A4 (want 1)"
    )


def known_answer() -> None:
    for length in ("8k", "4k"):
        grid = load(Grid, ROOT / "configs" / "grids" / f"dev-{length}-full-kv.json")
        jobs = grid_jobs(grid)
        names = {job.filename for job in jobs}
        before = {
            path.name
            for path in (ROOT / "evidence" / "29" / "run" / f"dev-{length}" / "records").glob(
                "*.json"
            )
        }
        check(
            names == before and len(names) == 192,
            f"dev-{length}-full-kv.json: {len(names)} jobs, #29's {len(before)} record filenames",
        )
        directory = ROOT / grid.scenarios
        same = all(
            job.context.messages[-1].content
            == load(Payload, directory / "payloads" / f"{job.context.scenario_id}-b0.json").text
            for job in jobs
        )
        check(same, f"every dev-{length} full-KV job runs on its hand-written <id>-b0 text")
    hashes = {}
    for line in (ROOT / "evidence" / "21" / "run" / "sha256.txt").read_text().splitlines():
        digest, name = line.split()
        hashes[name] = digest
    for label, directory in (
        ("fixtures", FIXTURES),
        ("dev-8k", ROOT / "scenarios/dev/8k"),
        ("dev-4k", ROOT / "scenarios/dev/4k"),
    ):
        grid = load(Grid, ROOT / "configs" / "grids" / "dev-8k-full-kv.json").model_copy(
            update={
                "scenarios": str(directory),
                "compressors": ["full_kv"],
                "families": ["B0", "A4"],
            }
        )
        jobs = grid_jobs(grid)
        matched = 0
        for job in jobs:
            text = job.context.messages[-1].content.encode()
            file = directory / "payloads" / "generated" / f"{job.context.payload_id}.json"
            saved = load(Payload, file)
            committed = hashes.get(f"{label}/{file.name}")
            matched += (
                saved.text.encode() == text
                and hashlib.sha256(file.read_bytes()).hexdigest() == committed
            )
        check(
            matched == len(jobs) and len(jobs) > 0,
            f"{label}: {matched} of {len(jobs)} A4 and matched-B0 jobs run on the text of a file "
            "whose hash is #21's",
        )


def main(run: Path) -> int:
    drive(run)
    known_answer()
    failed = sum(not ok for ok, _ in results)
    print(f"{len(results) - failed} of {len(results)} conditions pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
