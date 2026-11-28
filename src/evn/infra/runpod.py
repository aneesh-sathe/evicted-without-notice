"""RunPod pod control for evn-ssh-cli: start a stopped pod, stop a running one, find its SSH door.

The gate scripts end every run with `evn-colab down` in an EXIT trap. With `EVN_RUNPOD_POD` set,
evn-ssh-cli turns that into a pod stop, which ends GPU billing (a stopped pod pays only for its
volume disk), and turns `up` into a pod start. A stopped pod can come back with a new IP and port,
so `start` reads the SSH endpoint from the API after every start rather than trusting an old one.

The API key comes from `RUNPOD_API_KEY` or, if that is unset, the file `.colab/runpod_api_key`,
which git ignores. It is sent only in the Authorization header and is never printed. Uses RunPod's
REST API v2 (`GET /v2/pods/{id}`, `POST /v2/pods/{id}/action`), with the standard library only.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from evn.infra.colab import LOCKS

API = "https://api.runpod.io/v2"
KEY_FILE = LOCKS / "runpod_api_key"
START_WAIT = 900.0
"""Seconds to wait for a started pod to be RUNNING with an SSH endpoint."""
STOP_WAIT = 300.0
POLL = 10.0
RUNNING = "RUNNING"
STOPPABLE = ("RUNNING", "PROVISIONING", "STARTING")
STARTABLE = ("EXITED", "ERROR")


class RunPodError(RuntimeError):
    """The API refused a call, or the pod never reached the state asked for."""


def api_key() -> str:
    key = os.environ.get("RUNPOD_API_KEY", "")
    if not key and KEY_FILE.exists():
        key = KEY_FILE.read_text().strip()
    if not key:
        raise RunPodError(f"no RunPod API key: set RUNPOD_API_KEY or write it to {KEY_FILE}")
    return key


def call(method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """One API call; raises RunPodError with the status and RunPod's code, never the key."""
    request = urllib.request.Request(
        f"{API}{path}",
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {api_key()}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            text = response.read().decode()
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")[:300]
        raise RunPodError(f"{method} {path} failed with HTTP {error.code}: {detail}") from None
    except urllib.error.URLError as error:
        raise RunPodError(f"{method} {path} failed: {error.reason}") from None
    return json.loads(text) if text else {}


Api = Callable[[str, str, "dict[str, Any] | None"], "dict[str, Any]"]


def pod(pod_id: str, api: Api = call) -> dict[str, Any]:
    return api("GET", f"/pods/{pod_id}", None)


def endpoint(info: dict[str, Any]) -> tuple[str, int] | None:
    """`user@host` and port of the pod's sshd, only once it is RUNNING with one published."""
    direct = (info.get("ssh") or {}).get("direct") or {}
    if info.get("status") != RUNNING or not direct.get("host") or not direct.get("port"):
        return None
    return f"{direct.get('username') or 'root'}@{direct['host']}", int(direct["port"])


def start(
    pod_id: str,
    api: Api = call,
    wait: float = START_WAIT,
    poll: float = POLL,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[str, int]:
    """Start the pod if it is stopped, and return its SSH endpoint once it answers."""
    info = pod(pod_id, api)
    status = info.get("status")
    if status in STARTABLE:
        info = api("POST", f"/pods/{pod_id}/action", {"action": "start"})
    elif status == "TERMINATED":
        raise RunPodError(f"pod {pod_id} is terminated; create a new one")
    deadline = time.monotonic() + wait
    while (found := endpoint(info)) is None:
        if time.monotonic() >= deadline:
            raise RunPodError(f"pod {pod_id} is {info.get('status')} after {wait:.0f} s, not up")
        sleep(poll)
        info = pod(pod_id, api)
    return found


def stop(
    pod_id: str,
    api: Api = call,
    wait: float = STOP_WAIT,
    poll: float = POLL,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """Stop the pod if it is running and wait until it is not; returns its final status."""
    info = pod(pod_id, api)
    if info.get("status") in STOPPABLE:
        info = api("POST", f"/pods/{pod_id}/action", {"action": "stop"})
    deadline = time.monotonic() + wait
    while info.get("status") in STOPPABLE:
        if time.monotonic() >= deadline:
            raise RunPodError(f"pod {pod_id} is still {info.get('status')} after {wait:.0f} s")
        sleep(poll)
        info = pod(pod_id, api)
    return str(info.get("status"))


def main(argv: list[str] | None = None) -> int:
    """`evn-runpod status|start|stop POD_ID`: what the pod is doing, or change it."""
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2 or args[0] not in ("status", "start", "stop"):
        print("usage: evn-runpod status|start|stop POD_ID", file=sys.stderr)
        return 2
    command, pod_id = args
    try:
        if command == "status":
            info = pod(pod_id)
            found = endpoint(info)
            print(
                f"{pod_id}: {info.get('status')}"
                + (f", ssh {found[0]} -p {found[1]}" if found else "")
            )
        elif command == "start":
            host, port = start(pod_id)
            print(f"{pod_id}: RUNNING, ssh {host} -p {port}")
        else:
            print(f"{pod_id}: {stop(pod_id)}")
    except RunPodError as error:
        print(f"evn-runpod: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
