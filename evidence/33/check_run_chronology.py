"""Check timestamped run completions and optional launch evidence against a Git freeze."""

import argparse
import re
import subprocess
from datetime import datetime
from pathlib import Path

PROGRESS = re.compile(r"^(\S+)\s+\d+/\d+\s+([\w.-]+\.json)\s*$")
START = re.compile(r"^(\S+)\s+RUN_START\s*$")


def aware_time(value: str) -> datetime:
    moment = datetime.fromisoformat(value)
    if moment.utcoffset() is None:
        raise ValueError(f"timestamp has no UTC offset: {value}")
    return moment


def check(
    freeze_commit: str, records: Path, logs: list[Path], *, require_start: bool = False
) -> list[str]:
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
    failures = []
    for log in logs:
        starts = []
        first_completion = None
        with log.open(encoding="utf-8") as stream:
            for line in stream:
                start = START.fullmatch(line)
                if start is not None:
                    starts.append(aware_time(start[1]))
                    continue
                match = PROGRESS.fullmatch(line)
                if match is None:
                    continue
                timestamp, filename = match.groups()
                written_at = aware_time(timestamp)
                completed[filename] = min(written_at, completed.get(filename, written_at))
                if first_completion is None or written_at < first_completion:
                    first_completion = written_at
        if len(starts) > 1 or (require_start and not starts):
            failures.append(f"{log}: expected one RUN_START timestamp, found {len(starts)}")
        elif starts:
            started_at = starts[0]
            if started_at < frozen_at:
                failures.append(
                    f"{log}: start {started_at.isoformat()} precedes freeze {frozen_at.isoformat()}"
                )
            if first_completion is not None and first_completion < started_at:
                failures.append(f"{log}: a completion precedes RUN_START")

    failures.extend(
        f"{filename}: no timestamp in supplied logs"
        for filename in sorted(filenames - completed.keys())
    )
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
    parser.add_argument(
        "--require-start", action="store_true", help="require one timestamped RUN_START per log"
    )
    args = parser.parse_args()
    try:
        failures = check(
            args.freeze_commit, args.records, args.log, require_start=args.require_start
        )
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(2, f"error: {error}\n")
    for failure in failures:
        print(f"FAIL {failure}")
    if failures:
        return 1
    if args.require_start:
        print(f"PASS all supplied starts and completions are at or after {args.freeze_commit}")
    else:
        print(
            "PASS all supplied records have logged completion times "
            f"at or after {args.freeze_commit}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
