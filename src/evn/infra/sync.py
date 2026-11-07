"""Grid records copied off a Colab runtime while the grid runs, so a lost runtime loses little.

On the runtime, `SyncWriter` keeps `OUT/sync/` current as `evn-grid run --sync` finishes records.
`open.tar.gz` holds the records finished since the last sealed batch and is rewritten after every
record. Every `SEAL_EVERY` records it becomes a named batch, listed in `INDEX`. On the Mac,
`SyncReader.poll` downloads `open.tar.gz` first, then `INDEX` and any batch it lacks, and unpacks
them into a local copy of OUT. Because the open archive comes first, every record finished before
a poll starts reaches the Mac in that poll.

`pack` builds the archive `evn-colab push` uploads to resume on a new runtime. It carries
`sync/ON_MAC`, the records the Mac already has, so the new runtime doesn't send them back.
"""

import io
import json
import os
import tarfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

SYNC = "sync"
OPEN = "open.tar.gz"
INDEX = "INDEX"
ON_MAC = "ON_MAC"
MANIFEST = "manifest.json"
RECORDS = "records"
SEAL_EVERY = 200
"""Records per sealed batch, which bounds how much the open archive rewrites after each record."""


class SyncConflict(Exception):
    """A synced record differs from the copy the Mac already has."""


def _replace(path: Path, data: bytes) -> None:
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def _archive(members: Iterable[tuple[str, bytes]]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, data in members:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def _record_names(archive: Path) -> set[str]:
    with tarfile.open(archive) as tar:
        return {Path(member.name).name for member in tar if member.name.startswith(f"{RECORDS}/")}


def _lines(path: Path) -> list[str]:
    return path.read_text().split() if path.exists() else []


def _readable(archive: Path) -> bool:
    """Whether a downloaded archive is whole; a cut-off download fails to read."""
    try:
        with tarfile.open(archive) as tar:
            tar.getmembers()
    except (tarfile.TarError, EOFError, OSError):
        return False
    return True


class SyncWriter:
    """Runtime side: after each finished record, keep `OUT/sync/` current."""

    def __init__(self, out: Path, *, seal_every: int = SEAL_EVERY, label: str = "") -> None:
        self.out = out
        self.directory = out / SYNC
        self.directory.mkdir(parents=True, exist_ok=True)
        self.seal_every = seal_every
        self.label = label or f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{os.getpid()}"
        self.index = _lines(self.directory / INDEX)
        self.sealed = 0
        known = set(_lines(self.directory / ON_MAC))
        for batch in self.index:
            known |= _record_names(self.directory / batch)
        on_disk = sorted(path.name for path in (out / RECORDS).glob("*.json"))
        self.pending = [name for name in on_disk if name not in known]
        if self.pending:
            self.seal()
        else:
            self._write_index()
            self._write_open()

    def _write_index(self) -> None:
        """INDEX exists from the start, so a reader can tell an empty grid from a missing one."""
        _replace(self.directory / INDEX, "".join(f"{batch}\n" for batch in self.index).encode())

    def _members(self) -> list[tuple[str, bytes]]:
        members = [
            (f"{RECORDS}/{name}", (self.out / RECORDS / name).read_bytes()) for name in self.pending
        ]
        manifest = self.out / MANIFEST
        if manifest.exists():
            members.append((MANIFEST, manifest.read_bytes()))
        return members

    def _write_open(self) -> None:
        _replace(self.directory / OPEN, _archive(self._members()))

    def add(self, name: str) -> None:
        """Call after a record and the manifest have been written."""
        self.pending.append(name)
        if len(self.pending) >= self.seal_every:
            self.seal()
        else:
            self._write_open()

    def seal(self) -> None:
        """Write the pending records as a batch, list it, then empty the open archive."""
        if not self.pending:
            return
        self.sealed += 1
        batch = f"batch-{self.label}-{self.sealed:05d}.tar.gz"
        _replace(self.directory / batch, _archive(self._members()))
        self.index.append(batch)
        self._write_index()
        self.pending = []
        self._write_open()


@dataclass(frozen=True)
class Poll:
    fetched: bool
    """Whether the open archive and the index both arrived."""
    new_records: int
    total_records: int
    batches: int


Fetch = Callable[[str, Path], bool]
"""Downloads one file from the runtime's `OUT/sync/` to a local path; False if it didn't arrive."""


class SyncReader:
    """Mac side: pull `OUT/sync/` from the runtime into a local copy of OUT."""

    def __init__(self, local: Path, fetch: Fetch) -> None:
        self.local = local
        self.fetch = fetch
        self.directory = local / SYNC
        self.directory.mkdir(parents=True, exist_ok=True)
        (local / RECORDS).mkdir(parents=True, exist_ok=True)

    def poll(self) -> Poll:
        incoming = self.directory / "incoming"
        incoming.mkdir(exist_ok=True)
        open_archive = incoming / OPEN
        got_open = self.fetch(OPEN, open_archive) and _readable(open_archive)
        index_file = incoming / INDEX
        got_index = self.fetch(INDEX, index_file)
        new = 0
        for batch in _lines(index_file) if got_index else []:
            if not (self.directory / batch).exists():
                part = incoming / batch
                if not (self.fetch(batch, part) and _readable(part)):
                    break
                new += self.apply(part)
                os.replace(part, self.directory / batch)
        if got_open:
            new += self.apply(open_archive)
        total = sum(1 for _ in (self.local / RECORDS).glob("*.json"))
        listed = sum(1 for _ in self.directory.glob("batch-*.tar.gz"))
        return Poll(
            fetched=got_open and got_index, new_records=new, total_records=total, batches=listed
        )

    def apply(self, archive: Path) -> int:
        """Unpack an archive into the local copy; returns how many records were new."""
        new = 0
        with tarfile.open(archive) as tar:
            for member in tar:
                parts = Path(member.name).parts
                if not member.isfile() or ".." in parts:
                    raise SyncConflict(f"{archive.name} has an unexpected entry {member.name}")
                handle = tar.extractfile(member)
                assert handle is not None
                data = handle.read()
                if parts == (MANIFEST,):
                    self._take_manifest(data)
                elif len(parts) == 2 and parts[0] == RECORDS and parts[1].endswith(".json"):
                    new += self._take_record(parts[1], data)
                else:
                    raise SyncConflict(f"{archive.name} has an unexpected entry {member.name}")
        return new

    def _take_record(self, name: str, data: bytes) -> int:
        path = self.local / RECORDS / name
        if path.exists():
            if path.read_bytes() != data:
                raise SyncConflict(f"{name} differs from the copy already synced")
            return 0
        _replace(path, data)
        return 1

    def _take_manifest(self, data: bytes) -> None:
        """Keep the manifest that has run longest, so an old batch never rolls it back."""
        path = self.local / MANIFEST
        if path.exists():
            current = json.loads(path.read_bytes())["wall_clock_seconds"]
            if json.loads(data)["wall_clock_seconds"] < current:
                return
        _replace(path, data)


def pack(local: Path) -> bytes:
    """The archive `evn-colab push` uploads: the manifest, every record, and `sync/ON_MAC`."""
    records = sorted((local / RECORDS).glob("*.json"))
    members = [(f"{RECORDS}/{path.name}", path.read_bytes()) for path in records]
    members.append((MANIFEST, (local / MANIFEST).read_bytes()))
    names = "".join(f"{path.name}\n" for path in records)
    members.append((f"{SYNC}/{ON_MAC}", names.encode()))
    return _archive(members)
