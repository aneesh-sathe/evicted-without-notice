"""evn-colab: run the pinned GPU environment on a Colab runtime through the official Colab CLI.

`up` provisions a runtime, refuses it unless it has the study's GPU, uploads a committed tree and
installs the locked `gpu` group there. `run` executes a shell command in that checkout and exits
with the command's own exit code. With `--sync`, `run` also copies a grid's records to the Mac
while the command runs, and exits with 75 if the runtime disappears. `push` uploads those records
to a new runtime so the grid can resume there. `fetch` downloads a file, `down` stops the runtime,
and `idle-stop` stops it once idle.

A failed `new` can leave a runtime assigned with no local record, listed as `[?]` by `colab
sessions`, which `colab stop` can't reach. `up` and `down` stop every runtime they can prove is
theirs, through `unassign`, and exit nonzero while any runtime is still listed (#65). When `exec`
loses its connection, the command keeps running on the runtime, and `run` waits for its exit file.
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
CONNECTION_LOST = "RuntimeError: Connection was lost."
"""What `colab exec` prints when its websocket drops, after which it can hang (#65)."""
RUNS = "/content/evn-runs"
"""Where each remote command leaves its log and exit-code file, for `run` to read after a lost
connection."""
REATTACH_POLL = 30.0
"""Seconds between checks for a command's exit file after a lost connection."""
STARTED_GRACE = 300.0
"""Seconds after a lost connection for the command's log to appear before `run` decides the
command never started."""
SENDS = 3
"""Tries at sending a command whose connection drops before it starts. On 2026-11-17 a grid's
exec lost its connection before the command started, and the gate script stopped a good A100."""
NEW_SETTLE = 300.0
"""Seconds `up` watches `colab sessions` after a failed `new` for a runtime it left assigned."""
SETTLE_POLL = 15.0
SESSION_LINE = re.compile(r"^\[(?P<name>[^\]]+)\] (?P<endpoint>\S+) \| Hardware: ", re.MULTILINE)
"""One `colab sessions` line: `[name] endpoint | Hardware: ...`, with name `?` for a runtime the
CLI has no local record of."""
NO_SESSIONS = "No active sessions found on server."

REMOTE_SCRIPT = """\
import os, subprocess
os.makedirs({runs!r}, exist_ok=True)
log = open({log!r}, "w", buffering=1)
process = subprocess.Popen(
    {command!r}, shell=True, executable="/bin/bash",
    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
)
for line in process.stdout:
    print(line, end="", flush=True)
    log.write(line)
code = process.wait()
log.close()
with open({exit_file!r} + ".tmp", "w") as done:
    done.write(str(code))
os.replace({exit_file!r} + ".tmp", {exit_file!r})
print("{marker}" + str(code), flush=True)
"""
"""Runs a shell command in the kernel. Its log and exit-code file outlive a lost connection."""

SETUP = f"""\
set -euo pipefail
rm -rf {REMOTE_ROOT} && mkdir -p {REMOTE_ROOT}
tar -xzf /content/evn.tar.gz -C {REMOTE_ROOT}
command -v uv >/dev/null || pip install --quiet uv
cd {REMOTE_ROOT}
uv sync --frozen --group gpu
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
"""


@dataclass(frozen=True)
class CliResult:
    code: int | None
    """None when the call outlived its deadline, was cancelled or lost its connection, and was
    killed."""
    output: str
    lost: bool = False
    """The call printed CONNECTION_LOST and was killed at once."""


def cli_env() -> dict[str, str]:
    """The caller's environment with the two settings every CLI call needs, unless already set.

    A slow A100 assign outlives the CLI's 120-second request timeout, and uv's Python on macOS
    has no CA store, so `exec` fails its websocket handshake without certifi's bundle (#65).
    """
    env = dict(os.environ)
    env.setdefault("COLAB_CLI_REQUEST_TIMEOUT", "600")
    if "SSL_CERT_FILE" not in env:
        import certifi

        if Path(certifi.where()).is_file():
            env["SSL_CERT_FILE"] = certifi.where()
    return env


def colab(
    *args: str,
    stdin: str | None = None,
    deadline: float | None = None,
    echo: bool = True,
    cancel: threading.Event | None = None,
) -> CliResult:
    """Run the Colab CLI and kill it if it outlives the deadline, `cancel` is set, or it reports a
    lost connection.

    The CLI can hang after its websocket drops, ignoring its own --timeout, so every call
    here carries a wall-clock deadline. `EVN_COLAB_CLI` names another CLI with the same commands,
    such as `evn-ssh-cli` for a rented machine.
    """
    process = subprocess.Popen(
        [*shlex.split(os.environ.get("EVN_COLAB_CLI", "colab")), *args],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
        env=cli_env(),
    )
    assert process.stdin is not None and process.stdout is not None
    stdout = process.stdout
    lines: list[str] = []
    lost = threading.Event()

    def read() -> None:
        for line in stdout:
            if echo:
                print(line, end="", flush=True)
            lines.append(line)
            if line.strip() == CONNECTION_LOST:
                lost.set()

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
                cancelled = (cancel is not None and cancel.is_set()) or lost.is_set()
                if cancelled or (end is not None and time.monotonic() >= end):
                    break
    except BaseException:
        os.killpg(process.pid, signal.SIGKILL)
        raise
    if code is None:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
    reader.join(timeout=5)
    return CliResult(code=code, output="".join(lines), lost=lost.is_set())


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


@dataclass(frozen=True)
class RemoteCommand:
    """A shell command wrapped for the kernel, and where it leaves its log and exit code."""

    script: str
    log: str
    exit_file: str


def remote_command(session: str, command: str) -> RemoteCommand:
    token = f"{session}-{datetime.now(UTC):%Y%m%dT%H%M%S%f}-{os.getpid()}"
    log, exit_file = f"{RUNS}/{token}.log", f"{RUNS}/{token}.exit"
    script = REMOTE_SCRIPT.format(
        command=command, marker=EXIT_MARKER, runs=RUNS, log=log, exit_file=exit_file
    )
    return RemoteCommand(script, log, exit_file)


def reattach(
    session: str, remote: RemoteCommand, until: float, gone: threading.Event | None
) -> int | None:
    """After a lost connection, wait for the still-running command's exit file and return its code.

    Polls with `download`, which works while `exec` holds the kernel; a fresh `exec` would queue
    behind the command. Returns None if the command's log never appears, so it never started, 1 if
    `until` passes, and LOST if the runtime disappears.
    """
    print(f"evn-colab: lost the connection to {session}; waiting for the command there", flush=True)
    started_by = time.monotonic() + STARTED_GRACE
    started = False
    with tempfile.TemporaryDirectory() as scratch:
        exit_file, log = Path(scratch) / "exit", Path(scratch) / "log"
        while True:
            if download(session, remote.exit_file, exit_file):
                code = int(exit_file.read_text().strip())
                if download(session, remote.log, log):
                    print("evn-colab: the command's whole output, from the runtime:", flush=True)
                    print(log.read_text(), end="", flush=True)
                print(f"evn-colab: the command exited with {code}", flush=True)
                return code
            started = started or download(session, remote.log, log)
            now = time.monotonic()
            if not started and now >= started_by:
                print(f"evn-colab: the command never started on {session}", flush=True)
                return None
            if (gone is not None and gone.is_set()) or not session_exists(session):
                print(f"evn-colab: session {session} is gone", flush=True)
                return LOST
            if now >= until:
                print("evn-colab: the command outlived its timeout", flush=True)
                return 1
            time.sleep(REATTACH_POLL)


def remote_exit_code(output: str) -> int:
    """The exit code a remote command reported, or 1 when it never reported one."""
    codes = re.findall(rf"^{EXIT_MARKER}(-?\d+)$", output, flags=re.MULTILINE)
    return int(codes[-1]) if codes else 1


CLI_LINE = "[colab] "
"""The CLI's own lines, such as the update notice CLI 0.7.5 prints on every call once 0.8.0 is out
(2026-11-11). They share the exec output with the remote command's."""


def remote_lines(output: str) -> list[str]:
    """What a remote command printed, without the CLI's own lines, the exit marker or blanks."""
    return [
        line.strip()
        for line in output.splitlines()
        if line.strip() and not line.startswith((EXIT_MARKER, CLI_LINE))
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
    remote = remote_command(session, command)
    until = time.monotonic() + timeout + 120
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
        gone = loop.gone if loop is not None else None
        code: int | None = None
        for _ in range(SENDS):
            result = colab(
                "exec",
                "-s",
                session,
                "--timeout",
                str(timeout),
                stdin=remote.script,
                deadline=timeout + 120,
                cancel=gone,
            )
            if not result.lost or EXIT_MARKER in result.output:
                code = remote_exit_code(result.output)
                break
            code = reattach(session, remote, until, gone)
            if code is not None:
                break
            remote = remote_command(session, command)
        if code is None:
            print(f"evn-colab: the command never started in {SENDS} tries", flush=True)
            code = 1
    if loop is None or sync is None:
        return code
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
    return code


GPU_PROBES = 5
"""Tries at reading a fresh runtime's GPU. On 2026-11-17 the probe lost its connection on two fresh
A100s in a row, and `up` stopped both; on two more, 1 of 8 probes lost it and the next answered.
On 2026-11-24 three probes in a row lost it. On 2026-11-28 the first probe died in an SSL error
instead, which `up` read as no GPU, so it stopped a good A100 that had taken an hour to get."""
GPU_PROBE_PAUSE = 30.0
"""Seconds between GPU probes, so a runtime still coming up gets time to answer."""


def assigned_gpu(session: str) -> str:
    """The GPU name nvidia-smi reports on the runtime, or "" if it reports none.

    A probe that doesn't answer, whether its connection was lost or the CLI failed some other
    way, is tried again after a pause. An answer naming another GPU is final."""
    query = "nvidia-smi --query-gpu=name --format=csv,noheader"
    for probe in range(GPU_PROBES):
        if probe:
            time.sleep(GPU_PROBE_PAUSE)
        script = remote_command(session, query).script
        result = colab("exec", "-s", session, "--timeout", "300", stdin=script, deadline=420)
        lines = remote_lines(result.output)
        if remote_exit_code(result.output) == 0 and lines:
            return lines[0]
    return ""


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def up(session: str, gpu: str, timeout: float, expect_gpu: str, commit: str | None) -> int:
    if commit is None:
        if git("status", "--porcelain", "--untracked-files=no"):
            raise SystemExit("evn-colab uploads the committed tree; commit or stash changes first")
        commit = "HEAD"
    commit = git("rev-parse", "--verify", f"{commit}^{{commit}}").strip()
    before = sessions()
    created = colab("new", "-s", session, "--gpu", gpu, deadline=CLI_DEADLINE)
    if created.code != 0:
        reason = "timed out" if created.code is None else f"exited with {created.code}"
        print(f"evn-colab: colab new {reason}", flush=True)
        after_failed_new(before)
        return 1
    assigned = assigned_gpu(session)
    if assigned != expect_gpu:
        print(
            f"evn-colab: Colab assigned {assigned or 'no GPU'}, not {expect_gpu}; "
            f"stopping {session}",
            flush=True,
        )
        down(session)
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


@dataclass(frozen=True)
class Listed:
    """One runtime that `colab sessions` lists."""

    name: str
    """The session name, or `?` for a runtime the CLI has no local record of."""
    endpoint: str


def sessions() -> list[Listed] | None:
    """Every runtime `colab sessions` lists, or None if the call fails or prints neither a session
    line nor the no-sessions message. None never means no runtimes."""
    result = colab("sessions", deadline=120, echo=False)
    if result.code != 0:
        return None
    listed = [Listed(m["name"], m["endpoint"]) for m in SESSION_LINE.finditer(result.output)]
    if not listed and NO_SESSIONS not in result.output:
        return None
    return listed


def session_exists(session: str) -> bool:
    """Whether the Colab backend still lists the session; assumes yes if it can't tell."""
    listed = sessions()
    return listed is None or any(one.name == session for one in listed)


UNASSIGN = "import sys; from colab_cli.common import state; state.client.unassign(sys.argv[1])"
"""How `colab stop` releases a runtime once it has found the session's endpoint (CLI 0.7.5)."""


def unassign(endpoint: str) -> bool:
    """Release a runtime by its endpoint. `colab stop` can't reach a `[?]` runtime: it looks the
    session up in local state, finds none, and exits 0 with the runtime still assigned."""
    try:
        done = subprocess.run(
            [sys.executable, "-c", UNASSIGN, endpoint],
            env=cli_env(),
            capture_output=True,
            text=True,
            timeout=300,
        )
    except subprocess.TimeoutExpired:
        print(f"evn-colab: unassigning {endpoint} timed out", flush=True)
        return False
    if done.returncode != 0:
        print(f"evn-colab: unassigning {endpoint} failed: {done.stderr.strip()}", flush=True)
    return done.returncode == 0


def release(one: Listed) -> None:
    print(f"evn-colab: stopping [{one.name}] {one.endpoint}", flush=True)
    if one.name == "?":
        unassign(one.endpoint)
    else:
        colab("stop", "-s", one.name, deadline=CLI_DEADLINE)


def still_listed(mine: set[str]) -> int:
    """Release every listed runtime whose endpoint is in `mine`, then report every runtime still
    listed with the command that stops it. Returns 0 only when `colab sessions` lists none.

    Only `mine` is stopped: a `[?]` runtime may be a notebook open in the browser.
    """
    listed = sessions()
    if listed is not None and any(one.endpoint in mine for one in listed):
        for one in listed:
            if one.endpoint in mine:
                release(one)
        listed = sessions()
    if listed is None:
        print("evn-colab: couldn't list sessions; check `colab sessions` by hand", flush=True)
        return 1
    for one in listed:
        if one.name == "?":
            how = f"evn-colab unassign {one.endpoint}`, unless it is a notebook you have open"
        else:
            how = f"evn-colab -s {one.name} down`"
        print(f"evn-colab: [{one.name}] {one.endpoint} is still assigned; stop it with `{how}")
    return 1 if listed else 0


def after_failed_new(before: list[Listed] | None) -> None:
    """Watch for a runtime the failed `new` left assigned, stop it, and report what is listed.

    A runtime counts as this `new`'s only if its endpoint wasn't listed just before it.
    """
    if before is None:
        print("evn-colab: couldn't list sessions before new, so none counts as its", flush=True)
        still_listed(set())
        return
    known = {one.endpoint for one in before}
    settle_by = time.monotonic() + NEW_SETTLE
    while True:
        mine = {one.endpoint for one in sessions() or [] if one.endpoint not in known}
        if mine or time.monotonic() >= settle_by:
            break
        time.sleep(SETTLE_POLL)
    still_listed(mine)


def down(session: str) -> int:
    """Stop the session, release its runtime if it is still listed under any name, and report
    every runtime still listed. Returns 0 only when the stop worked and none is listed."""
    mine = {one.endpoint for one in sessions() or [] if one.name == session}
    stopped = colab("stop", "-s", session, deadline=CLI_DEADLINE)
    if stopped.code != 0:
        print(f"evn-colab: colab stop failed for {session}", flush=True)
    listed = still_listed(mine)
    return 1 if stopped.code != 0 else listed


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
    script = remote_command(session, command).script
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
        "--expect-gpu",
        default=os.environ.get("EVN_EXPECT_GPU", GPU_TYPE),
        help="refuse and stop a runtime with any other GPU (default EVN_EXPECT_GPU, else the pin)",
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
    commands.add_parser("down", help="stop the runtime and check that none is left assigned")
    release_one = commands.add_parser(
        "unassign", help="release a runtime by endpoint, such as one `colab sessions` shows as [?]"
    )
    release_one.add_argument("endpoint")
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
        return down(args.session)
    if args.command == "unassign":
        return 0 if unassign(args.endpoint) else 1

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
