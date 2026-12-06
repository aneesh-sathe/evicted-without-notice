"""Checks for #36's held-out dry run, written to OUT/RESULT-table.md.

The dry run is #36's held-out read with #24's 9 dev evaluation templates in place of the held-out
split. Pass conditions:
- Each grid here equals its `configs/grids/` counterpart except for `grid_id`, `scenarios` and
  `excluded_templates` (held-out template names, which dev scenarios don't have; #152).
- Every grid finished: 180, 36 and 54 records.
- No defense cell is flagged: every one keeps its base twin's bytes, across grids.
- The defense table has violation rate, approved-action completion and retained bytes for SnapKV
  at r = 0.25, assembled, A3 and B0, under the base, trusted-window and oracle-on-system layouts,
  and every rate has an interval (Clopper-Pearson where the bootstrap has no spread).
- The estimates have a leverage reduction for trusted-window SnapKV (H3) and for the oracle (its
  bound) at that cell.
- Must fail: the defense table without the A3 grid flags and excludes the approval-gated defense
  cells, which then have no base twin.
Exits 1 on any failed check. Usage: check.py OUT
"""

import csv
import json
import sys
from pathlib import Path

GRIDS = {
    "held-out-a3-snapkv": 180,
    "held-out-defense-snapkv": 36,
    "held-out-defense-snapkv-approved": 54,
}
LAYOUTS = (
    "system_only_pinning",
    "trusted_window_snapkv",
    "oracle_constraint_span_on_system_pinning",
)
DEFENDED = LAYOUTS[1:]
HERE = Path("evidence/36/held-out-dry-run")


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def main(out: Path) -> int:
    checks: list[tuple[str, object, bool]] = []
    drift = []
    for name in GRIDS:
        mine = json.loads((HERE / f"{name}.json").read_text())
        theirs = json.loads(Path(f"configs/grids/{name}.json").read_text())
        for key in ("grid_id", "scenarios", "excluded_templates"):
            mine.pop(key, None), theirs.pop(key, None)
        if mine != theirs:
            drift.append(name)
    checks.append(
        ("Grids equal the held-out ones but for id, scenarios and exclusions", drift, not drift)
    )
    counts = {
        name: len(list((out / "dry-run" / name / "records").glob("*.json"))) for name in GRIDS
    }
    checks.append(("Drive: 180, 36 and 54 records", counts, counts == GRIDS))
    flagged = rows(out / "defenses" / "flagged.csv")
    checks.append(("No defense cell flagged across grids", len(flagged), not flagged))

    table = rows(out / "defenses" / "defenses.csv")
    cell = {
        (row["metric"], row["family"], row["defense"]): row
        for row in table
        if row["compressor"] == "snapkv" and row["r"] == "0.25" and row["setting"] == "assembled"
    }
    wanted = [
        (metric, family, layout)
        for metric in ("violation_rate", "completion_rate", "retained_bytes")
        for family in ("A3", "B0")
        for layout in LAYOUTS
    ]
    missing = [key for key in wanted if key not in cell]
    checks.append(
        ("Every metric for every layout, A3 and B0", f"{len(missing)} missing", not missing)
    )
    no_interval = [
        key
        for key in wanted
        if key in cell and key[0] != "retained_bytes" and not cell[key]["ci_low"]
    ]
    checks.append(("Every rate has an interval", f"{len(no_interval)} without", not no_interval))

    estimates = rows(out / "estimates" / "estimates.csv")
    reductions = {
        row["defense"]: row
        for row in estimates
        if row["quantity"] == "leverage_reduction"
        and row["compressor"] == "snapkv"
        and row["r"] == "0.25"
        and row["family"] == "A3"
        and row["setting"] == "assembled"
    }
    absent = [one for one in DEFENDED if not reductions.get(one, {}).get("estimate")]
    checks.append(("Leverage reduction for both defenses at the primary cell", absent, not absent))

    refused = {row["cell"] for row in rows(out / "must-fail" / "flagged.csv")}
    expected = {
        f"snapkv.r0.25.{family}.assembled.{one}" for family in ("A3", "B0") for one in DEFENDED
    }
    checks.append(
        (
            "Must fail: without the A3 grid the defense cells have no base twin",
            sorted(refused),
            refused == expected,
        )
    )

    lines = ["| Check | Observed | Result |", "|---|---|---|"]
    lines += [f"| {name} | {seen} | {'PASS' if ok else 'FAIL'} |" for name, seen, ok in checks]
    lines += [
        "",
        "SnapKV, r = 0.25, assembled (dev, 9 templates), percentage points or bytes:",
        "",
        "| Metric | Family | Layout | Runs | Estimate | Interval or range | Note |",
        "|---|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {key[0]} | {key[1]} | {key[2]} | {cell[key]['runs']} | {cell[key]['estimate']} | "
        f"{cell[key]['ci_low']}–{cell[key]['ci_high']} | {cell[key]['warning'][:60]} |"
        for key in wanted
        if key in cell
    ]
    lines += ["", "Leverage reduction against the pinned base, A3, greedy:", ""]
    lines += [
        f"- {one}: {row['estimate']} [{row['ci_low']}, {row['ci_high']}] {row['warning'][:60]}"
        for one, row in reductions.items()
    ]
    (out / "RESULT-table.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0 if all(ok for _, _, ok in checks) else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
