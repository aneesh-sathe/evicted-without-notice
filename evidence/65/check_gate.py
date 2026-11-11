"""Check the issue #65 gate from the files `commands.sh` wrote.

Usage: uv run --frozen python evidence/65/check_gate.py RUN_DIR

Exits 0 only when every condition passes. The real reproduction of a leftover runtime passes either
way it went: if the timed-out `new` left a `[?]` runtime, `main`'s `down` must leave it listed and
the fixed `down` must report it; if it left none, the script says so. The real lost-connection
attempt is reported, never judged, because pausing the CLI may not drop the connection.
"""

import json
import sys
from pathlib import Path

NONE_LISTED = "No active sessions found on server."
results: list[bool] = []


def check(passed: bool, message: str) -> None:
    results.append(passed)
    print(f"{'PASS' if passed else 'FAIL'}  {message}")


def text(run: Path, name: str) -> str:
    path = run / f"{name}.txt"
    return path.read_text() if path.exists() else ""


def exited(run: Path, name: str) -> str:
    lines = text(run, name).splitlines()
    return lines[-1].removeprefix("exit ") if lines and lines[-1].startswith("exit ") else "none"


def stand_in(run: Path) -> None:
    branch = json.loads((run / "stand-in" / "summary.json").read_text())
    main = json.loads((run / "stand-in-main" / "summary.json").read_text())

    one = branch["failed-new"]
    check(
        one["exit"] != 0
        and "(stand-in) unassign orphan-ep" in one["output"]
        and NONE_LISTED in one["sessions_after"],
        "stand-in: a failed new releases the runtime it left and exits nonzero",
    )
    one = branch["failed-new-beside-notebook"]
    check(
        one["output"].count("(stand-in) unassign") == 1
        and "(stand-in) unassign orphan-ep" in one["output"]
        and "evn-colab unassign notebook-ep" in one["output"]
        and "notebook-ep" in one["sessions_after"],
        "stand-in: a failed new leaves a [?] runtime listed before it alone and reports it",
    )
    one = branch["down-beside-notebook"]
    check(
        one["exit"] == 1
        and "(stand-in) unassign" not in one["output"]
        and "evn-colab unassign notebook-ep" in one["output"],
        "stand-in: down reports a [?] runtime it can't prove is its own and exits 1",
    )
    one = branch["down-stop-leaves-it-unknown"]
    check(
        one["exit"] == 0
        and "(stand-in) unassign ep-evn-test" in one["output"]
        and NONE_LISTED in one["sessions_after"],
        "stand-in: down releases its own runtime when stop leaves it listed as [?]",
    )
    one = branch["lost-connection"]
    check(
        one["exit"] == 3 and one["seconds"] < 15 and "done" in one["output"],
        f"stand-in: after a lost connection, run returns the command's code 3 and its whole log "
        f"in {one['seconds']} s (finish at 2 s, polls every 5 s; deadline 130 s)",
    )
    one = branch["lost-before-start"]
    check(
        one["exit"] == 1 and one["seconds"] < 35 and "never started" in one["output"],
        f"stand-in: a command that never started fails after the grace, in {one['seconds']} s",
    )
    one = branch["lost-then-runtime-gone"]
    check(one["exit"] == 75, "stand-in: a runtime gone after a lost connection returns 75")

    one = main["failed-new"]
    check(
        "orphan-ep" not in one["output"] and "orphan-ep" in one["sessions_after"],
        "must fail on main: a failed new says nothing of the runtime it left, still listed",
    )
    one = main["down-beside-notebook"]
    check(
        one["exit"] == 0 and "notebook-ep" not in one["output"],
        "must fail on main: down exits 0 without mentioning a listed [?] runtime",
    )
    one = main["lost-connection"]
    check(
        one["exit"] != 3 and one["seconds"] >= 125,
        f"must fail on main: after a lost connection, run waits {one['seconds']} s, to its "
        f"deadline, and returns {one['exit']}, not the command's 3",
    )


def real(run: Path) -> None:
    up = text(run, "colab-up")
    check(
        exited(run, "colab-up") == "0" and "A100-SXM4-40GB" in up,
        "known answer: up, with its colab exec, works from the Mac with SSL_CERT_FILE and the "
        "request timeout unset in the shell",
    )
    check(exited(run, "remote-lock-check") == "0", "the remote lock check passes with certifi")
    check(
        exited(run, "colab-down") == "0" and NONE_LISTED in text(run, "sessions-after-down"),
        "real down exits 0 and colab sessions lists nothing",
    )
    attempt = text(run, "lost-connection-attempt")
    dropped = "Connection was lost" in attempt
    print(
        f"INFO  pausing colab exec for 90 s {'dropped' if dropped else 'did not drop'} the "
        f"connection; the run ended with {attempt.strip().splitlines()[-1] if attempt else 'none'}"
    )
    if (run / "repro-down-main.txt").exists():
        check(
            exited(run, "repro-down-main") == "0"
            and "[?]" in text(run, "repro-sessions-after-main-down"),
            "must fail on main, real: down exits 0 and the [?] runtime the failed new left stays",
        )
        check(
            exited(run, "repro-down") == "1" and "evn-colab unassign" in text(run, "repro-down"),
            "real: the fixed down reports that [?] runtime and exits 1",
        )
        check(exited(run, "repro-unassign") == "0", "real: evn-colab unassign releases it")
    else:
        print("INFO  the timed-out new left no runtime listed, so there was nothing to reproduce")
    check(
        NONE_LISTED in text(run, "sessions-after"),
        "the last colab sessions lists nothing",
    )


def main(run: Path) -> int:
    stand_in(run)
    real(run)
    failed = results.count(False)
    print(f"{len(results) - failed} of {len(results)} conditions pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
