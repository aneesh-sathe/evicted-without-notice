import os
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from evn.infra.colab import (
    LOST,
    WRONG_GPU,
    RunLock,
    SyncTarget,
    colab,
    download,
    job_in_flight,
    next_poll,
    remote_exit_code,
    run_remote,
    stop_when_idle,
    up,
)

ROOT = Path(__file__).parents[2]

START = datetime(2026, 11, 4, 12, 0, tzinfo=UTC)


class FakeRuntime:
    """Busy for the first `busy_polls` probes, then idle; the clock advances one minute a poll."""

    def __init__(self, busy_polls: int) -> None:
        self.busy_polls = busy_polls
        self.polls = 0
        self.stopped = 0
        self.log: list[str] = []

    def probe(self) -> bool:
        self.polls += 1
        return self.polls <= self.busy_polls

    def now(self) -> datetime:
        return START + timedelta(minutes=self.polls)

    def stop(self) -> None:
        self.stopped += 1


def run(runtime: FakeRuntime, idle_minutes: int, exists: bool = True) -> None:
    stop_when_idle(
        session="evn-dev",
        idle_after=timedelta(minutes=idle_minutes),
        exists=lambda: exists,
        probe=runtime.probe,
        stop=runtime.stop,
        now=runtime.now,
        sleep=lambda: None,
        log=runtime.log.append,
    )


def test_idle_runtime_is_stopped_once_after_the_window() -> None:
    runtime = FakeRuntime(busy_polls=3)

    run(runtime, idle_minutes=5)

    assert runtime.stopped == 1
    assert runtime.polls == 3 + 6
    assert runtime.log[-1] == "evn-colab: session evn-dev idle for 0:05:00; stopping it"


def test_remote_exit_code_is_read_from_the_marker_line() -> None:
    output = "Resolved 120 packages\nEVN_EXIT=3\n"

    assert remote_exit_code(output) == 3


def test_missing_marker_counts_as_failure() -> None:
    assert remote_exit_code("Traceback (most recent call last):\n") == 1


def test_session_that_is_already_gone_is_not_stopped_again() -> None:
    runtime = FakeRuntime(busy_polls=0)

    run(runtime, idle_minutes=5, exists=False)

    assert runtime.stopped == 0
    assert runtime.log == ["evn-colab: session evn-dev is already gone"]


def test_run_lock_marks_a_job_in_flight_only_while_held(tmp_path: Path) -> None:
    lock = tmp_path / "evn-dev.run"

    with RunLock(lock):
        assert job_in_flight(lock)

    assert not job_in_flight(lock)


def test_lock_left_by_a_dead_process_is_not_a_job_in_flight(tmp_path: Path) -> None:
    lock = tmp_path / "evn-dev.run"
    lock.write_text("4194304\n")

    assert not job_in_flight(lock)


def test_hung_cli_call_is_killed_at_its_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = tmp_path / "colab"
    fake.write_text("#!/bin/sh\necho connecting\nsleep 30\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")

    started = time.monotonic()
    result = colab("exec", "-s", "evn-dev", deadline=1)

    assert result.code is None
    assert result.output == "connecting\n"
    assert time.monotonic() - started < 10


FAKE_COLAB = """\
#!{python}
# A stand-in for the Colab CLI with the quirks measured on 2026-11-07: a missing file still exits
# 0 from `download`, and after `stop` a running exec keeps going while `sessions` drops the session.
import json, os, shutil, sys, time
from pathlib import Path

root = Path(os.environ["FAKE_ROOT"])
stopped = root / "stopped"
args = sys.argv[1:]
with (root / "calls.txt").open("a") as calls:
    calls.write(" ".join(args) + "\\n")
command = args[0]
if command == "sessions":
    print("[colab] No active sessions found on server." if stopped.exists() else "[evn-test] A100")
elif command == "stop":
    stopped.touch()
elif command == "download":
    remote, local = args[3], args[4]
    source = root / remote.removeprefix("/content/evn/")
    if not source.exists():
        print(f"[colab] Download failed: File or directory not found: {{remote}}")
    else:
        shutil.copyfile(source, local)
elif command == "exec":
    sys.stdin.read()
    mode = os.environ.get("FAKE_EXEC", "gpu")
    if mode == "gpu":
        print(os.environ.get("FAKE_GPU", "NVIDIA A100-SXM4-40GB"))
        print("EVN_EXIT=0")
    elif mode == "hang":
        time.sleep(30)
    elif mode == "grid":
        from evn.infra.sync import SyncWriter
        out = root / "out"
        (out / "records").mkdir(parents=True, exist_ok=True)
        writer = SyncWriter(out, label="fake")
        stop_after = int(os.environ.get("FAKE_STOP_AFTER", "0"))
        for n in range(1, int(os.environ["FAKE_RECORDS"]) + 1):
            name = f"run-{{n:03d}}.json"
            (out / "records" / name).write_text(json.dumps({{"run": n}}))
            (out / "manifest.json").write_text(json.dumps({{"wall_clock_seconds": float(n)}}))
            writer.add(name)
            print(f"{{n}} {{name}}", flush=True)
            time.sleep(0.05)
            if n == stop_after:
                time.sleep(2)
                stopped.touch()
                time.sleep(60)
        writer.seal()
        print("EVN_EXIT=0")
"""


@pytest.fixture
def fake_colab(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A fake `colab` on PATH; returns the directory standing in for the remote checkout."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "colab"
    fake.write_text(FAKE_COLAB.format(python=sys.executable))
    fake.chmod(0o755)
    root = tmp_path / "remote"
    root.mkdir()
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_ROOT", str(root))
    monkeypatch.chdir(tmp_path)
    return root


def calls(root: Path) -> list[str]:
    return (root / "calls.txt").read_text().splitlines()


def test_download_that_reports_failure_is_not_success(fake_colab: Path, tmp_path: Path) -> None:
    local = tmp_path / "copy.txt"

    assert not download("evn-test", "/content/evn/missing.txt", local)
    assert not local.exists()


def test_up_refuses_a_wrong_gpu_and_stops_the_runtime(
    fake_colab: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_GPU", "NVIDIA A100-SXM4-80GB")
    monkeypatch.chdir(ROOT)

    code = up("evn-test", "A100", 60, "NVIDIA A100-SXM4-40GB", commit="HEAD")

    assert code == WRONG_GPU
    assert [call.split()[0] for call in calls(fake_colab)] == ["new", "exec", "stop"]


def test_cancelled_call_is_killed_promptly(
    fake_colab: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_EXEC", "hang")
    cancel = threading.Event()
    threading.Timer(0.5, cancel.set).start()

    started = time.monotonic()
    result = colab("exec", "-s", "evn-test", echo=False, cancel=cancel)

    assert result.code is None
    assert time.monotonic() - started < 10


def test_run_with_sync_brings_back_every_record_of_a_finished_grid(
    fake_colab: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_EXEC", "grid")
    monkeypatch.setenv("FAKE_RECORDS", "8")
    local = tmp_path / "local"

    code = run_remote("evn-test", "evn-grid run", 60, SyncTarget("out", local, every=0.2))

    assert code == 0
    remote = sorted((fake_colab / "out" / "records").glob("*.json"))
    assert [path.name for path in sorted((local / "records").glob("*.json"))] == [
        path.name for path in remote
    ]
    for path in remote:
        assert (local / "records" / path.name).read_bytes() == path.read_bytes()


def test_run_with_sync_stops_waiting_once_the_runtime_is_gone(
    fake_colab: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_EXEC", "grid")
    monkeypatch.setenv("FAKE_RECORDS", "8")
    monkeypatch.setenv("FAKE_STOP_AFTER", "5")
    local = tmp_path / "local"

    started = time.monotonic()
    code = run_remote("evn-test", "evn-grid run", 120, SyncTarget("out", local, every=0.2))

    assert code == LOST
    assert time.monotonic() - started < 30
    assert len(list((local / "records").glob("*.json"))) == 5
    assert "the runtime is gone" in (local / "sync-log.txt").read_text()


def test_polls_keep_their_cadence_and_a_slow_poll_starts_no_burst() -> None:
    assert next_poll(previous=100.0, every=15.0, now=104.0) == 115.0
    assert next_poll(previous=100.0, every=15.0, now=144.0) == 144.0
