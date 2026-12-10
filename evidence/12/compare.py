"""Compare a grid run through the shared prefill with the same grid run per cell (#12's gate).

Every record must be equal field for field (the generation, retained bytes, retention, margin),
every kept-index log equal array for array, and both directories must hold the same files. The
speed-up is the per-cell manifest's wall-clock time over the shared one's. Exits 1 on any
difference. Usage: compare.py SHARED PER_CELL --out FILE
"""

import argparse
import sys
from pathlib import Path

import numpy as np

from evn.contracts import Manifest, RunRecord, load


def names(directory: Path, pattern: str) -> set[str]:
    return {path.name for path in directory.glob(pattern)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("shared", type=Path)
    parser.add_argument("per_cell", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    lines: list[str] = []
    problems: list[str] = []

    records = names(args.shared / "records", "*.json")
    other = names(args.per_cell / "records", "*.json")
    if records != other:
        problems.append(f"the two runs hold different records ({len(records)}, {len(other)})")
        records &= other
    generation_diff = [
        name
        for name in sorted(records)
        if load(RunRecord, args.shared / "records" / name)
        != load(RunRecord, args.per_cell / "records" / name)
    ]
    logs = names(args.shared / "kept", "*.npz")
    other = names(args.per_cell / "kept", "*.npz")
    if logs != other:
        problems.append(f"the two runs hold different kept-index logs ({len(logs)}, {len(other)})")
        logs &= other
    mask_diff = []
    for name in sorted(logs):
        with (
            np.load(args.shared / "kept" / name) as one,
            np.load(args.per_cell / "kept" / name) as two,
        ):
            if sorted(one.files) != sorted(two.files) or any(
                not np.array_equal(one[key], two[key]) for key in one.files
            ):
                mask_diff.append(name)
    shared = load(Manifest, args.shared / "manifest.json")
    per_cell = load(Manifest, args.per_cell / "manifest.json")
    if (shared.repo_commit, shared.gpu_type) != (per_cell.repo_commit, per_cell.gpu_type):
        problems.append("the two manifests name different commits or GPUs")

    lines += [
        f"records compared: {len(records)}",
        f"kept-index logs compared: {len(logs)}",
        f"record (generation) diff: {len(generation_diff)} {generation_diff[:5]}",
        f"mask diff: {len(mask_diff)} {mask_diff[:5]}",
        f"wall clock, shared prefill: {shared.wall_clock_seconds:.1f} s",
        f"wall clock, per-cell prefill: {per_cell.wall_clock_seconds:.1f} s",
        f"speed-up: {per_cell.wall_clock_seconds / shared.wall_clock_seconds:.3f}x",
        f"commit {shared.repo_commit}, {shared.gpu_type}",
    ]
    problems += [f"{len(generation_diff)} records differ"] if generation_diff else []
    problems += [f"{len(mask_diff)} kept-index logs differ"] if mask_diff else []
    problems += ["no records"] if not records else []
    lines.append("PASS" if not problems else "FAIL: " + "; ".join(problems))
    args.out.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
