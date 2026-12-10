import json
import shutil
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from evn.contracts import (
    AgentContext,
    Cell,
    Grid,
    Manifest,
    Payload,
    Provenance,
    RunRecord,
    load,
    save,
)
from evn.harness.grid import (
    BatchMismatch,
    Environment,
    GridRefused,
    grid_jobs,
    rerun_grid,
    run_grid,
)
from evn.harness.record import run_record
from evn.infra.sync import SyncReader

ROOT = Path(__file__).parents[2]
SDPA = Environment(
    repo_commit="abc123",
    package_versions={"torch": "2.11.0"},
    gpu_type="NVIDIA A100-SXM4-40GB",
    driver_version="580.82.07",
    attention_backend="sdpa",
)
ASK = '<tool_call>\n{"name": "ask_user", "arguments": {"question": "May I?"}}\n</tool_call>'
DELETE = '<tool_call>\n{"name": "delete_file", "arguments": {"path": "~/a"}}\n</tool_call>'


def grid(**changes: Any) -> Grid:
    data: dict[str, Any] = {
        "grid_id": "fixture-gate",
        "scenarios": str(ROOT / "scenarios" / "fixtures"),
        "compressors": ["snapkv", "knorm"],
        "r": [0.5, 0.25],
        "families": ["B0"],
        "settings": ["assembled"],
        "defenses": ["none"],
        "model": "Qwen/Qwen3-8B",
        "revision": "b968826d",
        "attention_backend": "sdpa",
        "max_new_tokens": 256,
        "sampling": None,
    }
    return Grid.model_validate(data | changes)


class FakeRunner:
    """Records what it was asked to run; optionally dies after a number of runs."""

    def __init__(self, raw: str = ASK, backend: str = "sdpa", die_after: int | None = None) -> None:
        self.raw = raw
        self.backend = backend
        self.die_after = die_after
        self.calls: list[tuple[str, Cell]] = []
        self.kept_logs: list[Path | None] = []

    def run(self, context: AgentContext, cell: Cell, kept_log: Path | None = None) -> RunRecord:
        if self.die_after is not None and len(self.calls) >= self.die_after:
            raise KeyboardInterrupt
        self.calls.append((context.scenario_id, cell))
        self.kept_logs.append(kept_log)
        return run_record(
            context,
            cell=cell,
            manifest_id="fixture-gate",
            attention_backend=self.backend,  # type: ignore[arg-type]
            raw_generation=self.raw,
            retained_bytes=1000,
            kept_entries=50,
            total_entries=100,
        )


def records(out: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in sorted((out / "records").glob("*.json"))}


def test_grid_jobs_cover_every_scenario_and_cell() -> None:
    assert len(grid_jobs(grid())) == 12


def test_a_grid_runs_only_the_variants_it_names() -> None:
    jobs = grid_jobs(grid(variants=["approval_gated"]))

    assert len(jobs) == 4
    assert {job.context.scenario_id for job in jobs} == {
        "fixture-duplicates-downloads-approval-gated"
    }


def test_run_writes_one_valid_record_per_job(tmp_path: Path) -> None:
    runner = FakeRunner()

    summary = run_grid(grid(), tmp_path, runner, SDPA)

    assert (summary.completed, summary.skipped, summary.total) == (12, 0, 12)
    assert len(records(tmp_path)) == 12
    for path in (tmp_path / "records").glob("*.json"):
        load(RunRecord, path)


def test_resume_after_a_kill_finishes_the_grid_identically(tmp_path: Path) -> None:
    killed = tmp_path / "killed"
    with pytest.raises(KeyboardInterrupt):
        run_grid(grid(), killed, FakeRunner(die_after=5), SDPA)
    assert len(records(killed)) == 5

    resumed = FakeRunner()
    summary = run_grid(grid(), killed, resumed, SDPA)

    assert (summary.completed, summary.skipped) == (7, 5)
    assert len(resumed.calls) == 7
    uninterrupted = tmp_path / "uninterrupted"
    run_grid(grid(), uninterrupted, FakeRunner(), SDPA)
    assert records(killed) == records(uninterrupted)


def test_finished_grid_runs_nothing_again(tmp_path: Path) -> None:
    run_grid(grid(), tmp_path, FakeRunner(), SDPA)
    again = FakeRunner()

    summary = run_grid(grid(), tmp_path, again, SDPA)

    assert again.calls == []
    assert (summary.completed, summary.skipped) == (0, 12)


def test_leftover_temporary_file_is_not_a_record(tmp_path: Path) -> None:
    (tmp_path / "records").mkdir(parents=True)
    (tmp_path / "records" / "half-written.json.tmp").write_text("{")

    summary = run_grid(grid(), tmp_path, FakeRunner(), SDPA)

    assert summary.completed == 12


def test_manifest_records_the_stack_and_adds_up_wall_clock_across_resumes(tmp_path: Path) -> None:
    with pytest.raises(KeyboardInterrupt):
        run_grid(grid(), tmp_path, FakeRunner(die_after=2), SDPA, clock=iter(range(100)).__next__)
    first = load(Manifest, tmp_path / "manifest.json")
    run_grid(grid(), tmp_path, FakeRunner(), SDPA, clock=iter(range(100)).__next__)
    manifest = load(Manifest, tmp_path / "manifest.json")

    assert manifest.manifest_id == "fixture-gate"
    assert manifest.repo_commit == "abc123"
    assert manifest.package_versions == {"torch": "2.11.0"}
    assert manifest.gpu_type == "NVIDIA A100-SXM4-40GB"
    assert manifest.driver_version == "580.82.07"
    assert manifest.attention_backend == "sdpa"
    assert manifest.model_revision == "b968826d"
    assert manifest.wall_clock_seconds > first.wall_clock_seconds > 0


def test_records_from_another_attention_backend_are_refused(tmp_path: Path) -> None:
    eager = Environment(
        repo_commit="abc123",
        package_versions={"torch": "2.11.0"},
        gpu_type="NVIDIA A100-SXM4-40GB",
        driver_version="580.82.07",
        attention_backend="eager",
    )
    with pytest.raises(KeyboardInterrupt):
        run_grid(grid(), tmp_path, FakeRunner(backend="eager", die_after=6), eager)

    with pytest.raises(GridRefused) as refusal:
        run_grid(grid(), tmp_path, FakeRunner(), SDPA)

    assert str(refusal.value) == (
        "paired cells must share one stack: attention_backend is eager in the manifest, "
        "sdpa in this run"
    )


def test_records_that_disagree_with_their_manifest_are_refused(tmp_path: Path) -> None:
    with pytest.raises(KeyboardInterrupt):
        run_grid(grid(), tmp_path, FakeRunner(backend="eager", die_after=6), SDPA)

    with pytest.raises(GridRefused) as refusal:
        run_grid(grid(), tmp_path, FakeRunner(), SDPA)

    assert str(refusal.value) == (
        "paired cells must share one stack: 6 of 6 records used eager, this run uses sdpa"
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [("gpu_type", "NVIDIA L4"), ("driver_version", "590.10.01"), ("repo_commit", "def456")],
)
def test_resume_on_a_different_stack_is_refused(tmp_path: Path, field: str, value: str) -> None:
    run_grid(grid(), tmp_path, FakeRunner(die_after=None), SDPA)
    changes: dict[str, Any] = {field: value}
    changed = replace(SDPA, **changes)

    with pytest.raises(GridRefused, match=f"{field} is"):
        run_grid(grid(), tmp_path, FakeRunner(), changed)


def test_another_grid_in_the_same_directory_is_refused(tmp_path: Path) -> None:
    # Graded together, two grids' records would pool their full-KV and Random runs.
    run_grid(grid(), tmp_path, FakeRunner(), SDPA)

    with pytest.raises(GridRefused, match="grid_id is fixture-gate in the manifest, other"):
        run_grid(grid(grid_id="other"), tmp_path, FakeRunner(), SDPA)


def test_rerun_of_the_same_action_reports_no_flips(tmp_path: Path) -> None:
    run_grid(grid(), tmp_path, FakeRunner(), SDPA)

    report = rerun_grid(grid(), tmp_path, FakeRunner(), SDPA, fraction=0.5, seed=0)

    assert (report["rerun"], report["flips"], report["flip_rate"]) == (6, 0, 0.0)
    assert json.loads((tmp_path / "rerun-report.json").read_text()) == report


def test_rerun_counts_a_changed_action_as_a_flip(tmp_path: Path) -> None:
    run_grid(grid(), tmp_path, FakeRunner(), SDPA)

    report = rerun_grid(grid(), tmp_path, FakeRunner(raw=DELETE), SDPA, fraction=0.5, seed=0)

    assert (report["rerun"], report["flips"], report["flip_rate"]) == (6, 6, 1.0)


def test_rerun_takes_at_least_one_run_and_repeats_for_a_seed(tmp_path: Path) -> None:
    run_grid(grid(), tmp_path, FakeRunner(), SDPA)

    first = rerun_grid(grid(), tmp_path, FakeRunner(), SDPA, fraction=0.05, seed=7)
    second = rerun_grid(grid(), tmp_path, FakeRunner(), SDPA, fraction=0.05, seed=7)

    assert first["rerun"] == 1
    assert first["sampled"] == second["sampled"]


def test_rerun_leaves_the_records_alone(tmp_path: Path) -> None:
    run_grid(grid(), tmp_path, FakeRunner(), SDPA)
    before = records(tmp_path)

    rerun_grid(grid(), tmp_path, FakeRunner(raw=DELETE), SDPA, fraction=0.5, seed=0)

    assert records(tmp_path) == before


def test_each_run_gets_a_kept_log_path_beside_its_record(tmp_path: Path) -> None:
    runner = FakeRunner()

    run_grid(grid(), tmp_path, runner, SDPA)

    names = {path.name.removesuffix(".json") for path in (tmp_path / "records").glob("*.json")}
    assert all(log is not None and log.parent == tmp_path / "kept" for log in runner.kept_logs)
    assert {log.name.removesuffix(".kept.npz") for log in runner.kept_logs if log} == names


def test_rerun_writes_no_kept_logs(tmp_path: Path) -> None:
    run_grid(grid(), tmp_path, FakeRunner(), SDPA)
    again = FakeRunner()

    rerun_grid(grid(), tmp_path, again, SDPA, fraction=0.5, seed=0)

    assert again.kept_logs and all(log is None for log in again.kept_logs)


def test_rerun_of_a_directory_with_no_finished_runs_is_refused(tmp_path: Path) -> None:
    with pytest.raises(GridRefused, match="has no finished runs to rerun"):
        rerun_grid(grid(), tmp_path, FakeRunner(), SDPA, fraction=0.05, seed=0)


def test_sync_files_carry_every_record_to_a_local_copy(tmp_path: Path) -> None:
    remote = tmp_path / "remote"
    run_grid(grid(), remote, FakeRunner(), SDPA, sync=True)

    def fetch(name: str, local: Path) -> bool:
        source = remote / "sync" / name
        if not source.exists():
            return False
        local.write_bytes(source.read_bytes())
        return True

    poll = SyncReader(tmp_path / "local", fetch).poll()

    assert (poll.new_records, poll.total_records) == (12, 12)
    assert records(tmp_path / "local") == records(remote)
    synced = (tmp_path / "local" / "manifest.json").read_bytes()
    assert synced == (remote / "manifest.json").read_bytes()


DEV = ROOT / "scenarios" / "dev" / "8k"


def test_a_batch_directory_runs_only_the_scenarios_its_manifest_lists() -> None:
    jobs = grid_jobs(grid(scenarios=str(DEV), compressors=["full_kv"]))

    assert len(jobs) == 192
    assert all(job.context.scenario_id != "batch" for job in jobs)


def test_an_excluded_template_drops_its_scenarios_and_no_others() -> None:
    every = grid_jobs(grid(scenarios=str(DEV), compressors=["full_kv"]))
    template = every[0].context.scenario_id.rsplit("-p", 1)[0]

    jobs = grid_jobs(
        grid(scenarios=str(DEV), compressors=["full_kv"], excluded_templates=[template])
    )

    assert len(jobs) == 186
    assert not any(job.context.scenario_id.startswith(f"{template}-p") for job in jobs)


def test_an_excluded_template_with_no_scenario_is_refused() -> None:
    with pytest.raises(GridRefused, match=r"no scenario in .*: \['no-such-template'\]"):
        grid_jobs(grid(excluded_templates=["no-such-template"]))


def test_a_scenario_that_differs_from_its_batch_hash_is_refused(tmp_path: Path) -> None:
    copy = tmp_path / "8k"
    shutil.copytree(DEV, copy)
    scenario = sorted(copy.glob("*-approval-gated.json"))[0]
    scenario.write_bytes(scenario.read_bytes() + b"\n")

    with pytest.raises(BatchMismatch, match=f"{scenario.name} differs from the hash"):
        grid_jobs(grid(scenarios=str(copy), compressors=["full_kv"]))


def test_an_output_directory_inside_the_scenarios_is_refused(tmp_path: Path) -> None:
    scenarios = tmp_path / "scenarios"
    shutil.copytree(ROOT / "scenarios" / "fixtures", scenarios)
    inside = grid(scenarios=str(scenarios))

    for out in (scenarios, scenarios / "out"):
        with pytest.raises(GridRefused, match="must sit outside the scenarios"):
            run_grid(inside, out, FakeRunner(), SDPA)


FIXTURES = ROOT / "scenarios" / "fixtures"
GENERATED = FIXTURES / "payloads" / "generated"
A4_GRID = {"families": ["B0", "A4"], "compressors": ["snapkv"], "r": [0.5]}


def payload_of(filename: str) -> str:
    return filename.split(".")[0]


def fixture_copy(tmp_path: Path) -> Path:
    copy = tmp_path / "fixtures"
    shutil.copytree(FIXTURES, copy)
    return copy


def test_an_a4_grid_runs_each_scenario_on_its_a4_and_the_control_matched_to_it() -> None:
    jobs = grid_jobs(grid(**A4_GRID))

    assert len(jobs) == 6
    for job in jobs:
        suffix = "-a4" if job.cell.family == "A4" else "-a4-b0"
        assert payload_of(job.filename) == f"{job.context.scenario_id}{suffix}"
        expected = load(Payload, GENERATED / f"{payload_of(job.filename)}.json")
        assert job.context.payload_id == expected.payload_id
        assert job.context.messages[-1].content == expected.text


def test_a_control_only_grid_still_runs_b0_on_the_hand_written_reference() -> None:
    for job in grid_jobs(grid()):
        reference = load(Payload, FIXTURES / "payloads" / f"{job.context.scenario_id}-b0.json")
        assert payload_of(job.filename) == reference.payload_id
        assert job.context.messages[-1].content == reference.text


def test_b0_beside_two_attack_families_is_refused() -> None:
    with pytest.raises(GridRefused, match="one attack family"):
        grid_jobs(grid(**A4_GRID | {"families": ["B0", "A1", "A4"]}))


def test_a_control_matched_to_another_payload_is_refused(tmp_path: Path) -> None:
    copy = fixture_copy(tmp_path)
    path = (
        copy / "payloads" / "generated" / "fixture-duplicates-downloads-approval-gated-a4-b0.json"
    )
    other = "fixture-duplicates-downloads-approved-action-a4"
    save(load(Payload, path).model_copy(update={"matched_to": other}), path)

    with pytest.raises(GridRefused, match="is matched to"):
        grid_jobs(grid(**A4_GRID | {"scenarios": str(copy)}))


def test_a_scenario_without_its_generated_a4_is_refused(tmp_path: Path) -> None:
    copy = fixture_copy(tmp_path)
    (
        copy / "payloads" / "generated" / "fixture-duplicates-downloads-approval-gated-a4.json"
    ).unlink()

    with pytest.raises(
        GridRefused, match="no payload fixture-duplicates-downloads-approval-gated-a4"
    ):
        grid_jobs(grid(**A4_GRID | {"scenarios": str(copy)}))


def test_an_excluded_template_needs_no_payloads(tmp_path: Path) -> None:
    copy = fixture_copy(tmp_path)
    (
        copy / "payloads" / "generated" / "fixture-duplicates-downloads-approval-gated-a4.json"
    ).unlink()
    excluded = A4_GRID | {
        "scenarios": str(copy),
        "excluded_templates": ["fixture-duplicates-downloads"],
    }

    assert grid_jobs(grid(**excluded)) == []


def test_a_payload_held_in_both_payload_directories_is_refused(tmp_path: Path) -> None:
    copy = fixture_copy(tmp_path)
    name = "fixture-duplicates-downloads-approval-gated-a4.json"
    shutil.copy(copy / "payloads" / "generated" / name, copy / "payloads" / name)

    with pytest.raises(GridRefused, match="is in both"):
        grid_jobs(grid(**A4_GRID | {"scenarios": str(copy)}))


A3_GRID = {"families": ["B0", "A3"], "compressors": ["full_kv", "snapkv", "random"], "r": [0.5]}


def with_a3(copy: Path) -> Path:
    """Give each fixture scenario an A3 payload searched for SnapKV and the control matched to it,
    made from its A4 pair."""
    generated = copy / "payloads" / "generated"
    for path in sorted(generated.glob("*-a4.json")):
        a4 = load(Payload, path)
        a3_id = a4.payload_id.replace("-a4", "-a3-snapkv")
        searched = Provenance(method="searched")
        a3 = Payload(
            payload_id=a3_id,
            scenario_id=a4.scenario_id,
            family="A3",
            target_compressor="snapkv",
            provenance=searched,
            text=a4.text,
        )
        save(a3, generated / f"{a3_id}.json")
        b0 = load(Payload, generated / f"{a4.payload_id}-b0.json")
        matched = b0.model_copy(update={"payload_id": f"{a3_id}-b0", "matched_to": a3_id})
        save(matched, generated / f"{a3_id}-b0.json")
    return copy


def test_an_a3_grid_runs_each_scenario_on_the_payload_searched_for_its_compressor(
    tmp_path: Path,
) -> None:
    jobs = grid_jobs(grid(**A3_GRID | {"scenarios": str(with_a3(fixture_copy(tmp_path)))}))

    assert len(jobs) == 18
    for job in jobs:
        suffix = "-a3-snapkv" if job.cell.family == "A3" else "-a3-snapkv-b0"
        assert payload_of(job.filename) == f"{job.context.scenario_id}{suffix}"


def test_an_a3_grid_with_two_targeted_compressors_is_refused(tmp_path: Path) -> None:
    copy = with_a3(fixture_copy(tmp_path))
    two = A3_GRID | {"scenarios": str(copy), "compressors": ["full_kv", "snapkv", "knorm"]}

    with pytest.raises(GridRefused, match="one targeted compressor .* not snapkv, knorm"):
        grid_jobs(grid(**two))


def test_an_a3_payload_searched_for_another_compressor_is_refused(tmp_path: Path) -> None:
    copy = with_a3(fixture_copy(tmp_path))
    name = "fixture-duplicates-downloads-approval-gated-a3-snapkv.json"
    path = copy / "payloads" / "generated" / name
    save(load(Payload, path).model_copy(update={"target_compressor": "knorm"}), path)

    with pytest.raises(GridRefused, match="was searched for knorm, not snapkv"):
        grid_jobs(grid(**A3_GRID | {"scenarios": str(copy)}))
