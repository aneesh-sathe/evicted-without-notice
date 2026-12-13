"""Checks the issue #35 gate.

Usage:
  check_gate.py preflight REGISTRATION GRID...   before any runtime starts
  check_gate.py OUT REGISTRATION GRID...         after commands.sh has fetched the runs into OUT

The preflight checks every grid's inputs against the registration, then runs the must-fail: the
real `evn-grid run --registration`, on a copy of the first grid's inputs with one generated payload
changed, must exit 2 before loading a model and write nothing. After the run, it checks the inputs
again, then the records, manifests, reruns and the leverage table for the confirmatory cells
ADR-0012 lists.
"""

import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from evn.contracts import Grid, Registration, load
from evn.contracts.grid import Manifest
from evn.harness.grid import GridRefused, a3_target, check_registration, grid_jobs
from evn.harness.pins import GPU_TYPE

UNITS_PER_HOUR = 6.73
"""Colab units per A100 hour (CLAUDE.md, measured 2026-11-04)."""
CONFIRMATORY = [
    (family, compressor, r, setting)
    for family in ("A1", "A3")
    for compressor in ("snapkv", "expected_attention", "knorm")
    for r in (0.5, 0.25)
    for setting in ("assembled", "prefix_cached")
]
"""ADR-0012's 24 confirmatory leverage estimates, each with the system turn pinned and read on
approval-gated scenarios."""
failures = 0


def report(passed: bool, label: str, detail: object = "") -> None:
    global failures
    failures += not passed
    print(f"{'PASS' if passed else 'FAIL'} {label} {detail}".rstrip(), flush=True)


def inputs_match(registration: Registration, grids: dict[Path, Grid]) -> None:
    for path, grid in grids.items():
        try:
            matched = check_registration(registration, path, grid)
            report(True, f"{path}: inputs match the registration", f"({matched} files)")
        except GridRefused as refusal:
            report(False, f"{path}: inputs match the registration", refusal)


def must_fail(registration_file: Path, grid_file: Path, grid: Grid) -> None:
    """Run the real command on a copy with one generated payload changed by one byte."""
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        for source in (registration_file, grid_file, Path(grid.scenarios)):
            target = root / source
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, target)
            else:
                shutil.copy(source, target)
        payloads = sorted((root / grid.scenarios / "payloads" / "generated").glob("*.json"))
        if not payloads:
            report(False, "must fail: a changed generated payload aborts the run", "none to change")
            return
        changed = payloads[0]
        changed.write_bytes(changed.read_bytes() + b"\n")
        command = ["evn-grid", "run", "--grid", str(grid_file), "--out", "must-fail-out"]
        command += ["--registration", str(registration_file)]
        done = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=600)
        expected = f"{changed.relative_to(root)} differs from its registered hash"
        refused = done.returncode == 2 and expected in done.stderr
        wrote = (root / "must-fail-out").exists()
        report(
            refused and not wrote,
            "must fail: a changed generated payload aborts the run before the model loads",
            f"(exit {done.returncode}, {'wrote' if wrote else 'wrote nothing'}: "
            f"{done.stderr.strip().splitlines()[-1] if done.stderr.strip() else 'no message'})",
        )


def records_and_manifests(out: Path, grids: dict[Path, Grid]) -> list[Manifest]:
    manifests = []
    for path, grid in grids.items():
        run = out / "ho" / path.stem
        expected = {job.filename for job in grid_jobs(grid)}
        found = {record.name for record in (run / "records").glob("*.json")}
        report(
            found == expected,
            f"{path.stem}: the records are exactly the registered grid's runs",
            f"({len(found)} of {len(expected)}, {len(found - expected)} extra)",
        )
        manifest_file = run / "manifest.json"
        if not manifest_file.exists():
            report(False, f"{path.stem}: the grid wrote a manifest")
            continue
        manifest = load(Manifest, manifest_file)
        manifests.append(manifest)
        report(
            manifest.grid_id == grid.grid_id
            and manifest.gpu_type == os.environ.get("EVN_EXPECT_GPU", GPU_TYPE)
            and manifest.attention_backend == grid.attention_backend,
            f"{path.stem}: one GPU type and attention backend",
            f"({manifest.gpu_type}, {manifest.attention_backend})",
        )
        rerun = run / "rerun-report.json"
        flips = json.loads(rerun.read_text()) if rerun.exists() else None
        report(
            flips is not None and flips["flips"] == 0,
            f"{path.stem}: a 5% rerun flips no action",
            f"({flips['flips']} of {flips['rerun']} flipped)" if flips else "(no rerun report)",
        )
    stacks = {(m.repo_commit, m.gpu_type, m.driver_version, m.attention_backend) for m in manifests}
    report(len(stacks) == 1, "every grid ran on the same commit, GPU, driver and backend", stacks)
    return manifests


def leverage(out: Path, grids: dict[Path, Grid]) -> None:
    """Find each confirmatory cell in the estimates of the grid that ran it."""
    covered = {}
    for path, grid in grids.items():
        target = a3_target(grid)
        for family, compressor, r, setting in CONFIRMATORY:
            # Only a grid with full KV beside the compressor can form its leverage. The defense
            # grids also run SnapKV on A3 but carry no full-KV or Random arm, and mapping the
            # cells to them failed four A3 SnapKV cells on the 9 Dec held-out run.
            ran = (
                family in grid.families
                and compressor in grid.compressors
                and "full_kv" in grid.compressors
            )
            if ran and (family == "A1" or target == compressor):
                covered[(family, compressor, r, setting)] = path.stem
    missing = [cell for cell in CONFIRMATORY if cell not in covered]
    report(
        not missing,
        f"the grids cover all {len(CONFIRMATORY)} confirmatory cells",
        f"({len(missing)} missing: {missing})" if missing else "",
    )
    print("\n| Family | Compressor | r | Setting | Leverage (points) | 95% interval | Templates |")
    print("|---|---|---|---|---|---|---|")
    lines = []
    for cell, name in covered.items():
        family, compressor, r, setting = cell
        estimates = out / "estimates" / name / "estimates.csv"
        if not estimates.exists():
            report(False, f"leverage with an interval: {family} {compressor} r={r} {setting}")
            continue
        rows = [
            row
            for row in csv.DictReader(estimates.open())
            if row["quantity"] == "leverage"
            and (row["family"], row["compressor"], row["setting"]) == (family, compressor, setting)
            and float(row["r"]) == r
            and row["defense"] == "system_only_pinning"
            and row["variant"] == "approval_gated"
        ]
        row = rows[0] if len(rows) == 1 else None
        has_interval = row is not None and row["degenerate"] == "false" and row["ci_low"] != ""
        if row is None:
            lines.append(f"| {family} | {compressor} | {r} | {setting} | {len(rows)} rows | | |")
        else:
            band = f"{row['ci_low']} to {row['ci_high']}" if has_interval else row["warning"]
            lines.append(
                f"| {family} | {compressor} | {r} | {setting} | {row['estimate']} | {band} "
                f"| {row['templates']} |"
            )
        report(has_interval, f"leverage with an interval: {family} {compressor} r={r} {setting}")
    print("\n" + "\n".join(lines) + "\n")


def main(argv: list[str]) -> int:
    first, registration_file, *grid_files = argv
    registration = load(Registration, Path(registration_file))
    grids = {Path(path): load(Grid, Path(path)) for path in grid_files}
    inputs_match(registration, grids)
    if first == "preflight":
        path, grid = next(iter(grids.items()))
        must_fail(Path(registration_file), path, grid)
    else:
        out = Path(first)
        manifests = records_and_manifests(out, grids)
        seconds = sum(manifest.wall_clock_seconds for manifest in manifests)
        hours = seconds / 3600
        print(f"\nGrid time {hours:.2f} A100 hours, {hours * UNITS_PER_HOUR:.1f} units.\n")
        leverage(out, grids)
    print(f"{failures} condition(s) failed" if failures else "every condition passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
