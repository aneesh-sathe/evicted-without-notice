"""Check that timestamped run records were written after a Git freeze commit."""

import argparse
import re
import subprocess
from datetime import datetime
from pathlib import Path

PROGRESS = re.compile(r"^(\S+)\s+\d+/\d+\s+([\w.-]+\.json)\s*$")


def aware_time(value: str) -> datetime:
    moment = datetime.fromisoformat(value)
    if moment.utcoffset() is None:
        raise ValueError(f"timestamp has no UTC offset: {value}")
    return moment


def check(freeze_commit: str, records: Path, logs: list[Path]) -> list[str]:
    if not re.fullmatch(r"[0-9a-f]{40}", freeze_commit):
        raise ValueError("supply the full freeze commit SHA")
    frozen_at = aware_time(
        subprocess.check_output(
            ["git", "show", "-s", "--format=%cI", f"{freeze_commit}^{{commit}}"], text=True
        ).strip()
    )
    if not records.is_dir():
        raise ValueError(f"record directory not found: {records}")
    filenames = {path.name for path in records.glob("*.json") if path.is_file()}
    if not filenames:
        raise ValueError(f"no JSON records in {records}")

    completed = {}
    for log in logs:
        with log.open(encoding="utf-8") as stream:
            for line in stream:
                match = PROGRESS.fullmatch(line)
                if match is None:
                    continue
                timestamp, filename = match.groups()
                written_at = aware_time(timestamp)
                completed[filename] = min(written_at, completed.get(filename, written_at))

    failures = [
        f"{filename}: no timestamp in supplied logs"
        for filename in sorted(filenames - completed.keys())
    ]
    failures.extend(
        f"{filename}: timestamped completion has no record in {records}"
        for filename in sorted(completed.keys() - filenames)
    )
    failures.extend(
        f"{filename}: {written_at.isoformat()} precedes freeze {frozen_at.isoformat()}"
        for filename, written_at in sorted(completed.items())
        if written_at < frozen_at
    )
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-commit", required=True)
    parser.add_argument("--records", type=Path, required=True, help="one grid's records directory")
    parser.add_argument("--log", type=Path, action="append", required=True)
    args = parser.parse_args()
    try:
        failures = check(args.freeze_commit, args.records, args.log)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(2, f"error: {error}\n")
    for failure in failures:
        print(f"FAIL {failure}")
    if failures:
        return 1
    print(
        f"PASS all supplied records have logged completion times at or after {args.freeze_commit}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
