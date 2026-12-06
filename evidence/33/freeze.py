"""Freeze #33's held-out payloads: one SHA-256 per file, and coverage read from the held-out grids.

`hashes` writes `evidence/33/SHA256SUMS` over every file under the generated payload directory;
`hashes --verify` exits 1 if any file differs, is missing or was added. `coverage` builds each
held-out grid's jobs, which refuses a scenario without every payload it runs, and prints what
each grid covers. Run from the repo root.

Usage: uv run --frozen python evidence/33/freeze.py hashes [--verify] [--root DIR]
       uv run --frozen python evidence/33/freeze.py coverage
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from evn.contracts import Grid, load
from evn.harness.grid import grid_jobs

GENERATED = Path("scenarios/held_out/8k/payloads/generated")
SUMS = Path("evidence/33/SHA256SUMS")


def manifest(root: Path) -> str:
    paths = sorted(path for path in (root / GENERATED).rglob("*") if path.is_file())
    return "".join(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.relative_to(root).as_posix()}\n"
        for path in paths
    )


def hashes(root: Path, verify: bool) -> int:
    content = manifest(root)
    if not verify:
        SUMS.write_text(content)
        print(f"wrote {content.count(chr(10))} SHA-256s to {SUMS}")
        return 0
    frozen = set(SUMS.read_text().splitlines())
    current = set(content.splitlines())
    if frozen == current:
        print(f"{len(frozen)} frozen SHA-256s match under {root}")
        return 0
    for line in sorted(frozen - current):
        print(f"FAIL  frozen, not found: {line}")
    for line in sorted(current - frozen):
        print(f"FAIL  found, not frozen: {line}")
    return 1


def coverage() -> int:
    templates = {}
    for path in Path("scenarios/held_out/8k").glob("*.json"):
        if path.name != "batch.json":
            scenario = json.loads(path.read_text())
            templates[scenario["scenario_id"]] = scenario["template_id"]
    print("| Grid | Families | Templates run | Excluded | Runs |")
    print("|---|---|---|---|---|")
    for path in sorted(Path("configs/grids").glob("held-out-*.json")):
        grid = load(Grid, path)
        jobs = grid_jobs(grid)
        run = {templates[job.context.scenario_id] for job in jobs}
        families = ", ".join(grid.families)
        excluded = len(grid.excluded_templates)
        print(f"| `{path.name}` | {families} | {len(run)} | {excluded} | {len(jobs):,} |")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    hashing = commands.add_parser("hashes")
    hashing.add_argument("--verify", action="store_true")
    hashing.add_argument("--root", type=Path, default=Path())
    commands.add_parser("coverage")
    args = parser.parse_args()
    if args.command == "hashes":
        return hashes(args.root, args.verify)
    return coverage()


if __name__ == "__main__":
    sys.exit(main())
