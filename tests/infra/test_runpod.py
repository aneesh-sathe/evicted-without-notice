"""RunPod pod control: start, stop and the SSH endpoint, against a fake API with pod states."""

import io
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from evn.infra import runpod, sshcli


class FakePods:
    """The v2 pod API for one pod: an action moves it through the states a real pod passes."""

    def __init__(self, status: str, settle: int = 2) -> None:
        self.status = status
        self.settle = settle
        """GETs a transition takes before it lands."""
        self.pending: tuple[str, int] | None = None
        self.calls: list[tuple[str, str, Any]] = []

    def __call__(self, method: str, path: str, body: dict[str, Any] | None) -> dict[str, Any]:
        self.calls.append((method, path, body))
        if method == "POST":
            assert body is not None
            target = "RUNNING" if body["action"] == "start" else "EXITED"
            self.status = "STARTING" if body["action"] == "start" else "RUNNING"
            self.pending = (target, self.settle)
        elif self.pending is not None:
            target, left = self.pending
            self.pending = (target, left - 1) if left > 1 else None
            if left <= 1:
                self.status = target
        info: dict[str, Any] = {"id": "pod1", "status": self.status}
        if self.status == "RUNNING":
            info["ssh"] = {"direct": {"host": "203.0.113.7", "port": 40122, "username": "root"}}
        return info

    def actions(self) -> list[Any]:
        return [body["action"] for method, _, body in self.calls if method == "POST"]


def no_sleep(_: float) -> None:
    return None


def test_start_resumes_a_stopped_pod_and_returns_its_ssh_endpoint() -> None:
    api = FakePods("EXITED")

    assert runpod.start("pod1", api, poll=0, sleep=no_sleep) == ("root@203.0.113.7", 40122)
    assert api.actions() == ["start"]


def test_start_on_a_running_pod_only_reads_it() -> None:
    api = FakePods("RUNNING")

    assert runpod.start("pod1", api, poll=0, sleep=no_sleep) == ("root@203.0.113.7", 40122)
    assert api.actions() == []


def test_start_refuses_a_terminated_pod_and_gives_up_on_one_that_never_comes_up() -> None:
    with pytest.raises(runpod.RunPodError, match="terminated"):
        runpod.start("pod1", FakePods("TERMINATED"), poll=0, sleep=no_sleep)
    with pytest.raises(runpod.RunPodError, match="not up"):
        runpod.start("pod1", FakePods("EXITED", settle=99), wait=0, poll=0, sleep=no_sleep)


def test_stop_stops_a_running_pod_and_waits_until_it_has_stopped() -> None:
    api = FakePods("RUNNING")

    assert runpod.stop("pod1", api, poll=0, sleep=no_sleep) == "EXITED"
    assert api.actions() == ["stop"]


def test_stop_on_a_stopped_pod_changes_nothing() -> None:
    api = FakePods("EXITED")

    assert runpod.stop("pod1", api, poll=0, sleep=no_sleep) == "EXITED"
    assert api.actions() == []


def test_the_key_comes_from_the_file_when_unset_and_never_reaches_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("RUNPOD_API_KEY", raising=False)
    with pytest.raises(runpod.RunPodError, match="no RunPod API key"):
        runpod.api_key()
    runpod.KEY_FILE.parent.mkdir(parents=True)
    runpod.KEY_FILE.write_text("rpa_secret_value\n")
    assert runpod.api_key() == "rpa_secret_value"

    def refuse(request: Any, timeout: float) -> Any:
        assert request.get_header("Authorization") == "Bearer rpa_secret_value"
        body = io.BytesIO(b'{"error": "forbidden"}')
        raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {}, body)  # type: ignore[arg-type]

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    with pytest.raises(runpod.RunPodError) as raised:
        runpod.pod("pod1")
    assert "HTTP 403" in str(raised.value)
    assert "rpa_secret_value" not in str(raised.value)


FAKE_SSH = """\
#!{python}
import sys
sys.exit(0)
"""


@pytest.fixture
def shim(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakePods:
    """evn-ssh-cli in this process with a fake pod API and an ssh that always answers."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "ssh"
    fake.write_text(FAKE_SSH.format(python=sys.executable))
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("EVN_SSH_HOST", raising=False)
    monkeypatch.delenv("EVN_SSH_PORT", raising=False)
    monkeypatch.setenv("EVN_RUNPOD_POD", "pod1")
    api = FakePods("EXITED")
    start, stop = runpod.start, runpod.stop
    monkeypatch.setattr(runpod, "start", lambda pod: start(pod, api, poll=0, sleep=no_sleep))
    monkeypatch.setattr(runpod, "stop", lambda pod: stop(pod, api, poll=0, sleep=no_sleep))
    return api


def test_new_starts_the_pod_and_uses_its_endpoint_and_stop_stops_it(shim: FakePods) -> None:
    assert sshcli.new("evn-rent") == 0
    assert sshcli.address() == ("root@203.0.113.7", "40122")
    assert sshcli.open_sessions() == {"evn-rent": "root@203.0.113.7:40122"}

    assert sshcli.stop("evn-rent") == 0
    assert shim.actions() == ["start", "stop"]
    assert shim.status == "EXITED"
    assert sshcli.open_sessions() == {}


def test_a_failed_stop_says_to_stop_the_pod_by_hand(
    shim: FakePods, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken(pod: str) -> str:
        raise runpod.RunPodError("POST /pods/pod1/action failed with HTTP 500")

    monkeypatch.setattr(runpod, "stop", broken)

    assert sshcli.stop("evn-rent") == 1
    assert "stop pod pod1 in the RunPod console" in capsys.readouterr().out
