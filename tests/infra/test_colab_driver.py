import os
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

import evn.infra.colab as colab_module
from evn.infra.colab import (
    LOST,
    WRONG_GPU,
    CliResult,
    Listed,
    RunLock,
    SyncTarget,
    cli_env,
    colab,
    down,
    download,
    job_in_flight,
    next_poll,
    remote_exit_code,
    run_remote,
    sessions,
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
    # 3 seconds, not 1: right after heavy work a Mac took over a second to start the fake and
    # print its first line, so the kill came first and the output was empty (#24, about 3 in
    # 30 full-suite runs).
    result = colab("exec", "-s", "evn-dev", deadline=3)

    assert result.code is None
    assert result.output == "connecting\n"
    assert time.monotonic() - started < 10


FAKE_COLAB = """\
#!{python}
# A stand-in for the Colab CLI with the quirks measured on 2026-11-07: a missing file still exits
# 0 from `download`, and after `stop` a running exec keeps going while `sessions` drops the session.
# From CLI 0.7.5's source (#65): `sessions` lists a runtime with no local record as `[?]`, `stop`
# can't reach one, and a dropped `exec` prints CONNECTION_LOST and can hang while the kernel keeps
# running the command.
import json, os, re, shutil, subprocess, sys, time
from pathlib import Path

root = Path(os.environ["FAKE_ROOT"])
stopped = root / "stopped"
args = sys.argv[1:]
with (root / "calls.txt").open("a") as calls:
    calls.write(" ".join(args) + "\\n")
command = args[0]
if os.environ.get("FAKE_BANNER"):
    print("[colab] A new version of Colab CLI is available: 0.8.0 (current: 0.7.5)")
    print("[colab] Run 'colab update' to update.")


def line(name, endpoint):
    return f"[{{name}}] {{endpoint}} | Hardware: A100 | Shape: Standard | Variant: GPU"


def assigned(endpoint):
    return not (root / f"unassigned-{{endpoint}}").exists()


if command == "sessions":
    lines = []
    if not stopped.exists() and os.environ.get("FAKE_NEW") != "fail":
        lines.append(line("evn-test", "ep-evn-test"))
    if stopped.exists() and os.environ.get("FAKE_STOP_LEAVES") and assigned("ep-evn-test"):
        lines.append(line("?", "ep-evn-test"))
    if (root / "orphan").exists() and assigned("orphan-ep"):
        lines.append(line("?", "orphan-ep"))
    if os.environ.get("FAKE_NOTEBOOK") and assigned("notebook-ep"):
        lines.append(line("?", "notebook-ep"))
    print("\\n".join(lines) or "[colab] No active sessions found on server.")
elif command == "new":
    if os.environ.get("FAKE_NEW") == "fail":
        if os.environ.get("FAKE_ORPHAN"):
            (root / "orphan").touch()
        print("requests.exceptions.ReadTimeout: Read timed out. (read timeout=1)")
        sys.exit(1)
elif command == "stop":
    stopped.touch()
elif command == "download":
    remote, local = args[3], args[4]
    source = root / remote.removeprefix("/content/evn/").removeprefix("/content/")
    if not source.exists():
        print(f"[colab] Download failed: File or directory not found: {{remote}}")
    else:
        shutil.copyfile(source, local)
elif command == "exec":
    script = sys.stdin.read()
    mode = os.environ.get("FAKE_EXEC", "gpu")
    if mode == "lost-once":
        mode = "gpu" if (root / "lost-once").exists() else "lost-before-start"
        (root / "lost-once").touch()
    if mode == "ssl-once":
        # 2026-11-28: the first exec on a fresh A100 died in an SSL error, not a lost connection.
        if not (root / "ssl-once").exists():
            (root / "ssl-once").touch()
            print("SSLError: HTTPSConnectionPool(host='8080-gpu-a100.prod.colab.dev', port=443): "
                  "Max retries exceeded (Caused by SSLError('[SSL] record layer failure'))")
            sys.exit(1)
        mode = "gpu"
    if mode == "gpu":
        print(os.environ.get("FAKE_GPU", "NVIDIA A100-SXM4-40GB"))
        print("EVN_EXIT=0")
    elif mode == "hang":
        time.sleep(30)
    elif mode in ("lost", "lost-before-start"):
        paths = re.findall(r"/content/(evn-runs/[\\w.-]+?\\.(?:log|exit))", script)
        log = next((root / p for p in paths if p.endswith(".log")), None)
        exit_file = next((root / p for p in paths if p.endswith(".exit")), None)
        if log is not None and mode == "lost":
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text("working\\n")
        print("working", flush=True)
        print("RuntimeError: Connection was lost.", flush=True)
        if exit_file is not None and mode == "lost":
            delay, code = os.environ.get("FAKE_FINISH_AFTER", "1"), os.environ.get("FAKE_CODE", "0")
            finish = (
                f"import time, pathlib; time.sleep({{delay}}); "
                f"pathlib.Path({{str(log)!r}}).write_text('working\\\\ndone\\\\n'); "
                f"pathlib.Path({{str(exit_file)!r}}).write_text({{code!r}})"
            )
            subprocess.Popen(
                [sys.executable, "-c", finish],
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        if os.environ.get("FAKE_STOP_AFTER_LOST"):
            stopped.touch()
        # The real CLI hung for 23 minutes on 2026-11-10; outlast every deadline the tests use.
        time.sleep(600)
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
    monkeypatch.setattr(colab_module, "GPU_PROBE_PAUSE", 0.0)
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
    assert [call.split()[0] for call in calls(fake_colab)] == [
        "sessions",
        "new",
        "exec",
        "sessions",
        "stop",
        "sessions",
    ]


def test_up_probes_the_gpu_again_after_a_lost_connection(
    fake_colab: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_EXEC", "lost-once")
    monkeypatch.chdir(ROOT)

    code = up("evn-test", "A100", 60, "NVIDIA A100-SXM4-40GB", commit="HEAD")

    commands = [call.split()[0] for call in calls(fake_colab)]
    assert code == 0
    assert commands[:4] == ["sessions", "new", "exec", "exec"]
    assert "stop" not in commands


def test_up_probes_the_gpu_again_after_any_failed_probe(
    fake_colab: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_EXEC", "ssl-once")
    monkeypatch.chdir(ROOT)

    code = up("evn-test", "A100", 60, "NVIDIA A100-SXM4-40GB", commit="HEAD")

    commands = [call.split()[0] for call in calls(fake_colab)]
    assert code == 0
    assert commands[:4] == ["sessions", "new", "exec", "exec"]
    assert "stop" not in commands


def test_up_stops_a_runtime_whose_gpu_probe_keeps_losing_the_connection(
    fake_colab: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_EXEC", "lost-before-start")
    monkeypatch.chdir(ROOT)

    code = up("evn-test", "A100", 60, "NVIDIA A100-SXM4-40GB", commit="HEAD")

    assert code == WRONG_GPU
    assert [call.split()[0] for call in calls(fake_colab)].count("exec") == colab_module.GPU_PROBES
    assert "stop" in [call.split()[0] for call in calls(fake_colab)]


def test_up_accepts_the_gpu_evn_expect_gpu_names(
    fake_colab: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_GPU", "NVIDIA A100-SXM4-80GB")
    monkeypatch.setenv("EVN_EXPECT_GPU", "NVIDIA A100-SXM4-80GB")
    monkeypatch.chdir(ROOT)

    assert colab_module.main(["-s", "evn-test", "up", "--gpu", "A100", "--commit", "HEAD"]) == 0
    monkeypatch.delenv("EVN_EXPECT_GPU")
    assert (
        colab_module.main(["-s", "evn-test", "up", "--gpu", "A100", "--commit", "HEAD"])
        == WRONG_GPU
    )


def test_up_reads_the_gpu_past_the_cli_update_notice(
    fake_colab: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_BANNER", "1")
    monkeypatch.chdir(ROOT)

    code = up("evn-test", "A100", 60, "NVIDIA A100-SXM4-40GB", commit="HEAD")

    assert code == 0
    assert "stop" not in [call.split()[0] for call in calls(fake_colab)]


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


REAL_LISTING = (
    "[evn-gate-52] gpu-a100-s-1abc2def3ghi4 | Hardware: A100 | Shape: Standard | Variant: GPU\n"
    "[?] gpu-t4-s-usw4a1-1qius3kjwbjan | Hardware: T4 | Shape: Standard | Variant: GPU\n"
)


@pytest.fixture
def released(fake_colab: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Endpoints `unassign` was asked to release; the fake stops listing each one."""
    endpoints: list[str] = []

    def unassign(endpoint: str) -> bool:
        endpoints.append(endpoint)
        (fake_colab / f"unassigned-{endpoint}").touch()
        return True

    monkeypatch.setattr(colab_module, "unassign", unassign)
    monkeypatch.setattr(colab_module, "NEW_SETTLE", 2.0)
    monkeypatch.setattr(colab_module, "SETTLE_POLL", 0.1)
    return endpoints


def test_sessions_reads_named_and_unknown_runtimes(monkeypatch: pytest.MonkeyPatch) -> None:
    def listing(*args: str, **kwargs: object) -> CliResult:
        return CliResult(code=0, output=REAL_LISTING)

    monkeypatch.setattr(colab_module, "colab", listing)

    assert sessions() == [
        Listed("evn-gate-52", "gpu-a100-s-1abc2def3ghi4"),
        Listed("?", "gpu-t4-s-usw4a1-1qius3kjwbjan"),
    ]


@pytest.mark.parametrize(
    ("code", "output"), [(1, "boom"), (0, "Traceback (most recent call last):"), (None, "")]
)
def test_sessions_that_cannot_be_read_are_unknown_not_empty(
    monkeypatch: pytest.MonkeyPatch, code: int | None, output: str
) -> None:
    def failing(*args: str, **kwargs: object) -> CliResult:
        return CliResult(code=code, output=output)

    monkeypatch.setattr(colab_module, "colab", failing)

    assert sessions() is None


def test_a_failed_new_stops_the_runtime_it_left_and_exits_nonzero(
    fake_colab: Path, released: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_NEW", "fail")
    monkeypatch.setenv("FAKE_ORPHAN", "1")
    monkeypatch.chdir(ROOT)

    code = up("evn-test", "A100", 60, "NVIDIA A100-SXM4-40GB", commit="HEAD")

    assert code == 1
    assert released == ["orphan-ep"]
    assert sessions() == []


def test_a_failed_new_leaves_an_unknown_runtime_it_did_not_make_alone(
    fake_colab: Path,
    released: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("FAKE_NEW", "fail")
    monkeypatch.setenv("FAKE_ORPHAN", "1")
    monkeypatch.setenv("FAKE_NOTEBOOK", "1")
    monkeypatch.chdir(ROOT)

    code = up("evn-test", "A100", 60, "NVIDIA A100-SXM4-40GB", commit="HEAD")

    assert code == 1
    assert released == ["orphan-ep"]
    assert "evn-colab unassign notebook-ep" in capsys.readouterr().out


def test_down_releases_its_own_runtime_when_stop_leaves_it_unknown(
    fake_colab: Path, released: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_STOP_LEAVES", "1")

    assert down("evn-test") == 0
    assert released == ["ep-evn-test"]


def test_down_reports_an_unknown_runtime_and_exits_nonzero(
    fake_colab: Path,
    released: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("FAKE_NOTEBOOK", "1")

    assert down("evn-test") == 1
    assert released == []
    assert "evn-colab unassign notebook-ep" in capsys.readouterr().out


@pytest.fixture
def quick_reattach(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(colab_module, "REATTACH_POLL", 0.2)
    monkeypatch.setattr(colab_module, "STARTED_GRACE", 2.0)


def test_run_waits_out_a_lost_connection_and_returns_the_command_code(
    fake_colab: Path,
    quick_reattach: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("FAKE_EXEC", "lost")
    monkeypatch.setenv("FAKE_CODE", "3")

    started = time.monotonic()
    code = run_remote("evn-test", "true", timeout=600)

    assert code == 3
    assert time.monotonic() - started < 20
    assert "working\ndone\n" in capsys.readouterr().out


def test_a_command_that_never_started_fails_after_the_grace(
    fake_colab: Path, quick_reattach: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_EXEC", "lost-before-start")

    started = time.monotonic()

    assert run_remote("evn-test", "true", timeout=600) == 1
    assert time.monotonic() - started < 30
    assert [call.split()[0] for call in calls(fake_colab)].count("exec") == 3


def test_a_command_that_never_started_is_sent_again(
    fake_colab: Path, quick_reattach: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_EXEC", "lost-once")

    assert run_remote("evn-test", "true", timeout=600) == 0
    assert [call.split()[0] for call in calls(fake_colab)].count("exec") == 2


def test_a_runtime_gone_after_a_lost_connection_is_lost(
    fake_colab: Path, quick_reattach: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_EXEC", "lost")
    monkeypatch.setenv("FAKE_FINISH_AFTER", "60")
    monkeypatch.setenv("FAKE_STOP_AFTER_LOST", "1")

    assert run_remote("evn-test", "true", timeout=600) == LOST


def test_cli_calls_get_a_long_request_timeout_and_a_ca_bundle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("COLAB_CLI_REQUEST_TIMEOUT", raising=False)
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    env = cli_env()
    assert env["COLAB_CLI_REQUEST_TIMEOUT"] == "600"
    assert Path(env["SSL_CERT_FILE"]).is_file()

    monkeypatch.setenv("COLAB_CLI_REQUEST_TIMEOUT", "5")
    monkeypatch.setenv("SSL_CERT_FILE", "/mine.pem")
    assert (cli_env()["COLAB_CLI_REQUEST_TIMEOUT"], cli_env()["SSL_CERT_FILE"]) == (
        "5",
        "/mine.pem",
    )
