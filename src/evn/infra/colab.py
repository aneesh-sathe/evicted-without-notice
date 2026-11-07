"""evn-colab: run the pinned GPU environment on a Colab runtime through the official Colab CLI.

`up` provisions a runtime, refuses it unless it has the study's GPU, uploads a committed tree and
installs the locked `gpu` group there. `run` executes a shell command in that checkout and exits
with the command's own exit code. With `--sync`, `run` also copies a grid's records to the Mac
while the command runs, and exits with 75 if the runtime disappears. `push` uploads those records
to a new runtime so the grid can resume there. `fetch` downloads a file, `down` stops the runtime,
and `idle-stop` stops it once idle.
"""

import argparse
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import TracebackType

from evn.harness.pins import GPU_TYPE
from evn.infra.idle import IdleWatch
from evn.infra.sync import Poll, SyncReader, pack

REMOTE_ROOT = "/content/evn"
EXIT_MARKER = "EVN_EXIT="
LOCKS = Path(".colab")
"""Run locks for idle-stop, one per session, relative to the repo root."""
CLI_DEADLINE = 1800
"""Seconds before a provisioning, upload, download or stop call is killed."""
BUSY_UTILIZATION = 5
"""GPU utilization (percent) at or above which a runtime counts as busy."""
WRONG_GPU = 3
"""`up` exit code when Colab assigned a GPU other than the expected one."""
LOST = 75
"""`run --sync` exit code when the runtime disappeared while the command ran."""
DOWNLOAD_FAILED = "Download failed"
"""`colab download` prints this and still exits 0 when the remote file is missing."""

REMOTE_SCRIPT = """\
import subprocess
process = subprocess.Popen(
    {command!r}, shell=True, executable="/bin/bash",
    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
)
for line in process.stdout:
    print(line, end="", flush=True)
print("{marker}" + str(process.wait()), flush=True)
"""

SETUP = f"""\
set -euo pipefail
rm -rf {REMOTE_ROOT} && mkdir -p {REMOTE_ROOT}
tar -xzf /content/evn.tar.gz -C {REMOTE_ROOT}
pip install --quiet uv
cd {REMOTE_ROOT}
uv sync --frozen --group gpu
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
"""


@dataclass(frozen=True)
class CliResult:
    code: int | None
    """None when the call outlived its deadline, or was cancelled, and was killed."""
    output: str


def colab(
    *args: str,
    stdin: str | None = None,
    deadline: float | None = None,
    echo: bool = True,
    cancel: threading.Event | None = None,
) -> CliResult:
    """Run the Colab CLI and kill it if it outlives the deadline or `cancel` is set.

    The CLI can hang after its websocket drops, ignoring its own --timeout, so every call
    here carries a wall-clock deadline.
    """
    process = subprocess.Popen(
        ["colab", *args],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    assert process.stdin is not None and process.stdout is not None
    stdout = process.stdout
    lines: list[str] = []

    def read() -> None:
        for line in stdout:
            if echo:
                print(line, end="", flush=True)
            lines.append(line)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    process.stdin.write(stdin or "")
    process.stdin.close()
    end = None if deadline is None else time.monotonic() + deadline
    code: int | None = None
    try:
        while True:
            try:
                code = process.wait(timeout=0.5)
                break
            except subprocess.TimeoutExpired:
                cancelled = cancel is not None and cancel.is_set()
                if cancelled or (end is not None and time.monotonic() >= end):
                    break
    except BaseException:
        os.killpg(process.pid, signal.SIGKILL)
        raise
    if code is None:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
    reader.join(timeout=5)
    return CliResult(code=code, output="".join(lines))


def checked(*args: str) -> str:
    result = colab(*args, deadline=CLI_DEADLINE)
    if result.code != 0:
        reason = "timed out" if result.code is None else f"exited with {result.code}"
        raise SystemExit(f"evn-colab: colab {args[0]} {reason}")
    return result.output


def download(session: str, remote: str, local: Path) -> bool:
    """Download one remote file; True only if it arrived, whatever the CLI's exit code says."""
    local.unlink(missing_ok=True)
    result = colab("download", "-s", session, remote, str(local), deadline=300, echo=False)
    return result.code == 0 and DOWNLOAD_FAILED not in result.output and local.exists()


def remote_exit_code(output: str) -> int:
    """The exit code a remote command reported, or 1 when it never reported one."""
    codes = re.findall(rf"^{EXIT_MARKER}(-?\d+)$", output, flags=re.MULTILINE)
    return int(codes[-1]) if codes else 1


def remote_lines(output: str) -> list[str]:
    """What a remote command printed, without the exit marker or blank lines."""
    return [
        line.strip()
        for line in output.splitlines()
        if line.strip() and not line.startswith(EXIT_MARKER)
    ]


class RunLock:
    """Marks a remote job in flight for idle-stop by holding this process's PID in a file."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def __enter__(self) -> "RunLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(f"{os.getpid()}\n")
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.path.unlink(missing_ok=True)


def job_in_flight(lock: Path) -> bool:
    """True while the process named in the lock file is alive."""
    try:
        os.kill(int(lock.read_text().strip()), 0)
    except PermissionError:
        return True
    except (OSError, ValueError):
        return False
    return True


def stop_when_idle(
    *,
    session: str,
    idle_after: timedelta,
    exists: Callable[[], bool],
    probe: Callable[[], bool],
    stop: Callable[[], None],
    now: Callable[[], datetime],
    sleep: Callable[[], None],
    log: Callable[[str], None],
) -> None:
    """Poll until the runtime has been idle for idle_after, then stop it exactly once."""
    watch = IdleWatch(idle_after=idle_after)
    while True:
        if not exists():
            log(f"evn-colab: session {session} is already gone")
            return
        busy = probe()
        moment = now()
        if watch.should_stop(moment, busy):
            log(f"evn-colab: session {session} idle for {watch.idle_for(moment)}; stopping it")
            stop()
            return
        sleep()


def next_poll(previous: float, every: float, now: float) -> float:
    """When the next poll starts: one interval after the last start, or now if a slow poll ran
    past that, so a slow poll is followed by one poll rather than a burst of catch-up polls."""
    return max(previous + every, now)


class SyncLoop:
    """Polls a runtime's sync files on a fixed cadence and notices when the runtime is gone.

    Polls start every `every` seconds, measured start to start, so a record finished before a
    poll starts reaches the Mac within one interval. The runtime counts as gone once `colab
    sessions` stops listing it: after `colab stop` a running exec can keep streaming for a minute.
    """

    def __init__(
        self,
        reader: SyncReader,
        *,
        every: float,
        alive: Callable[[], bool],
        log: Callable[[str], None],
    ) -> None:
        self.reader = reader
        self.every = every
        self.alive = alive
        self.log = log
        self.gone = threading.Event()
        """Set when the runtime disappears; `run` cancels its exec on it."""
        self.error: Exception | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join()

    def poll(self) -> Poll:
        result = self.reader.poll()
        missing = "" if result.fetched else ", sync files not there yet"
        self.log(
            f"poll: {result.new_records} new, {result.total_records} records, "
            f"{result.batches} batches{missing}"
        )
        return result

    def _loop(self) -> None:
        start = time.monotonic()
        while not self._stop.is_set():
            try:
                self.poll()
            except Exception as error:
                self.error = error
                self.log(f"sync stopped: {error}")
                return
            if not self.alive():
                self.log("the runtime is gone")
                self.gone.set()
                return
            start = next_poll(start, self.every, time.monotonic())
            self._stop.wait(max(0.0, start - time.monotonic()))


@dataclass(frozen=True)
class SyncTarget:
    remote: str
    """The grid's output directory, relative to the remote checkout."""
    local: Path
    every: float


def sync_log(local: Path) -> Callable[[str], None]:
    path = local / "sync-log.txt"

    def log(line: str) -> None:
        stamped = f"{datetime.now(UTC).isoformat(timespec='milliseconds')} {line}"
        print(f"evn-colab sync: {stamped}", flush=True)
        with path.open("a") as file:
            file.write(stamped + "\n")

    return log


def run_remote(session: str, command: str, timeout: float, sync: SyncTarget | None = None) -> int:
    script = REMOTE_SCRIPT.format(command=command, marker=EXIT_MARKER)
    loop = None
    if sync is not None:
        sync.local.mkdir(parents=True, exist_ok=True)
        sync_dir = f"{REMOTE_ROOT}/{sync.remote}/sync"

        def fetch(name: str, local: Path) -> bool:
            return download(session, f"{sync_dir}/{name}", local)

        loop = SyncLoop(
            SyncReader(sync.local, fetch),
            every=sync.every,
            alive=lambda: session_exists(session),
            log=sync_log(sync.local),
        )
    with RunLock(LOCKS / f"{session}.run"):
        if loop is not None:
            loop.start()
        result = colab(
            "exec",
            "-s",
            session,
            "--timeout",
            str(timeout),
            stdin=script,
            deadline=timeout + 120,
            cancel=loop.gone if loop is not None else None,
        )
    if loop is None or sync is None:
        return remote_exit_code(result.output)
    loop.stop()
    if loop.gone.is_set():
        print(f"evn-colab: session {session} is gone; synced records are in {sync.local}")
        return LOST
    try:
        if loop.error is None:
            loop.poll()
    except Exception as error:
        loop.error = error
    if loop.error is not None:
        print(f"evn-colab: syncing failed: {loop.error}", flush=True)
        return 1
    return remote_exit_code(result.output)


def assigned_gpu(session: str) -> str:
    """The GPU name nvidia-smi reports on the runtime, or "" if it reports none."""
    query = "nvidia-smi --query-gpu=name --format=csv,noheader"
    script = REMOTE_SCRIPT.format(command=query, marker=EXIT_MARKER)
    result = colab("exec", "-s", session, "--timeout", "300", stdin=script, deadline=420)
    lines = remote_lines(result.output)
    return lines[0] if remote_exit_code(result.output) == 0 and lines else ""


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def up(session: str, gpu: str, timeout: float, expect_gpu: str, commit: str | None) -> int:
    if commit is None:
        if git("status", "--porcelain", "--untracked-files=no"):
            raise SystemExit("evn-colab uploads the committed tree; commit or stash changes first")
        commit = "HEAD"
    commit = git("rev-parse", "--verify", f"{commit}^{{commit}}").strip()
    checked("new", "-s", session, "--gpu", gpu)
    assigned = assigned_gpu(session)
    if assigned != expect_gpu:
        print(
            f"evn-colab: Colab assigned {assigned or 'no GPU'}, not {expect_gpu}; "
            f"stopping {session}",
            flush=True,
        )
        checked("stop", "-s", session)
        return WRONG_GPU
    with tempfile.TemporaryDirectory() as scratch:
        archive = Path(scratch) / "evn.tar.gz"
        subprocess.run(
            ["git", "archive", "--format=tar.gz", "-o", str(archive), commit], check=True
        )
        checked("upload", "-s", session, str(archive), "/content/evn.tar.gz")
    print(f"evn-colab: uploaded commit {commit}; installing the gpu group", flush=True)
    return run_remote(session, SETUP + f"echo {commit} > {REMOTE_ROOT}/COMMIT\n", timeout)


def push(session: str, local: Path, remote: str, timeout: float) -> int:
    """Upload a synced grid directory into the remote checkout, for a resume there."""
    if not (local / "manifest.json").exists():
        raise SystemExit(f"evn-colab: {local} has no manifest.json to push")
    with tempfile.TemporaryDirectory() as scratch:
        archive = Path(scratch) / "push.tar.gz"
        archive.write_bytes(pack(local))
        checked("upload", "-s", session, str(archive), "/content/evn-push.tar.gz")
    target = shlex.quote(f"{REMOTE_ROOT}/{remote}")
    unpack = (
        f"mkdir -p {target} && tar -xzf /content/evn-push.tar.gz -C {target} "
        f"&& rm /content/evn-push.tar.gz && ls {target}/records | wc -l"
    )
    return run_remote(session, unpack, timeout)


def session_exists(session: str) -> bool:
    """Whether the Colab backend still lists the session; assumes yes if it can't tell."""
    result = colab("sessions", deadline=120, echo=False)
    if result.code != 0:
        return True
    return f"[{session}] " in result.output


def gpu_busy(session: str) -> bool:
    """Busy while an evn-colab job is in flight or the GPU is in use.

    A probe that gets no answer counts as idle: an unreachable runtime only spends credits.
    """
    if job_in_flight(LOCKS / f"{session}.run"):
        return True
    command = (
        "nvidia-smi --query-gpu=utilization.gpu --format=csv,noheader,nounits && "
        "echo PIDS && nvidia-smi --query-compute-apps=pid --format=csv,noheader"
    )
    script = REMOTE_SCRIPT.format(command=command, marker=EXIT_MARKER)
    result = colab("exec", "-s", session, "--timeout", "60", stdin=script, deadline=120, echo=False)
    if result.code is None or remote_exit_code(result.output) != 0:
        print("evn-colab: probe got no answer; counting the runtime as idle", flush=True)
        return False
    utilization, _, pids = result.output.partition("PIDS")
    numbers = [int(value) for value in re.findall(r"^\s*(\d+)\s*$", utilization, re.MULTILINE)]
    processes = [line for line in pids.splitlines() if line.strip().isdigit()]
    return bool(processes) or any(value >= BUSY_UTILIZATION for value in numbers)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evn-colab", description=__doc__)
    parser.add_argument("--session", "-s", default="evn")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("up", help="provision a runtime and install the gpu group")
    start.add_argument("--gpu", default="A100")
    start.add_argument("--timeout", type=float, default=1800)
    start.add_argument(
        "--expect-gpu", default=GPU_TYPE, help="refuse and stop a runtime with any other GPU"
    )
    start.add_argument("--commit", help="upload this commit instead of a clean HEAD")
    execute = commands.add_parser("run", help="run a shell command in the remote checkout")
    execute.add_argument("--timeout", type=float, default=7200)
    execute.add_argument(
        "--sync",
        nargs=2,
        metavar=("REMOTE_OUT", "LOCAL_OUT"),
        help="copy the grid in REMOTE_OUT to LOCAL_OUT while the command runs",
    )
    execute.add_argument("--sync-seconds", type=float, default=60)
    execute.add_argument("cmd", nargs=argparse.REMAINDER, help="command, after --")
    fetch = commands.add_parser("fetch", help="download a file from the remote checkout")
    fetch.add_argument("remote")
    fetch.add_argument("local")
    send = commands.add_parser("push", help="upload a synced grid directory to the checkout")
    send.add_argument("local", type=Path)
    send.add_argument("remote")
    send.add_argument("--timeout", type=float, default=1800)
    commands.add_parser("down", help="stop the runtime")
    idle = commands.add_parser("idle-stop", help="stop the runtime after an idle window")
    idle.add_argument("--idle-minutes", type=float, default=20)
    idle.add_argument("--poll-seconds", type=float, default=60)
    args = parser.parse_args(argv)

    if args.command == "up":
        return up(args.session, args.gpu, args.timeout, args.expect_gpu, args.commit)
    if args.command == "run":
        command = args.cmd[1:] if args.cmd[:1] == ["--"] else args.cmd
        if not command:
            parser.error("run needs a command after --")
        sync = None
        if args.sync:
            sync = SyncTarget(args.sync[0], Path(args.sync[1]), args.sync_seconds)
        remote_command = f"cd {REMOTE_ROOT} && {shlex.join(command)}"
        return run_remote(args.session, remote_command, args.timeout, sync)
    if args.command == "fetch":
        if not download(args.session, f"{REMOTE_ROOT}/{args.remote}", Path(args.local)):
            print(f"evn-colab: {args.remote} did not download", file=sys.stderr)
            return 1
        return 0
    if args.command == "push":
        return push(args.session, args.local, args.remote, args.timeout)
    if args.command == "down":
        checked("stop", "-s", args.session)
        return 0

    def stop() -> None:
        checked("stop", "-s", args.session)

    stop_when_idle(
        session=args.session,
        idle_after=timedelta(minutes=args.idle_minutes),
        exists=lambda: session_exists(args.session),
        probe=lambda: gpu_busy(args.session),
        stop=stop,
        now=lambda: datetime.now(UTC),
        sleep=lambda: time.sleep(args.poll_seconds),
        log=lambda line: print(f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ} {line}", flush=True),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
