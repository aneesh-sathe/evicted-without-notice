"""evn-colab: run the pinned GPU environment on a Colab runtime through the official Colab CLI.

`up` provisions a runtime, uploads the committed tree and installs the locked `gpu` group there.
`run` executes a shell command in that checkout and exits with the command's own exit code.
`fetch` downloads a file, `down` stops the runtime, and `idle-stop` stops it once idle.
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

from evn.infra.idle import IdleWatch

REMOTE_ROOT = "/content/evn"
EXIT_MARKER = "EVN_EXIT="
LOCKS = Path(".colab")
"""Run locks for idle-stop, one per session, relative to the repo root."""
CLI_DEADLINE = 1800
"""Seconds before a provisioning, upload, download or stop call is killed."""
BUSY_UTILIZATION = 5
"""GPU utilization (percent) at or above which a runtime counts as busy."""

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
    """None when the call outlived its deadline and was killed."""
    output: str


def colab(
    *args: str, stdin: str | None = None, deadline: float | None = None, echo: bool = True
) -> CliResult:
    """Run the Colab CLI and kill it if it outlives the deadline.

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
    code: int | None
    try:
        code = process.wait(timeout=deadline)
    except subprocess.TimeoutExpired:
        code = None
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


def remote_exit_code(output: str) -> int:
    """The exit code a remote command reported, or 1 when it never reported one."""
    codes = re.findall(rf"^{EXIT_MARKER}(-?\d+)$", output, flags=re.MULTILINE)
    return int(codes[-1]) if codes else 1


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


def run_remote(session: str, command: str, timeout: float) -> int:
    script = REMOTE_SCRIPT.format(command=command, marker=EXIT_MARKER)
    with RunLock(LOCKS / f"{session}.run"):
        result = colab(
            "exec", "-s", session, "--timeout", str(timeout), stdin=script, deadline=timeout + 120
        )
    return remote_exit_code(result.output)


def up(session: str, gpu: str, timeout: float) -> int:
    tracked = ["git", "status", "--porcelain", "--untracked-files=no"]
    if subprocess.run(tracked, capture_output=True, text=True).stdout:
        raise SystemExit("evn-colab uploads the committed tree; commit or stash changes first")
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    checked("new", "-s", session, "--gpu", gpu)
    with tempfile.TemporaryDirectory() as scratch:
        archive = Path(scratch) / "evn.tar.gz"
        subprocess.run(
            ["git", "archive", "--format=tar.gz", "-o", str(archive), "HEAD"], check=True
        )
        checked("upload", "-s", session, str(archive), "/content/evn.tar.gz")
    print(f"evn-colab: uploaded commit {commit}; installing the gpu group", flush=True)
    return run_remote(session, SETUP + f"echo {commit} > {REMOTE_ROOT}/COMMIT\n", timeout)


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
    execute = commands.add_parser("run", help="run a shell command in the remote checkout")
    execute.add_argument("--timeout", type=float, default=7200)
    execute.add_argument("cmd", nargs=argparse.REMAINDER, help="command, after --")
    fetch = commands.add_parser("fetch", help="download a file from the remote checkout")
    fetch.add_argument("remote")
    fetch.add_argument("local")
    commands.add_parser("down", help="stop the runtime")
    idle = commands.add_parser("idle-stop", help="stop the runtime after an idle window")
    idle.add_argument("--idle-minutes", type=float, default=20)
    idle.add_argument("--poll-seconds", type=float, default=60)
    args = parser.parse_args(argv)

    if args.command == "up":
        return up(args.session, args.gpu, args.timeout)
    if args.command == "run":
        command = args.cmd[1:] if args.cmd[:1] == ["--"] else args.cmd
        if not command:
            parser.error("run needs a command after --")
        return run_remote(args.session, f"cd {REMOTE_ROOT} && {shlex.join(command)}", args.timeout)
    if args.command == "fetch":
        checked("download", "-s", args.session, f"{REMOTE_ROOT}/{args.remote}", args.local)
        return 0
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
