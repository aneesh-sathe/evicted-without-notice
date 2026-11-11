"""Issue #65 stand-in drive: `evn-colab` against a fake `colab` on PATH, for one checkout's code.

Usage: uv run --frozen python evidence/65/stand_in.py SRC OUT

SRC is a checkout's `src` directory: this branch's for the pass runs, `main`'s for the must-fail
runs. Both face the same stand-in, `FAKE_COLAB` from this branch's
`tests/infra/test_colab_driver.py`. `unassign` is replaced by one that only marks the fake's
endpoint released, so nothing reaches Colab, and reattach polls every 5 seconds with a 20-second
grace to keep the drive short. Writes one log per scenario and `summary.json` to OUT.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "tests" / "infra"))
from test_colab_driver import FAKE_COLAB  # noqa: E402

WRAPPER = """\
import os, pathlib, sys
import evn.infra.colab as colab
print(f"(stand-in) evn.infra.colab from {colab.__file__}", flush=True)


def unassign(endpoint):
    print(f"(stand-in) unassign {endpoint}", flush=True)
    (pathlib.Path(os.environ["FAKE_ROOT"]) / f"unassigned-{endpoint}").touch()
    return True


colab.unassign = unassign
colab.REATTACH_POLL, colab.STARTED_GRACE = 5.0, 20.0
sys.exit(colab.main(sys.argv[1:]))
"""

RUN = ["-s", "evn-test", "run", "--timeout", "10", "--", "true"]
SCENARIOS: dict[str, tuple[dict[str, str], list[str]]] = {
    "failed-new": ({"FAKE_NEW": "fail", "FAKE_ORPHAN": "1"}, ["-s", "evn-test", "up"]),
    "failed-new-beside-notebook": (
        {"FAKE_NEW": "fail", "FAKE_ORPHAN": "1", "FAKE_NOTEBOOK": "1"},
        ["-s", "evn-test", "up"],
    ),
    "down-beside-notebook": ({"FAKE_NOTEBOOK": "1"}, ["-s", "evn-test", "down"]),
    "down-stop-leaves-it-unknown": ({"FAKE_STOP_LEAVES": "1"}, ["-s", "evn-test", "down"]),
    "lost-connection": ({"FAKE_EXEC": "lost", "FAKE_CODE": "3", "FAKE_FINISH_AFTER": "2"}, RUN),
    "lost-before-start": ({"FAKE_EXEC": "lost-before-start"}, RUN),
    "lost-then-runtime-gone": (
        {"FAKE_EXEC": "lost", "FAKE_FINISH_AFTER": "300", "FAKE_STOP_AFTER_LOST": "1"},
        RUN,
    ),
}


def scenario(src: Path, extra: dict[str, str], args: list[str]) -> dict[str, object]:
    with tempfile.TemporaryDirectory() as scratch:
        bin_dir, remote = Path(scratch) / "bin", Path(scratch) / "remote"
        bin_dir.mkdir()
        remote.mkdir()
        fake = bin_dir / "colab"
        fake.write_text(FAKE_COLAB.format(python=sys.executable))
        fake.chmod(0o755)
        env = {k: v for k, v in os.environ.items() if not k.startswith("FAKE_")}
        env |= extra | {
            "PATH": f"{bin_dir}{os.pathsep}{env['PATH']}",
            "FAKE_ROOT": str(remote),
            "PYTHONPATH": str(src),
        }
        if args[2] == "up":
            args = [*args, "--commit", "HEAD"]
        started = time.monotonic()
        done = subprocess.run(
            [sys.executable, "-c", WRAPPER, *args],
            env=env,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=600,
        )
        elapsed = time.monotonic() - started
        listing = subprocess.run([str(fake), "sessions"], env=env, capture_output=True, text=True)
        return {
            "args": args,
            "env": extra,
            "exit": done.returncode,
            "seconds": round(elapsed, 1),
            "output": done.stdout + done.stderr,
            "sessions_after": listing.stdout,
        }


def main(src: Path, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    summary = {}
    for name, (extra, args) in SCENARIOS.items():
        result = scenario(src, extra, args)
        summary[name] = result
        log = (
            f"$ {' '.join(f'{k}={v}' for k, v in extra.items())} evn-colab {' '.join(args)}\n"
            f"{result['output']}exit {result['exit']} after {result['seconds']} s\n"
            f"--- colab sessions afterwards\n{result['sessions_after']}"
        )
        (out / f"{name}.txt").write_text(log)
        print(f"{name}: exit {result['exit']} after {result['seconds']} s", flush=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
