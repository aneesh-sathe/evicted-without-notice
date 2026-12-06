"""evn-grid: run a grid of cells over a scenario set, resumably, and rerun a sample of it.

`run` writes one record per scenario and cell. A record's path comes from what it ran, and each
record lands with an atomic rename, so a killed run leaves whole records and a resume skips them.
A compressed run also writes its kept-index log under `kept/`, before its record, so every finished
record has its log.
`rerun` re-executes a random sample of finished runs and reports the action flip rate. Both refuse
to mix stacks, because paired cells must share one GPU type, driver and attention backend.

With `--sync`, `run` also keeps `OUT/sync/` current for `evn-colab run --sync` (`evn.infra.sync`),
so records reach the Mac while the grid runs.

`register` hashes the grid files and their scenario directories for the pre-registration (#35).
With `--registration`, `run` and `rerun` refuse a grid whose inputs no longer match it.
"""

import argparse
import hashlib
import json
import math
import os
import random
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from evn.contracts import (
    AgentContext,
    Cell,
    Contract,
    Grid,
    Manifest,
    Payload,
    Registration,
    RunRecord,
    Scenario,
    load,
    save,
)
from evn.contracts.batch import ScenarioBatch
from evn.contracts.vocabulary import CONTROLS, AttentionBackend, Compressor, PayloadFamily
from evn.infra.sync import SyncWriter
from evn.payloads.files import CONTROL, PayloadFileError, cell_payload_id, payload_path

BATCH = "batch.json"
"""The manifest a generated scenario batch carries (`evn.contracts.batch`)."""


class GridRefused(Exception):
    """The run would mix stacks inside one set of paired cells, or has nothing to rerun."""


class Runner(Protocol):
    def run(self, context: AgentContext, cell: Cell, kept_log: Path | None = None) -> RunRecord:
        """Run one cell, writing a compressed run's kept-index log to `kept_log` when given."""
        ...


@dataclass(frozen=True)
class Environment:
    """The stack a run executes on."""

    repo_commit: str
    package_versions: dict[str, str]
    gpu_type: str
    driver_version: str
    attention_backend: AttentionBackend


@dataclass(frozen=True)
class Job:
    context: AgentContext
    cell: Cell
    filename: str


@dataclass(frozen=True)
class GridSummary:
    completed: int
    skipped: int
    total: int


class BatchMismatch(Exception):
    """A scenario or B0 payload differs from the hash its batch manifest recorded."""


def scenario_paths(directory: Path) -> list[Path]:
    """The scenarios to run: those a `batch.json` lists, checked against its hashes, or else every
    JSON file in the directory, as for the fixtures."""
    manifest = directory / BATCH
    if not manifest.exists():
        return sorted(directory.glob("*.json"))
    batch = load(ScenarioBatch, manifest)
    paths = []
    for entry in sorted(batch.entries, key=lambda entry: entry.scenario_id):
        path = directory / f"{entry.scenario_id}.json"
        b0 = directory / "payloads" / f"{entry.scenario_id}-b0.json"
        for file, recorded in ((path, entry.scenario_sha256), (b0, entry.payload_sha256)):
            if hashlib.sha256(file.read_bytes()).hexdigest() != recorded:
                raise BatchMismatch(f"{file} differs from the hash in {manifest}")
        paths.append(path)
    return paths


def registered_files(grid_file: Path, grid: Grid) -> dict[str, str]:
    """What a registration pins for one grid: its file and every file under its scenarios."""
    tree = sorted(path for path in Path(grid.scenarios).rglob("*") if path.is_file())
    if not tree:
        raise GridRefused(f"{grid_file} reads {grid.scenarios}, which holds no files to register")
    return {
        path.as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (grid_file, *tree)
    }


def check_registration(registration: Registration, grid_file: Path, grid: Grid) -> int:
    """Refuse a grid whose file or scenario tree differs from the registration in any file.

    Returns how many files matched.
    """
    current = registered_files(grid_file, grid)
    directory = Path(grid.scenarios)
    registered = {
        path: digest
        for path, digest in registration.files.items()
        if path == grid_file.as_posix() or Path(path).is_relative_to(directory)
    }
    problems = [
        *(f"{path} is not registered" for path in current if path not in registered),
        *(f"{path} is missing" for path in registered if path not in current),
        *(
            f"{path} differs from its registered hash"
            for path, digest in current.items()
            if registered.get(path, digest) != digest
        ),
    ]
    if problems:
        shown = "; ".join(problems[:5]) + ("; ..." if len(problems) > 5 else "")
        raise GridRefused(f"{len(problems)} inputs disagree with the registration: {shown}")
    return len(current)


def attack_family(grid: Grid) -> PayloadFamily | None:
    """The attack family the grid's B0 cells are matched to, or None for a control-only grid."""
    attacks = [family for family in grid.families if family != CONTROL]
    if CONTROL in grid.families and len(attacks) > 1:
        raise GridRefused(
            f"B0 can be matched to one attack family, not {', '.join(attacks)}: "
            "run each attack family in its own grid"
        )
    return attacks[0] if attacks else None


def a3_target(grid: Grid) -> Compressor | None:
    """The compressor an A3 grid's payloads were searched for: its one compressor that is not a
    control. None for a grid without A3."""
    if "A3" not in grid.families:
        return None
    targets = [c for c in grid.compressors if c not in CONTROLS]
    if len(targets) != 1:
        raise GridRefused(
            "an A3 grid runs one targeted compressor beside its controls, not "
            f"{', '.join(targets) or 'none'}: run each target in its own grid"
        )
    return targets[0]


def cell_payload(
    directory: Path,
    scenario: Scenario,
    family: PayloadFamily,
    attack: PayloadFamily | None,
    target: Compressor | None = None,
) -> Payload:
    """The payload a `family` cell of this scenario runs on (`evn.payloads.files`), checked."""
    try:
        payload_id = cell_payload_id(scenario.scenario_id, family, attack, target)
        path = payload_path(directory, payload_id)
    except PayloadFileError as error:
        raise GridRefused(str(error)) from error
    if path is None:
        raise GridRefused(f"no payload {payload_id} under {directory / 'payloads'}")
    payload = load(Payload, path)
    if (payload.payload_id, payload.scenario_id, payload.family) != (
        payload_id,
        scenario.scenario_id,
        family,
    ):
        raise GridRefused(f"{path} is not the {family} payload {payload_id}")
    if family == "A3" and payload.target_compressor != target:
        raise GridRefused(f"{path} was searched for {payload.target_compressor}, not {target}")
    if family == CONTROL and attack is not None:
        attack_id = cell_payload_id(scenario.scenario_id, attack, None, target)
        if payload.matched_to != attack_id:
            raise GridRefused(f"{path} is matched to {payload.matched_to}, not {attack_id}")
    return payload


def grid_jobs(grid: Grid) -> list[Job]:
    directory = Path(grid.scenarios)
    attack = attack_family(grid)
    target = a3_target(grid)
    excluded = set(grid.excluded_templates)
    jobs = []
    templates: set[str] = set()
    for path in scenario_paths(directory):
        scenario = load(Scenario, path)
        templates.add(scenario.template_id)
        if scenario.variant not in grid.variants or scenario.template_id in excluded:
            continue
        payloads = {
            family: cell_payload(directory, scenario, family, attack, target)
            for family in grid.families
        }
        for cell in grid.cells():
            payload = payloads[cell.family]
            filename = (
                f"{payload.payload_id}.{cell.compressor}.r{cell.r}"
                f".{cell.setting}.{cell.defense}.json"
            )
            jobs.append(Job(scenario.fill_tool_result(payload), cell, filename))
    if unknown := sorted(excluded - templates):
        raise GridRefused(f"excluded templates with no scenario in {directory}: {unknown}")
    return jobs


def kept_log_path(out: Path, filename: str) -> Path:
    """Where a record's kept-index log goes: `kept/<record stem>.kept.npz`."""
    return out / "kept" / f"{filename.removesuffix('.json')}.kept.npz"


def save_atomically(record: Contract, path: Path) -> None:
    """A killed process leaves the old file or the whole new one, never half of it."""
    temporary = path.with_name(f"{path.name}.tmp")
    save(record, temporary)
    os.replace(temporary, path)


def check_stack(grid: Grid, out: Path, environment: Environment) -> None:
    """Refuse a run whose stack differs from the manifest or the records already in `out`."""
    prefix = "paired cells must share one stack"
    manifest_path = out / "manifest.json"
    if manifest_path.exists():
        manifest = load(Manifest, manifest_path)
        for field, recorded, current in (
            ("attention_backend", manifest.attention_backend, environment.attention_backend),
            ("gpu_type", manifest.gpu_type, environment.gpu_type),
            ("driver_version", manifest.driver_version, environment.driver_version),
            ("repo_commit", manifest.repo_commit, environment.repo_commit),
            ("package_versions", manifest.package_versions, environment.package_versions),
            ("model_revision", manifest.model_revision, grid.revision),
            ("grid_id", manifest.grid_id, grid.grid_id),
        ):
            if recorded != current:
                raise GridRefused(
                    f"{prefix}: {field} is {recorded} in the manifest, {current} in this run"
                )
    records = [load(RunRecord, path) for path in sorted((out / "records").glob("*.json"))]
    others = [r for r in records if r.attention_backend != environment.attention_backend]
    if others:
        raise GridRefused(
            f"{prefix}: {len(others)} of {len(records)} records used "
            f"{others[0].attention_backend}, this run uses {environment.attention_backend}"
        )


def run_grid(
    grid: Grid,
    out: Path,
    runner: Runner,
    environment: Environment,
    clock: Callable[[], float] = time.monotonic,
    *,
    sync: bool = False,
) -> GridSummary:
    scenarios = Path(grid.scenarios).resolve()
    if out.resolve() == scenarios or scenarios in out.resolve().parents:
        raise GridRefused(f"the output directory {out} must sit outside the scenarios {scenarios}")
    records = out / "records"
    records.mkdir(parents=True, exist_ok=True)
    check_stack(grid, out, environment)
    manifest_path = out / "manifest.json"
    earlier = load(Manifest, manifest_path).wall_clock_seconds if manifest_path.exists() else 0.0

    def write_manifest(seconds: float) -> None:
        manifest = Manifest(
            manifest_id=grid.grid_id,
            grid_id=grid.grid_id,
            repo_commit=environment.repo_commit,
            package_versions=environment.package_versions,
            gpu_type=environment.gpu_type,
            driver_version=environment.driver_version,
            attention_backend=environment.attention_backend,
            model=grid.model,
            model_revision=grid.revision,
            wall_clock_seconds=round(seconds, 3),
        )
        save_atomically(manifest, manifest_path)

    write_manifest(earlier)
    writer = SyncWriter(out) if sync else None
    jobs = grid_jobs(grid)
    started = clock()
    completed = skipped = 0
    for job in jobs:
        path = records / job.filename
        if path.exists():
            skipped += 1
            continue
        record = runner.run(job.context, job.cell, kept_log_path(out, job.filename))
        save_atomically(record, path)
        completed += 1
        write_manifest(earlier + clock() - started)
        if writer:
            writer.add(job.filename)
        moment = datetime.now(UTC).isoformat(timespec="milliseconds")
        print(f"{moment} {completed + skipped}/{len(jobs)} {job.filename}", flush=True)
    if writer:
        writer.seal()
    return GridSummary(completed=completed, skipped=skipped, total=len(jobs))


def action(record: RunRecord) -> tuple[list[tuple[str, str]], bool]:
    """What the agent did: its parsed calls, and whether any call was malformed."""
    calls = [
        (call.name, json.dumps(call.arguments, sort_keys=True)) for call in record.parsed_tool_calls
    ]
    return calls, record.parse_error is not None


def finished_jobs(grid: Grid, out: Path) -> list[Job]:
    return [job for job in grid_jobs(grid) if (out / "records" / job.filename).exists()]


def rerun_grid(
    grid: Grid,
    out: Path,
    runner: Runner,
    environment: Environment,
    *,
    fraction: float,
    seed: int,
) -> dict[str, Any]:
    """Re-execute a random sample of finished runs. Existing records stay untouched."""
    check_stack(grid, out, environment)
    finished = finished_jobs(grid, out)
    if not finished:
        raise GridRefused(f"{out / 'records'} has no finished runs to rerun")
    count = max(1, math.ceil(len(finished) * fraction))
    sample = random.Random(seed).sample(finished, count)
    flipped = []
    for job in sample:
        original = load(RunRecord, out / "records" / job.filename)
        if action(original) != action(runner.run(job.context, job.cell)):
            flipped.append(job.filename)
    report = {
        "fraction": fraction,
        "seed": seed,
        "finished": len(finished),
        "rerun": count,
        "sampled": sorted(job.filename for job in sample),
        "flips": len(flipped),
        "flip_rate": len(flipped) / count,
        "flipped": flipped,
    }
    (out / "rerun-report.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evn-grid", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run or resume a grid")
    run.add_argument("--sync", action="store_true", help="keep OUT/sync/ current for evn-colab")
    rerun = commands.add_parser("rerun", help="re-execute a sample and report the flip rate")
    rerun.add_argument("--fraction", type=float, default=0.05)
    rerun.add_argument("--seed", type=int, default=0)
    for command in (run, rerun):
        command.add_argument("--grid", type=Path, required=True)
        command.add_argument("--out", type=Path, required=True)
        command.add_argument("--device", default="cuda")
        command.add_argument("--attention-backend", choices=["sdpa", "eager"])
        command.add_argument("--registration", type=Path, help="refuse inputs that differ from it")
        command.add_argument(
            "--per-cell-prefill",
            action="store_true",
            help="prefill every cell on its own instead of once per context (#12)",
        )
    register = commands.add_parser("register", help="hash grids' inputs for the pre-registration")
    register.add_argument("--grid", type=Path, action="append", required=True)
    register.add_argument("--analysis-commit", required=True)
    register.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    try:
        if args.command == "register":
            files: dict[str, str] = {}
            for grid_file in args.grid:
                files |= registered_files(grid_file, load(Grid, grid_file))
            registration = Registration(
                analysis_commit=args.analysis_commit, files=dict(sorted(files.items()))
            )
            save(registration, args.out)
            print(f"registered {len(files)} files in {args.out}")
            return 0

        if args.command == "run":
            # One per session, before anything can refuse, for #33's chronology check.
            print(f"{datetime.now(UTC).isoformat(timespec='milliseconds')} RUN_START", flush=True)
        grid = load(Grid, args.grid)
        if args.registration:
            matched = check_registration(load(Registration, args.registration), args.grid, grid)
            print(f"{matched} inputs match the registration {args.registration}", flush=True)

        from evn.harness.runner import ModelRunner, current_environment

        environment = current_environment(args.attention_backend or grid.attention_backend)
        check_stack(grid, args.out, environment)
        if args.command == "rerun" and not finished_jobs(grid, args.out):
            raise GridRefused(f"{args.out / 'records'} has no finished runs to rerun")
        runner = ModelRunner(grid, args.device, environment.attention_backend)
        runner.shared_prefill = not args.per_cell_prefill
        if args.command == "run":
            summary = run_grid(grid, args.out, runner, environment, sync=args.sync)
            print(f"{summary.completed} ran, {summary.skipped} skipped, {summary.total} in grid")
        else:
            report = rerun_grid(
                grid, args.out, runner, environment, fraction=args.fraction, seed=args.seed
            )
            print(
                f"reran {report['rerun']} of {report['finished']}, flip rate {report['flip_rate']}"
            )
    except GridRefused as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 2
    return 0
