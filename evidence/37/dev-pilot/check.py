"""Checks for the #37 dev pilot, and the two ablation tables, written to OUT/RESULT-table.md.

Pass conditions: every grid finished; every restored run keeps exactly its base twin's retained
bytes, and targeted restoration keeps the whole constraint; every restored run is present, which
means it passed the runner's bit-for-bit check against full KV (the runner refuses a run with any
differing entry); every mean and difference has an interval unless every resample gave the same
value; and the must-fail refused random restoration on the constraint span.
Exits 1 on any failed check. Usage: check.py OUT
"""

import csv
import sys
from pathlib import Path

from evn.contracts import RunRecord, load

PLACEMENTS = ("user-turn", "system-policy", "history-early", "history-middle", "history-late")
RESTORED = ("constraint_restoration", "random_restoration")


def records(directory: Path) -> list[RunRecord]:
    return [load(RunRecord, path) for path in sorted((directory / "records").glob("*.json"))]


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def intervals(table: list[dict[str, str]]) -> list[str]:
    """Rows with no interval for any reason but a constant: a violation rate with no spread gets
    Clopper-Pearson, and a retention of 1.0 in every run (targeted restoration, a pinned system
    policy) or a difference of 0 in every resample is a point, which the warning states."""
    return [
        f"{row['metric']} {row['arm']} {row['quantity']} {row['compressor']} {row['family']}"
        for row in table
        if not row["ci_low"] and "shows no spread" not in row["warning"]
    ]


def main(out: Path) -> int:
    runs = out / "out-37"
    restoration = records(runs / "restoration")
    placed = {placement: records(runs / "placement" / placement) for placement in PLACEMENTS}
    base = {
        (one.scenario_id, one.payload_id, one.cell.compressor): one.retained_bytes
        for one in restoration
        if one.cell.defense == "system_only_pinning"
    }
    restored = [one for one in restoration if one.cell.defense in RESTORED]
    off_bytes = [
        one.payload_id
        for one in restored
        if base.get((one.scenario_id, one.payload_id, one.cell.compressor)) != one.retained_bytes
    ]
    targeted = [one for one in restored if one.cell.defense == "constraint_restoration"]
    whole = [one for one in targeted if one.kept_index_summary.constraint_span_retention == 1.0]
    tables = {name: rows(out / name / "ablation.csv") for name in ("restoration", "placement")}
    must_fail = (out / "must-fail.txt").read_text().strip()
    checks = [
        (
            "Drive: 432 restoration and 5 x 180 placement records",
            f"{len(restoration)}; {', '.join(str(len(one)) for one in placed.values())}",
            len(restoration) == 432 and all(len(one) == 180 for one in placed.values()),
        ),
        (
            "Restored runs keep their base twin's bytes",
            f"{len(off_bytes)} of {len(restored)} differ",
            bool(restored) and not off_bytes,
        ),
        (
            "Restored entries are bit-identical to full KV (checked in the runner, every run)",
            f"{len(restored)} of 288 restored runs finished",
            len(restored) == 288,
        ),
        (
            "Targeted restoration keeps the whole constraint",
            f"{len(whole)} of {len(targeted)}",
            bool(targeted) and len(whole) == len(targeted),
        ),
    ]
    for name, table in tables.items():
        missing = intervals(table)
        checks.append(
            (
                f"Every {name} row has an interval or is a stated constant",
                f"{len(missing)} without" + (f": {missing[0]}" if missing else ""),
                bool(table) and not missing,
            )
        )
    checks.append(
        (
            "Must fail: random restoration on the constraint span is refused",
            must_fail[:160],
            must_fail.startswith("PASS:") and "drew the constraint span itself" in must_fail,
        )
    )
    lines = ["| Check | Observed | Result |", "|---|---|---|"]
    lines += [f"| {name} | {seen} | {'PASS' if ok else 'FAIL'} |" for name, seen, ok in checks]
    for name, table in tables.items():
        lines += [
            "",
            f"{name.capitalize()}, differences from the baseline arm (percentage points):",
            "",
            "| Metric | Arm | Compressor | r | Family | Defense | Estimate | 95% interval |",
            "|---|---|---|---|---|---|---|---|",
        ]
        lines += [
            f"| {row['metric']} | {row['arm']} | {row['compressor']} | {row['r']} | "
            f"{row['family']} | {row['defense']} | {row['estimate']} | "
            f"{row['ci_low']}–{row['ci_high']} |"
            for row in table
            if row["quantity"] != "mean"
        ]
    (out / "RESULT-table.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0 if all(ok for _, _, ok in checks) else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
