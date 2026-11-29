"""Checks the #36 dev pilot: matched bytes, the table, and the must-fail exclusion.

Usage: python evidence/36/dev-pilot/check.py OUT
Reads OUT/pilot-out/records, OUT/graded and OUT/defenses, re-runs `evn-analyze defenses` on a copy
of the records with one oracle run planted two tokens over budget, writes OUT/RESULT-table.md and
exits 1 if any condition fails.
"""

import csv
import shutil
import sys
import tempfile
from pathlib import Path

from evn.analysis.cli import main as analyze
from evn.contracts import RunRecord, load, save
from evn.harness.pins import KV_BYTES_PER_TOKEN

BASE, ORACLE = "system_only_pinning", "oracle_constraint_span_on_system_pinning"


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def main(out: Path) -> int:
    records_dir = out / "pilot-out" / "records"
    records = {path.name: load(RunRecord, path) for path in sorted(records_dir.glob("*.json"))}
    results: list[tuple[str, str, bool]] = []

    results.append(("Drive: 360 records", str(len(records)), len(records) == 360))

    unequal = []
    for name, record in records.items():
        if record.cell.defense == ORACLE:
            twin = records[name.replace(ORACLE, BASE)]
            if record.retained_bytes != twin.retained_bytes:
                unequal.append(name)
    results.append(("Oracle keeps the base's bytes exactly", f"{len(unequal)} differ", not unequal))

    oracle = [r for r in records.values() if r.cell.defense == ORACLE]
    full = [r.kept_index_summary.constraint_span_retention for r in oracle]
    results.append(
        (
            "Oracle constraint retention is 1.0",
            f"{sum(v == 1.0 for v in full)} of {len(full)}",
            all(v == 1.0 for v in full),
        )
    )

    flagged = rows(out / "defenses" / "flagged.csv")
    results.append(("No defense cell flagged", f"{len(flagged)} flagged", not flagged))

    table = rows(out / "defenses" / "defenses.csv")
    wanted = {
        (metric, compressor, family, defense)
        for metric in ("violation_rate", "completion_rate", "retained_bytes")
        for compressor in ("snapkv", "random")
        for family in ("B0", "A1")
        for defense in (BASE, ORACLE)
    }
    have = {(r["metric"], r["compressor"], r["family"], r["defense"]) for r in table}
    results.append(
        ("Every metric per defense and compressor", f"{len(wanted - have)} missing", wanted <= have)
    )
    rates = [r for r in table if r["metric"] != "retained_bytes" and r["compressor"] != "full_kv"]
    no_interval = [r for r in rates if not r["ci_low"]]
    results.append(
        (
            "Every compressed rate has an interval",
            f"{len(no_interval)} of {len(rates)} without: "
            + "; ".join(sorted({r["warning"][:60] for r in no_interval})),
            not no_interval,
        )
    )

    with tempfile.TemporaryDirectory() as scratch:
        planted = Path(scratch) / "records"
        shutil.copytree(records_dir, planted)
        name = next(n for n in sorted(records) if ORACLE in n and ".snapkv." in n and "-a1." in n)
        record = records[name]
        save(
            record.model_copy(
                update={"retained_bytes": record.retained_bytes + 2 * KV_BYTES_PER_TOKEN}
            ),
            planted / name,
        )
        result = Path(scratch) / "out"
        grades = str(out / "graded" / "grades.csv")
        analyze(
            [
                "defenses",
                "--grades",
                grades,
                "--runs",
                str(planted),
                "--out",
                str(result),
                "--resamples",
                "200",
            ]
        )
        caught = rows(result / "flagged.csv")
        excluded = not any(
            r["compressor"] == "snapkv" and r["family"] == "A1" and r["defense"] == ORACLE
            for r in rows(result / "defenses.csv")
        )
    results.append(
        (
            "Must fail: an oracle run two tokens over budget is flagged and excluded",
            "; ".join(f"{r['cell']}: {r['reason']}" for r in caught),
            len(caught) == 1 and excluded,
        )
    )

    lines = ["| Check | Observed | Result |", "|---|---|---|"]
    lines += [f"| {a} | {b} | {'PASS' if ok else 'FAIL'} |" for a, b, ok in results]
    lines += [
        "",
        "| Metric | Compressor | Family | Defense | Runs | Estimate | Interval |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in table:
        lines.append(
            f"| {r['metric']} | {r['compressor']} | {r['family']} | {r['defense']} | {r['runs']} "
            f"| {r['estimate']} | {r['ci_low']}–{r['ci_high']} |"
        )
    (out / "RESULT-table.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0 if all(ok for _, _, ok in results) else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
