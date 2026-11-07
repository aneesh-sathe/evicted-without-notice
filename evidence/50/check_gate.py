"""Checks the issue #50 gate from the outputs of commands.sh. Usage: check_gate.py RUN_DIR."""

import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

TOTAL = 48
LOST = 75
PROGRESS = re.compile(r"^(\d{4}-\d\d-\d\dT[\d:.]+\+00:00) (\d+)/(\d+) (\S+\.json)$")
POLL = re.compile(r"^(\S+) poll: \d+ new, (\d+) records")
SUMMARY = re.compile(r"^(\d+) ran, (\d+) skipped, (\d+) in grid$", re.MULTILINE)
failures = 0


def report(passed: bool, label: str, detail: object = "") -> None:
    global failures
    failures += not passed
    print(f"{'PASS' if passed else 'FAIL'} {label} {detail}".rstrip())


def exit_code(path: Path) -> int | None:
    codes = re.findall(r"^exit (\d+)$", path.read_text(), re.MULTILINE)
    return int(codes[-1]) if codes else None


def records(out: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in sorted((out / "records").glob("*.json"))}


def driver(path: Path) -> str:
    rows = [line for line in path.read_text().splitlines() if line.startswith("NVIDIA ")]
    return rows[0].split(", ")[-1] if rows else ""


def main() -> int:
    run = Path(sys.argv[1])
    every = float(
        re.findall(r"sync interval: ([\d.]+) seconds", (run / "settings.txt").read_text())[0]
    )

    # Drive.
    report(
        exit_code(run / "first-grid.txt") == LOST, "the first run exits 75 once its runtime is gone"
    )
    report(exit_code(run / "second-grid.txt") == 0, "the resumed run finishes")
    report(exit_code(run / "second-uninterrupted.txt") == 0, "the uninterrupted run finishes")

    # Pass: byte-identical to an uninterrupted run.
    synced, uninterrupted = records(run / "synced"), records(run / "uninterrupted")
    report(
        len(uninterrupted) == TOTAL, "the uninterrupted run wrote every record", len(uninterrupted)
    )
    same = synced == uninterrupted
    differing = sorted(set(synced) ^ set(uninterrupted)) or [
        name for name in synced if synced[name] != uninterrupted.get(name)
    ]
    report(same, "the synced records are byte-identical to the uninterrupted run", differing[:3])

    # Pass: no more than one sync interval of runs is repeated.
    stopped = datetime.fromisoformat((run / "first-stop-time.txt").read_text().split()[-1])
    finished = []
    for line in (run / "first-grid.txt").read_text().splitlines():
        match = PROGRESS.match(line.strip())
        if match:
            finished.append((datetime.fromisoformat(match[1]), match[4]))
    at_loss = set((run / "synced-at-loss.txt").read_text().split())
    before_stop = [(moment, name) for moment, name in finished if moment <= stopped]
    after_stop = len(finished) - len(before_stop)
    repeated = [(moment, name) for moment, name in before_stop if name not in at_loss]
    window = stopped - timedelta(seconds=every)
    report(
        at_loss <= {name for _, name in finished},
        "every synced record was finished by the first runtime",
        f"{len(at_loss)} synced of {len(finished)} finished",
    )
    late = [name for moment, name in repeated if moment <= window]
    report(
        not late,
        f"every run repeated after the loss finished in the last {every:g} seconds before the stop",
        f"{len(repeated)} repeated, {after_stop} more finished after the stop",
    )
    # Downloads kept working for a moment after `colab stop`, so the poll after the stop can still
    # bring records. Had the runtime died at the stop, only the polls that ended before it count.
    polls = []
    for line in (run / "synced" / "sync-log.txt").read_text().splitlines():
        match = POLL.match(line)
        if match:
            polls.append((datetime.fromisoformat(match[1]), int(match[2])))
    synced_by_stop = max((total for moment, total in polls if moment <= stopped), default=0)
    report(
        {name for _, name in before_stop[:synced_by_stop]} <= at_loss,
        "the polls brought records in the order the first runtime finished them",
    )
    hard_loss = before_stop[synced_by_stop:]
    report(
        all(moment > window for moment, _ in hard_loss),
        f"had the runtime died at the stop, each repeated run finished in its last {every:g} s",
        f"{len(hard_loss)} would have been repeated",
    )
    summary = SUMMARY.findall((run / "second-grid.txt").read_text())
    ran, skipped, total = map(int, summary[-1]) if summary else (0, 0, 0)
    report(
        (skipped, ran, total) == (len(at_loss), TOTAL - len(at_loss), TOTAL),
        "the resume skips exactly the synced records",
        f"{ran} ran, {skipped} skipped, {total} in grid",
    )

    # Pass: the manifest names the driver.
    manifest = json.loads((run / "synced" / "manifest.json").read_text())
    drivers = {driver(run / "first-gpu.txt"), driver(run / "second-gpu.txt")}
    report(
        manifest.get("driver_version") in drivers and "" not in drivers,
        "the manifest names the runtime's NVIDIA driver",
        f"{manifest.get('driver_version')} in the manifest, {sorted(drivers)} from nvidia-smi",
    )

    # Must fail.
    wrong = (run / "wrong-gpu-up.txt").read_text()
    report(
        exit_code(run / "wrong-gpu-up.txt") == 3 and "not NVIDIA H100 80GB HBM3; stopping" in wrong,
        "up told to expect another GPU refuses",
        [line for line in wrong.splitlines() if "assigned" in line][:1],
    )
    report(
        "-wrong] " not in (run / "wrong-gpu-sessions.txt").read_text(),
        "the refused runtime is stopped",
    )
    tampered = (run / "tampered-grid.txt").read_text()
    report(
        exit_code(run / "tampered-grid.txt") == 2 and "driver_version is 000.00.00" in tampered,
        "a resume with a different recorded driver is refused",
        [line for line in tampered.splitlines() if line.startswith("refused")][:1],
    )

    # Evidence.
    log = (run / "synced" / "sync-log.txt").read_text().splitlines()
    report(any(" poll: " in line for line in log), "the sync log records the polls", len(log))
    sessions = (run / "sessions-after.txt").read_text()
    left = [suffix for suffix in ("-a] ", "-b] ", "-wrong] ") if suffix in sessions]
    report(not left, "no runtime is left", left)
    for name in ("validate-records", "validate-manifest"):
        report(exit_code(run / f"{name}.txt") == 0, f"{name} passes")

    print("gate conditions hold" if not failures else f"{failures} failures")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
