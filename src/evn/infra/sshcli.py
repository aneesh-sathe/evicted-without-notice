"""evn-ssh-cli: the Colab CLI commands evn-colab uses, on a rented GPU machine over SSH.

With `EVN_COLAB_CLI=evn-ssh-cli`, evn-colab drives the machine at `EVN_SSH_HOST` instead of a
Colab runtime, so every gate script runs unchanged: its GPU check, upload, run, lost-connection
reattach, sync, fetch and `down`. Only the six commands evn-colab calls are implemented.

- `new -s NAME --gpu G` starts the machine if `EVN_SSH_START` is set, waits for SSH, makes
  `/content` writable and records the session.
- `exec -s NAME --timeout T` runs the Python on stdin on the machine, detached under `nohup`
  so it outlives a dropped connection, as a Colab kernel does, and streams its output. A dropped
  connection prints the Colab CLI's lost-connection line, so evn-colab reattaches through the
  command's exit file.
- `upload` and `download` copy one file with scp. A missing remote file prints the Colab CLI's
  "Download failed" and exits 0, as the Colab CLI does.
- `stop -s NAME` ends the session and runs `EVN_SSH_STOP` if set. Without it the machine keeps
  billing, and the person who rented it stops it.
- `sessions` lists the open sessions in the Colab CLI's format.

Environment: `EVN_SSH_HOST` (user@host), `EVN_SSH_PORT` (default 22), `EVN_SSH_KEY` (a private
key file; otherwise ssh's agent and config), `EVN_SSH_START` and `EVN_SSH_STOP` (local shell
commands). For a RunPod pod set `EVN_RUNPOD_POD` instead of the host and the start and stop
commands: `new` starts the pod and reads its SSH endpoint from the API, and `stop` stops it, so the
EXIT trap's `down` ends GPU billing (`evn.infra.runpod`). Sessions are recorded in
`.colab/ssh-sessions` and the machine's host key in `.colab/known_hosts`, both relative to the repo
root and ignored by git.
"""

import fcntl
import os
import shlex
import subprocess
import sys
import time
import uuid

from evn.infra import runpod
from evn.infra.colab import CONNECTION_LOST, DOWNLOAD_FAILED, LOCKS, NO_SESSIONS

STATE = LOCKS / "ssh-sessions"
KNOWN_HOSTS = LOCKS / "known_hosts"
ENDPOINT = LOCKS / "ssh-endpoint"
"""`user@host port` of a RunPod pod, written by `new` from the API, since a restarted pod can come
back with a new IP and port."""
"""The rented machine's host key, kept beside the run locks so nothing writes to ~/.ssh."""
START_WAIT = 900.0
"""Seconds `new` waits for SSH after `EVN_SSH_START`."""
START_POLL = 15.0
LOST_EXIT = 255
"""ssh's exit code when the connection fails or drops."""

PREPARE = """\
set -e
mkdir -p /content 2>/dev/null || { sudo -n mkdir -p /content && sudo -n chown "$(id -u)" /content; }
test -w /content
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
"""
"""Makes the remote checkout's parent writable, since REMOTE_ROOT and the run logs live under it,
and installs uv with its official installer when the image has none (a fresh Ubuntu may lack
pip, which the Colab setup uses)."""

DETACHED = """\
set -u
mkdir -p /content/evn-runs
script=/content/evn-runs/{token}.py out=/content/evn-runs/{token}.out
cat > "$script"
: > "$out"
export PATH="$HOME/.local/bin:$PATH"
quota=$(awk '$1 != "max" {{q = int($1 / $2); print (q < 1 ? 1 : q)}}' \
  /sys/fs/cgroup/cpu.max 2>/dev/null)
if [ -z "$quota" ]; then
  quota=$(cat /sys/fs/cgroup/cpu/cpu.cfs_quota_us /sys/fs/cgroup/cpu/cpu.cfs_period_us \
    2>/dev/null |
    awk 'NR == 1 {{q = $1}} NR == 2 && q > 0 {{q = int(q / $1); print (q < 1 ? 1 : q)}}')
fi
if [ -n "$quota" ]; then
  for name in OMP_NUM_THREADS MKL_NUM_THREADS OPENBLAS_NUM_THREADS NUMEXPR_NUM_THREADS \
      RAYON_NUM_THREADS; do
    [ -n "$(printenv "$name")" ] || export "$name=$quota"
  done
fi
nohup python3 "$script" > "$out" 2>&1 < /dev/null &
job=$!
tail -n +1 -f "$out" &
tailer=$!
while kill -0 "$job" 2>/dev/null; do sleep 1; done
sleep 1
kill "$tailer" 2>/dev/null
exit 0
"""
"""Caps every thread pool at the container's CPU quota first: a RunPod pod's cgroup allowed 13.6
CPUs while every library saw the host's 128 cores, and the oversubscribed threads were throttled
until an A3 search made no progress in 25 minutes (2026-11-28). Hosts on cgroup v1 keep the quota
in cpu.cfs_quota_us and cpu.cfs_period_us instead (-1 for none): three new pods on 2026-12-01
ran 200 to 380 threads under a 27-CPU quota, with the GPU at 3 to 13%. Then starts the kernel script
under nohup, with no tty and every stream redirected, so it outlives
a dropped connection, and streams its output until that process exits. `$!` is the script's own
process (setsid could fork and leave `$!` pointing at a parent that exits at once, ending the
stream before the script's exit marker, which evn-colab reads as the result)."""


def address() -> tuple[str, str]:
    """`user@host` and port, from EVN_SSH_HOST and EVN_SSH_PORT or else the pod's endpoint."""
    host, port = os.environ.get("EVN_SSH_HOST", ""), os.environ.get("EVN_SSH_PORT", "")
    if not host and ENDPOINT.exists():
        host, recorded = ENDPOINT.read_text().split()
        port = port or recorded
    return host, port or "22"


def target() -> tuple[str, list[str]]:
    host = address()[0]
    if not host:
        raise SystemExit(
            "evn-ssh-cli: set EVN_SSH_HOST to user@host of the rented machine, or EVN_RUNPOD_POD"
        )
    LOCKS.mkdir(parents=True, exist_ok=True)
    options = [
        "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new",
        "-o", f"UserKnownHostsFile={KNOWN_HOSTS}",
        "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=4",
    ]  # fmt: skip
    if key := os.environ.get("EVN_SSH_KEY"):
        options += ["-i", key]
    return host, options


def ssh(command: str, stdin: str | None = None) -> int:
    """Run a remote shell command, streaming its output; returns ssh's exit code."""
    host, options = target()
    done = subprocess.run(
        ["ssh", *options, "-p", address()[1], host, command], input=stdin, text=True
    )
    return done.returncode


def scp(source: str, destination: str) -> int:
    _, options = target()
    done = subprocess.run(["scp", *options, "-P", address()[1], "-q", source, destination])
    return done.returncode


def remote(path: str) -> str:
    return f"{target()[0]}:{path}"


def open_sessions() -> dict[str, str]:
    """Each open session and the machine it runs on, `user@host:port`.

    Several runner slots share `.colab/` while renting different pods, so a session is listed at
    its own machine, not at the caller's. On 9 Dec one slot's `down` found the other slot's
    session listed at its own host, released it, and stopped that slot's grid mid-run.
    """
    if not STATE.exists():
        return {}
    found = {}
    for line in STATE.read_text().splitlines():
        name, _, endpoint = line.partition(" ")
        if name:
            found[name] = endpoint or "?"
    return found


def update(name: str, endpoint: str | None) -> None:
    """Add or drop one session, holding a lock so concurrent slots don't overwrite each other."""
    STATE.parent.mkdir(parents=True, exist_ok=True)
    with (STATE.parent / "ssh-sessions.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        found = open_sessions()
        found.pop(name, None)
        if endpoint is not None:
            found[name] = endpoint
        STATE.write_text("".join(f"{one} {where}\n" for one, where in found.items()))


def local(command: str) -> int:
    print(f"evn-ssh-cli: $ {command}", flush=True)
    return subprocess.run(command, shell=True).returncode


def new(name: str) -> int:
    start = os.environ.get("EVN_SSH_START")
    pod = os.environ.get("EVN_RUNPOD_POD")
    if pod:
        try:
            host, port = runpod.start(pod)
        except runpod.RunPodError as error:
            print(f"evn-ssh-cli: {error}", flush=True)
            return 1
        ENDPOINT.parent.mkdir(parents=True, exist_ok=True)
        ENDPOINT.write_text(f"{host} {port}\n")
        print(f"evn-ssh-cli: pod {pod} is running at {host} -p {port}", flush=True)
    elif start and local(start) != 0:
        print("evn-ssh-cli: the start command failed", flush=True)
        return 1
    deadline = time.monotonic() + (START_WAIT if start or pod else 0)
    while ssh("true") != 0:
        if time.monotonic() >= deadline:
            print(f"evn-ssh-cli: no SSH answer from {target()[0]}", flush=True)
            return 1
        time.sleep(START_POLL)
    if ssh(PREPARE) != 0:
        print("evn-ssh-cli: /content is not writable on the machine", flush=True)
        return 1
    update(name, ":".join(address()))
    print(f"[colab] Session '{name}' READY.", flush=True)
    return 0


def execute(script: str) -> int:
    code = ssh(DETACHED.format(token=uuid.uuid4().hex), stdin=script)
    if code == LOST_EXIT:
        print(CONNECTION_LOST, flush=True)
    return code


def download(source: str, destination: str) -> int:
    if scp(remote(source), destination) != 0:
        print(f"[colab] {DOWNLOAD_FAILED}: File or directory not found: {source}", flush=True)
    return 0


def stop(name: str) -> int:
    update(name, None)
    if pod := os.environ.get("EVN_RUNPOD_POD"):
        try:
            status = runpod.stop(pod)
        except runpod.RunPodError as error:
            print(f"evn-ssh-cli: {error}; stop pod {pod} in the RunPod console", flush=True)
            return 1
        print(f"evn-ssh-cli: pod {pod} is {status}", flush=True)
    elif stop_command := os.environ.get("EVN_SSH_STOP"):
        if local(stop_command) != 0:
            print("evn-ssh-cli: the stop command failed; stop the machine by hand", flush=True)
            return 1
    else:
        print("evn-ssh-cli: no EVN_SSH_STOP, so the machine is still running", flush=True)
    print("[colab] Session terminated.", flush=True)
    return 0


def sessions() -> int:
    found = open_sessions()
    for name, endpoint in found.items():
        print(f"[{name}] {endpoint} | Hardware: GPU | Shape: Standard | Variant: GPU")
    if not found:
        print(NO_SESSIONS)
    return 0


def option(args: list[str], flag: str) -> str:
    if flag not in args or args.index(flag) + 1 >= len(args):
        raise SystemExit(f"evn-ssh-cli: {args[0]} needs {flag}")
    return args[args.index(flag) + 1]


def positional(args: list[str]) -> list[str]:
    """The arguments after the command that are neither flags nor their values."""
    found, skip = [], False
    for arg in args[1:]:
        if skip:
            skip = False
        elif arg.startswith("-"):
            skip = True
        else:
            found.append(arg)
    return found


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    command = args[0] if args else ""
    if command == "new":
        return new(option(args, "-s"))
    if command == "exec":
        return execute(sys.stdin.read())
    if command == "upload":
        source, destination = positional(args)
        return scp(source, remote(destination))
    if command == "download":
        source, destination = positional(args)
        return download(source, destination)
    if command == "stop":
        return stop(option(args, "-s"))
    if command == "sessions":
        return sessions()
    if command == "usage":
        print("evn-ssh-cli: a rented machine has no compute units")
        return 0
    print(f"evn-ssh-cli: unsupported command {shlex.join(args)}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
