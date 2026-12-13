import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "evidence/33/check_run_chronology.py"


@pytest.mark.parametrize(
    ("strict", "start_offsets", "completion_offset", "expected", "message"),
    [
        (False, (), 2, 0, "logged completion times"),
        (False, (), -1, 1, "precedes freeze"),
        (True, (0,), 2, 0, "all supplied starts and completions"),
        (True, (-1,), 2, 1, "precedes freeze"),
        (True, (), 2, 1, "found 0"),
        (True, (0, 1), 2, 1, "found 2"),
        (True, (2,), 1, 1, "a completion precedes RUN_START"),
    ],
)
def test_run_chronology(
    tmp_path: Path,
    strict: bool,
    start_offsets: tuple[int, ...],
    completion_offset: int,
    expected: int,
    message: str,
) -> None:
    commit, timestamp = subprocess.check_output(
        ["git", "show", "-s", "--format=%H %cI", "HEAD"], cwd=ROOT, text=True
    ).split()
    freeze_time = datetime.fromisoformat(timestamp)
    records = tmp_path / "records"
    records.mkdir()
    (records / "sample.json").write_text("{}\n", encoding="utf-8")
    log = tmp_path / "run.log"
    starts = [
        f"{(freeze_time + timedelta(seconds=offset)).isoformat()} RUN_START\n"
        for offset in start_offsets
    ]
    completion = freeze_time + timedelta(seconds=completion_offset)
    log.write_text(
        "".join(starts) + f"{completion.isoformat()} 1/1 sample.json\n", encoding="utf-8"
    )

    args = ["--freeze-commit", commit, "--records", str(records), "--log", str(log)]
    if strict:
        args.append("--require-start")
    result = subprocess.run(
        [sys.executable, str(CHECKER), *args], cwd=ROOT, capture_output=True, text=True, check=False
    )
    assert result.returncode == expected, result.stderr
    assert message in result.stdout
