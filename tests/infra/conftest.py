"""Every infra test starts from a shell with no rented-machine settings.

A gate script on the RunPod pod runs its local test suite with `EVN_COLAB_CLI=evn-ssh-cli` and the
pod's ssh settings exported, so the Colab driver tests would reach the ssh shim, and a real ssh,
instead of their fake `colab` (2026-11-28). Tests that want a setting set it themselves.
"""

import pytest

BACKEND = (
    "EVN_COLAB_CLI",
    "EVN_SSH_HOST",
    "EVN_SSH_PORT",
    "EVN_SSH_KEY",
    "EVN_SSH_START",
    "EVN_SSH_STOP",
    "EVN_RUNPOD_POD",
    "EVN_EXPECT_GPU",
    "RUNPOD_API_KEY",
)


@pytest.fixture(autouse=True)
def no_rented_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in BACKEND:
        monkeypatch.delenv(name, raising=False)
