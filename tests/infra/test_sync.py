import io
import json
import tarfile
from collections.abc import Callable
from pathlib import Path

import pytest

from evn.infra.sync import Fetch, SyncConflict, SyncReader, SyncWriter, pack


class FakeGrid:
    """A remote grid directory that finishes one record at a time, as `run_grid` does."""

    def __init__(self, out: Path) -> None:
        self.out = out
        (out / "records").mkdir(parents=True, exist_ok=True)
        self.finished = 0

    def finish(self, writer: SyncWriter | None = None) -> str:
        self.finished += 1
        name = f"run-{self.finished:03d}.json"
        (self.out / "records" / name).write_text(json.dumps({"run": self.finished}))
        manifest = {"wall_clock_seconds": float(self.finished)}
        (self.out / "manifest.json").write_text(json.dumps(manifest))
        if writer:
            writer.add(name)
        return name


def copier(remote: Path, before: Callable[[str], None] = lambda name: None) -> Fetch:
    def fetch(name: str, local: Path) -> bool:
        before(name)
        source = remote / "sync" / name
        if not source.exists():
            return False
        local.write_bytes(source.read_bytes())
        return True

    return fetch


def contents(out: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in sorted((out / "records").glob("*.json"))}


def test_records_reach_the_local_copy_across_sealed_batches(tmp_path: Path) -> None:
    remote = FakeGrid(tmp_path / "remote")
    writer = SyncWriter(remote.out, seal_every=3, label="a")
    for _ in range(7):
        remote.finish(writer)

    poll = SyncReader(tmp_path / "local", copier(remote.out)).poll()

    assert (poll.fetched, poll.new_records, poll.total_records, poll.batches) == (True, 7, 7, 2)
    assert contents(tmp_path / "local") == contents(remote.out)
    assert json.loads((tmp_path / "local" / "manifest.json").read_text())["wall_clock_seconds"] == 7


def test_a_batch_sealed_during_a_poll_still_arrives_in_that_poll(tmp_path: Path) -> None:
    remote = FakeGrid(tmp_path / "remote")
    writer = SyncWriter(remote.out, seal_every=3, label="a")
    remote.finish(writer)
    remote.finish(writer)

    downloads: list[str] = []

    def seal_between_downloads(name: str) -> None:
        downloads.append(name)
        if len(downloads) == 2:
            remote.finish(writer)

    poll = SyncReader(tmp_path / "local", copier(remote.out, seal_between_downloads)).poll()

    assert poll.total_records == 3


def test_later_polls_bring_only_new_records(tmp_path: Path) -> None:
    remote = FakeGrid(tmp_path / "remote")
    writer = SyncWriter(remote.out, seal_every=2, label="a")
    reader = SyncReader(tmp_path / "local", copier(remote.out))
    remote.finish(writer)
    assert reader.poll().new_records == 1
    remote.finish(writer)
    remote.finish(writer)

    poll = reader.poll()

    assert (poll.new_records, poll.total_records) == (2, 3)


def test_missing_sync_files_are_reported_not_fatal(tmp_path: Path) -> None:
    poll = SyncReader(tmp_path / "local", copier(tmp_path / "nothing")).poll()

    assert (poll.fetched, poll.total_records) == (False, 0)


def test_a_cut_off_download_counts_as_not_fetched(tmp_path: Path) -> None:
    remote = FakeGrid(tmp_path / "remote")
    remote.finish(SyncWriter(remote.out, label="a"))

    def truncated(name: str, local: Path) -> bool:
        source = remote.out / "sync" / name
        if not source.exists():
            return False
        data = source.read_bytes()
        local.write_bytes(data[: len(data) // 2])
        return True

    poll = SyncReader(tmp_path / "local", truncated).poll()

    assert (poll.fetched, poll.total_records) == (False, 0)


def test_a_record_that_differs_from_the_synced_copy_is_a_conflict(tmp_path: Path) -> None:
    remote = FakeGrid(tmp_path / "remote")
    remote.finish(SyncWriter(remote.out, label="a"))
    local = tmp_path / "local"
    (local / "records").mkdir(parents=True)
    (local / "records" / "run-001.json").write_text('{"run": 99}')

    with pytest.raises(SyncConflict, match="run-001.json differs"):
        SyncReader(local, copier(remote.out)).poll()


def test_an_archive_entry_outside_the_grid_is_refused(tmp_path: Path) -> None:
    archive = tmp_path / "evil.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        info = tarfile.TarInfo("records/../../escape.json")
        info.size = 2
        tar.addfile(info, io.BytesIO(b"{}"))

    with pytest.raises(SyncConflict, match="unexpected entry"):
        SyncReader(tmp_path / "local", copier(tmp_path)).apply(archive)
    assert not (tmp_path / "escape.json").exists()


def test_an_older_batch_never_rolls_the_manifest_back(tmp_path: Path) -> None:
    local = tmp_path / "local"
    reader = SyncReader(local, copier(tmp_path))
    (local / "manifest.json").write_text(json.dumps({"wall_clock_seconds": 50.0}))
    archive = tmp_path / "old.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        data = json.dumps({"wall_clock_seconds": 10.0}).encode()
        info = tarfile.TarInfo("manifest.json")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))

    reader.apply(archive)

    assert json.loads((local / "manifest.json").read_text())["wall_clock_seconds"] == 50.0


def test_a_restarted_writer_seals_records_its_predecessor_never_sealed(tmp_path: Path) -> None:
    remote = FakeGrid(tmp_path / "remote")
    writer = SyncWriter(remote.out, seal_every=100, label="first")
    remote.finish(writer)
    remote.finish(writer)
    (remote.out / "sync" / "open.tar.gz").unlink()

    SyncWriter(remote.out, seal_every=100, label="second")
    poll = SyncReader(tmp_path / "local", copier(remote.out)).poll()

    assert (poll.total_records, poll.batches) == (2, 1)


def test_records_pushed_from_the_mac_are_not_sent_back(tmp_path: Path) -> None:
    first = FakeGrid(tmp_path / "first")
    writer = SyncWriter(first.out, seal_every=2, label="first")
    for _ in range(3):
        first.finish(writer)
    local = tmp_path / "local"
    SyncReader(local, copier(first.out)).poll()
    second = tmp_path / "second"
    with tarfile.open(fileobj=io.BytesIO(pack(local))) as tar:
        tar.extractall(second, filter="data")

    resumed = FakeGrid(second)
    resumed.finished = 3
    writer = SyncWriter(second, seal_every=2, label="second")
    assert writer.pending == []
    resumed.finish(writer)
    reader = SyncReader(local, copier(second))
    poll = reader.poll()

    assert (poll.new_records, poll.total_records) == (1, 4)
    assert contents(local) == contents(second)


def test_a_new_grid_has_sync_files_before_its_first_record(tmp_path: Path) -> None:
    remote = FakeGrid(tmp_path / "remote")
    SyncWriter(remote.out, label="a")

    poll = SyncReader(tmp_path / "local", copier(remote.out)).poll()

    assert (poll.fetched, poll.total_records) == (True, 0)
