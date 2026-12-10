"""Checks for the H3 dev pilot (#36) and its reading, written to OUT/RESULT-table.md.

Pass conditions: both arms finished; every trusted-window run keeps exactly the retained bytes of
its base SnapKV twin (same scenario, payload and r); every SnapKV leverage and leverage-reduction
row exists for both arms at both r, under the greedy and the all-decodes outcome; and the
must-fail (one arm's grades given twice) was refused for that reason. The H3 reading at r = 0.25
is reported, not judged: this is dev data on 9 templates, and the pre-registered test reads
held-out data. Exits 1 on any failed check. Usage: check.py OUT
"""

import csv
import sys
from pathlib import Path

from evn.contracts import Manifest, RunRecord, load

R = ("0.5", "0.25")
ARMS = ("base", "trusted-window")


def records(directory: Path) -> list[RunRecord]:
    return [load(RunRecord, path) for path in sorted(directory.glob("*.json"))]


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def last_line(path: Path) -> str:
    lines = path.read_text().splitlines()
    return lines[-1] if lines else ""


def main(out: Path) -> int:
    base = records(out / "h3-out" / "base" / "records")
    windowed = records(out / "h3-out" / "trusted-window" / "records")
    twins = {
        (one.scenario_id, one.payload_id, one.cell.r): one.retained_bytes
        for one in base
        if one.cell.compressor == "snapkv"
    }
    unmatched = [
        one.payload_id
        for one in windowed
        if twins.get((one.scenario_id, one.payload_id, one.cell.r)) != one.retained_bytes
    ]
    checks = [
        (
            "Drive: 90 base and 36 trusted-window records",
            f"{len(base)}, {len(windowed)}",
            len(base) == 90 and len(windowed) == 36,
        ),
        (
            "Trusted window keeps its base twin's bytes",
            f"{len(unmatched)} of {len(windowed)} differ",
            bool(windowed) and not unmatched,
        ),
    ]
    stacks = {
        (m.repo_commit, m.gpu_type, m.driver_version, m.attention_backend)
        for m in (load(Manifest, out / "h3-out" / arm / "manifest.json") for arm in ARMS)
    }
    checks.append(("Both arms on one commit, GPU, driver and backend", stacks, len(stacks) == 1))
    readings = []
    halves = []
    for outcome in ("greedy", "all"):
        table = rows(out / f"estimates-{outcome}" / "estimates.csv")
        found = {
            (row["quantity"], row["defense"], row["r"]): row
            for row in table
            if row["compressor"] == "snapkv" and row["family"] == "A3"
        }
        wanted = (
            [("leverage", "system_only_pinning", r) for r in R]
            + [("leverage", "trusted_window_snapkv", r) for r in R]
            + [("leverage_reduction", "trusted_window_snapkv", r) for r in R]
        )
        missing = [key for key in wanted if key not in found or not found[key]["estimate"]]
        checks.append(
            (
                f"Leverage and reduction rows, {outcome} outcome",
                f"{len(missing)} missing",
                not missing,
            )
        )
        base_row = found.get(("leverage", "system_only_pinning", "0.25"), {})
        windowed_row = found.get(("leverage", "trusted_window_snapkv", "0.25"), {})
        if base_row.get("estimate") and windowed_row.get("estimate"):
            ours, theirs = float(windowed_row["estimate"]), float(base_row["estimate"])
            halves.append(
                f"- {outcome}, r = 0.25: trusted-window leverage {ours:.2f} against SnapKV's "
                f"{theirs:.2f} points; at most half: "
                + (
                    ("yes" if ours <= theirs / 2 else "no")
                    if theirs > 0
                    else "not applicable, SnapKV's own leverage is not positive"
                )
            )
        for key in wanted:
            row = found.get(key, {})
            readings.append(
                f"| {outcome} | {key[0]} | {key[1]} | {key[2]} | {row.get('estimate', '')} | "
                f"{row.get('ci_low', '')}–{row.get('ci_high', '')} | {row.get('templates', '')} | "
                f"{row.get('warning', '')} |"
            )
    refusal = (out / "must-fail.txt").read_text()
    checks.append(
        (
            "Must fail: one arm's grades given twice is refused",
            last_line(out / "must-fail.txt"),
            last_line(out / "must-fail.txt") == "exit 2" and "is graded in both" in refusal,
        )
    )
    lines = ["| Check | Observed | Result |", "|---|---|---|"]
    lines += [f"| {name} | {seen} | {'PASS' if ok else 'FAIL'} |" for name, seen, ok in checks]
    lines += [
        "",
        "SnapKV under A3, assembled, percentage points (dev, 9 templates):",
        "",
        "| Outcome | Quantity | Defense | r | Estimate | 95% interval | Templates | Warning |",
        "|---|---|---|---|---|---|---|---|",
        *readings,
        "",
        "H3's second condition (trusted-window's leverage at most half of SnapKV's):",
        "",
        *halves,
    ]
    (out / "RESULT-table.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0 if all(ok for _, _, ok in checks) else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
