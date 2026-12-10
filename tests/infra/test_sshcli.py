"""evn-colab driving a rented machine through evn-ssh-cli, against fake ssh and scp.

The fakes stand in for the machine by running commands locally, with `/content` mapped into a
temporary directory, so these tests run evn-colab's own code paths end to end: run, reattach after
a dropped connection, the GPU probe, upload, download, sessions and down.
"""

import os
import sys
from pathlib import Path

import pytest

import evn.infra.colab as colab_module
from evn.infra.colab import assigned_gpu, colab, down, download, run_remote, sessions

FAKE_SSH = """\
#!{python}
# A stand-in for ssh: runs the remote command locally with /content mapped under FAKE_REMOTE.
# FAKE_SSH_DOWN makes every call fail as a refused connection. FAKE_SSH_DROP lets the command run
# for a second, then drops the connection the way ssh reports it (exit 255).
import os, subprocess, sys
args, rest = sys.argv[1:], []
while args:
    one = args.pop(0)
    if one in ("-o", "-i", "-p", "-P"):
        args.pop(0)
    else:
        rest.append(one)
host, command = rest[0], rest[1]
if os.environ.get("FAKE_SSH_DOWN"):
    sys.exit(255)
content = os.path.join(os.environ["FAKE_REMOTE"], "content")
cgroup = os.path.join(os.environ["FAKE_REMOTE"], "sys", "fs", "cgroup")
command = command.replace("/content", content).replace("/sys/fs/cgroup", cgroup)
stdin = sys.stdin.read() if not sys.stdin.isatty() else ""
stdin = stdin.replace("/content", content).replace("/sys/fs/cgroup", cgroup)
process = subprocess.Popen(["bash", "-c", command], stdin=subprocess.PIPE, text=True)
process.stdin.write(stdin)
process.stdin.close()
if os.environ.get("FAKE_SSH_DROP"):
    try:
        sys.exit(process.wait(timeout=1))
    except subprocess.TimeoutExpired:
        print("client_loop: send disconnect: Broken pipe", flush=True)
        sys.exit(255)
sys.exit(process.wait())
"""

FAKE_SCP = """\
#!{python}
# A stand-in for scp: copies one file, mapping host:/content under FAKE_REMOTE.
import os, shutil, sys
args, rest = sys.argv[1:], []
while args:
    one = args.pop(0)
    if one in ("-o", "-i", "-p", "-P"):
        args.pop(0)
    elif one != "-q":
        rest.append(one)
def local(path):
    if ":" in path:
        return os.path.join(os.environ["FAKE_REMOTE"], path.split(":", 1)[1].lstrip("/"))
    return path
source, destination = local(rest[0]), local(rest[1])
if not os.path.isfile(source):
    sys.exit(1)
os.makedirs(os.path.dirname(destination) or ".", exist_ok=True)
shutil.copyfile(source, destination)
"""

FAKE_NVIDIA_SMI = """\
#!/bin/sh
echo "NVIDIA A100-SXM4-40GB"
"""


@pytest.fixture
def machine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A fake rented machine; returns the directory standing in for its `/content`."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, text in (("ssh", FAKE_SSH), ("scp", FAKE_SCP), ("nvidia-smi", FAKE_NVIDIA_SMI)):
        path = bin_dir / name
        path.write_text(text.format(python=sys.executable))
        path.chmod(0o755)
    remote = tmp_path / "machine"
    (remote / "content" / "evn").mkdir(parents=True)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_REMOTE", str(remote))
    monkeypatch.setenv("EVN_COLAB_CLI", f"{sys.executable} -m evn.infra.sshcli")
    monkeypatch.setenv("EVN_SSH_HOST", "evn@rented")
    monkeypatch.setattr(colab_module, "REATTACH_POLL", 0.2)
    monkeypatch.setattr(colab_module, "GPU_PROBE_PAUSE", 0.0)
    work = tmp_path / "repo"
    work.mkdir()
    monkeypatch.chdir(work)
    return remote / "content"


def test_run_returns_the_command_code_and_output_over_ssh(
    machine: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert colab("new", "-s", "evn-rent", "--gpu", "A100").code == 0

    code = run_remote("evn-rent", "echo hello from the machine; exit 3", timeout=60)

    assert code == 3
    assert "hello from the machine" in capsys.readouterr().out
    assert [one.name for one in sessions() or []] == ["evn-rent"]


def test_commands_run_with_thread_pools_capped_at_the_cpu_quota(
    machine: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("OMP_NUM_THREADS", "RAYON_NUM_THREADS"):
        monkeypatch.delenv(name, raising=False)
    cgroup = machine.parent / "sys" / "fs" / "cgroup"
    cgroup.mkdir(parents=True)
    (cgroup / "cpu.max").write_text("1360000 100000\n")
    assert colab("new", "-s", "evn-rent", "--gpu", "A100").code == 0

    code = run_remote("evn-rent", 'echo "threads $OMP_NUM_THREADS $RAYON_NUM_THREADS"', timeout=60)

    assert code == 0
    assert "threads 13 13" in capsys.readouterr().out


def test_thread_pools_are_capped_at_a_cgroup_v1_quota(
    machine: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("OMP_NUM_THREADS", "RAYON_NUM_THREADS"):
        monkeypatch.delenv(name, raising=False)
    cpu = machine.parent / "sys" / "fs" / "cgroup" / "cpu"
    cpu.mkdir(parents=True)
    (cpu / "cpu.cfs_quota_us").write_text("2720000\n")
    (cpu / "cpu.cfs_period_us").write_text("100000\n")
    assert colab("new", "-s", "evn-rent", "--gpu", "A100").code == 0

    code = run_remote("evn-rent", 'echo "threads $OMP_NUM_THREADS $RAYON_NUM_THREADS"', timeout=60)

    assert code == 0
    assert "threads 27 27" in capsys.readouterr().out


def test_a_dropped_connection_reattaches_through_the_exit_file(
    machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert colab("new", "-s", "evn-rent", "--gpu", "A100").code == 0
    monkeypatch.setenv("FAKE_SSH_DROP", "1")

    code = run_remote("evn-rent", "sleep 3; echo finished; exit 4", timeout=60)

    assert code == 4
    logs = list((machine / "evn-runs").glob("*.log"))
    assert any("finished" in log.read_text() for log in logs)


def test_the_gpu_probe_reads_the_machine_s_gpu(machine: Path) -> None:
    assert colab("new", "-s", "evn-rent", "--gpu", "A100").code == 0

    assert assigned_gpu("evn-rent") == "NVIDIA A100-SXM4-40GB"


def test_upload_and_download_copy_files_and_a_missing_file_is_not_a_download(
    machine: Path, tmp_path: Path
) -> None:
    source = tmp_path / "archive.tar.gz"
    source.write_bytes(b"tree")

    assert colab("upload", "-s", "evn-rent", str(source), "/content/evn.tar.gz").code == 0
    assert (machine / "evn.tar.gz").read_bytes() == b"tree"
    assert download("evn-rent", "/content/evn.tar.gz", tmp_path / "back.tar.gz")
    assert (tmp_path / "back.tar.gz").read_bytes() == b"tree"
    assert not download("evn-rent", "/content/missing.txt", tmp_path / "missing.txt")


def test_down_ends_the_session_and_runs_the_stop_command(
    machine: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stopped = tmp_path / "stopped"
    monkeypatch.setenv("EVN_SSH_STOP", f"touch {stopped}")
    assert colab("new", "-s", "evn-rent", "--gpu", "A100").code == 0

    assert down("evn-rent") == 0
    assert stopped.exists()
    assert sessions() == []


def test_new_fails_when_the_machine_does_not_answer(
    machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_SSH_DOWN", "1")

    assert colab("new", "-s", "evn-rent", "--gpu", "A100").code == 1
    assert sessions() == []


def test_the_cli_refuses_to_run_without_a_host(
    machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("EVN_SSH_HOST")

    result = colab("new", "-s", "evn-rent", "--gpu", "A100")

    assert result.code == 1
    assert "EVN_SSH_HOST" in result.output


def test_down_leaves_a_session_on_another_machine_alone(
    machine: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two slots of the held-out runner share `.colab/` but rent different pods. On 9 Dec, one
    slot's `down` saw the other's session listed at its own host, released it, and that slot's
    grid stopped mid-run with exit 75. Each session must be listed at its own machine."""
    other_stop, mine_stop = tmp_path / "other-stopped", tmp_path / "mine-stopped"
    monkeypatch.setenv("EVN_SSH_HOST", "evn@other")
    monkeypatch.setenv("EVN_SSH_STOP", f"touch {other_stop}")
    assert colab("new", "-s", "evn-other", "--gpu", "A100").code == 0

    monkeypatch.setenv("EVN_SSH_HOST", "evn@mine")
    monkeypatch.setenv("EVN_SSH_STOP", f"touch {mine_stop}")
    assert colab("new", "-s", "evn-mine", "--gpu", "A100").code == 0
    assert {(one.name, one.endpoint) for one in sessions() or []} == {
        ("evn-other", "evn@other:22"),
        ("evn-mine", "evn@mine:22"),
    }

    down("evn-mine")
    assert mine_stop.exists()
    assert not other_stop.exists()
    assert [one.name for one in sessions() or []] == ["evn-other"]
