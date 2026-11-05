"""Checks the issue #6 pass conditions against the files the drive wrote."""

import json
import re
import sys
from pathlib import Path

run = Path(sys.argv[1])
drive = (run / "remote-drive.txt").read_text()
gate = run / "gate-out"
failures = 0


def check(label: str, held: bool, detail: object = "") -> None:
    global failures
    print(f"{'PASS' if held else 'FAIL'} {label} {detail}")
    failures += not held


def records(name: str) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in (gate / name / "records").glob("*.json")}


uninterrupted, resumed, mixed = records("uninterrupted"), records("resumed"), records("mixed")
counts = re.search(r"records before resume: (\d+), after resume: (\d+)", drive)
before, after = (int(counts[1]), int(counts[2])) if counts else (0, 0)
check("the uninterrupted run has the full grid of 12", len(uninterrupted) == 12, len(uninterrupted))
check("the kill left a partial grid", 0 < before < 12, f"{before} records")
check("the resumed run has exactly the full grid", after == 12 and len(resumed) == 12, after)
check("the same run names, so no gaps or duplicates", set(resumed) == set(uninterrupted))
check("every record is byte-identical to the uninterrupted run", resumed == uninterrupted)

manifest = json.loads((gate / "resumed" / "manifest.json").read_text())
empty = [field for field, value in manifest.items() if value in ("", {}, None, 0, 0.0)]
check("every manifest field is filled", not empty, empty)
check("the manifest names the A100", "A100" in manifest["gpu_type"], manifest["gpu_type"])
print(f"  wall-clock seconds {manifest['wall_clock_seconds']}")

report = json.loads((gate / "resumed" / "rerun-report.json").read_text())
check("the rerun reports a flip rate", report["rerun"] >= 1, report["flip_rate"])

refused = "exit code of the mixed run: 2" in drive and "refused:" in drive
line = next((text for text in drive.splitlines() if "refused:" in text), "")
check("the mixed-backend run was refused", refused, line)
check("the refused run added no records", 0 < len(mixed) < 12, f"{len(mixed)} records")

print("gate conditions hold" if not failures else f"{failures} gate conditions failed")
sys.exit(1 if failures else 0)
