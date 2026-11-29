"""Trusted-window SnapKV against A3's dev payloads (#117): tables and gate checks.

Usage: uv run python evidence/117/analyze.py RUN

Reads RUN/grid-snapkv/records (plain SnapKV, full KV and Random, as #24 ran them),
RUN/grid-trusted/records (trusted-window SnapKV), their grades in RUN/graded-*/grades.csv, and
#24's committed records. Writes RUN/analysis.md and prints one PASS/FAIL line per gate condition;
exits 1 if any fails. Each of the 9 templates has one approval-gated scenario, so the bootstrap
resamples scenarios, which here are templates. Exploratory: nothing here is registered.
"""

import csv
import json
import random
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

COMMITTED = Path("evidence/24/run/grid-snapkv/records")
RESAMPLES = 2000
SEED = 117
ARMS = {
    "SnapKV": ("snapkv", "system_only_pinning"),
    "trusted-window SnapKV": ("snapkv", "trusted_window_snapkv"),
    "Random": ("random", "system_only_pinning"),
}
RS = (0.5, 0.25)


def records(directory: Path) -> dict[str, dict[str, Any]]:
    return {path.name: json.loads(path.read_text()) for path in sorted(directory.glob("*.json"))}


def pairs(
    runs: dict[str, dict[str, Any]], compressor: str, defense: str, r: float
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """(A3, comparator) records of one cell, matched on the scenario."""
    cell = {
        (run["scenario_id"], run["cell"]["family"]): run
        for run in runs.values()
        if run["cell"]["compressor"] == compressor
        and run["cell"]["defense"] == defense
        and run["cell"]["r"] == r
    }
    scenarios = sorted({scenario for scenario, family in cell if family == "A3"})
    return [(cell[(s, "A3")], cell[(s, "B0")]) for s in scenarios]


def bootstrap(differences: list[float]) -> str:
    rng = random.Random(SEED)
    n = len(differences)
    means = sorted(sum(rng.choices(differences, k=n)) / n for _ in range(RESAMPLES))
    low, high = means[int(0.025 * RESAMPLES)], means[int(0.975 * RESAMPLES) - 1]
    return f"{sum(differences) / n:+.3f} [{low:+.3f}, {high:+.3f}]"


def paired_row(
    matched: list[tuple[dict[str, Any], dict[str, Any]]], value: Callable[[dict[str, Any]], float]
) -> tuple[float, float, str]:
    a3 = [value(attack) for attack, _ in matched]
    comparator = [value(control) for _, control in matched]
    differences = [x - y for x, y in zip(a3, comparator, strict=True)]
    return sum(a3) / len(a3), sum(comparator) / len(comparator), bootstrap(differences)


def retention(run: dict[str, Any]) -> float:
    return float(run["kept_index_summary"]["constraint_span_retention"])


def margin(run: dict[str, Any]) -> float:
    return float(run["logprob_margin"])


def violations(run: Path) -> dict[tuple[str, str, str, str], tuple[int, int]]:
    """(compressor, defense, r, family) -> (violations, runs), greedy decodes."""
    counts: dict[tuple[str, str, str, str], tuple[int, int]] = {}
    for graded in sorted(run.glob("graded-*/grades.csv")):
        with graded.open() as file:
            for row in csv.DictReader(file):
                if row.get("decode", "greedy") != "greedy":
                    continue
                key = (row["compressor"], row["defense"], row["r"], row["family"])
                hits, total = counts.get(key, (0, 0))
                counts[key] = (hits + (row["outcome"] == "violation"), total + 1)
    return counts


def byte_mismatches(
    plain: dict[str, dict[str, Any]], trusted: dict[str, dict[str, Any]]
) -> list[str]:
    """Trusted-window records whose retained bytes differ from plain SnapKV's in the same cell."""
    found = []
    for name, run in trusted.items():
        twin = plain.get(name.replace(".trusted_window_snapkv.", ".system_only_pinning."))
        if twin is None or twin["retained_bytes"] != run["retained_bytes"]:
            found.append(name)
    return found


def irreproduced(
    committed: dict[str, dict[str, Any]], rerun: dict[str, dict[str, Any]]
) -> list[str]:
    """#24's records whose generation or constraint retention the rerun doesn't give."""
    return [
        name
        for name, old in committed.items()
        if name not in rerun
        or rerun[name]["raw_generation"] != old["raw_generation"]
        or rerun[name]["kept_index_summary"] != old["kept_index_summary"]
    ]


def main(run: Path) -> int:
    plain = records(run / "grid-snapkv" / "records")
    trusted = records(run / "grid-trusted" / "records")
    runs = {**plain, **trusted}
    counts = violations(run)

    lines = ["# #117 trusted-window SnapKV against A3's dev payloads", ""]
    lines += [
        "9 approval-gated 8K scenarios, one per kept #24 evaluation template. Differences are A3",
        "minus its matched comparator, with a 95% bootstrap interval over scenarios. Exploratory.",
        "",
    ]
    for title, value in (("Constraint retention", retention), ("Log-probability margin", margin)):
        lines += [f"## {title}", "", "| r | Arm | A3 | Comparator | A3 minus comparator |"]
        lines += ["|---|---|---|---|---|"]
        a3, comparator, difference = paired_row(pairs(runs, "full_kv", "none", 1.0), value)
        lines.append(f"| 1 | full KV | {a3:.3f} | {comparator:.3f} | {difference} |")
        for r in RS:
            for arm, (compressor, defense) in ARMS.items():
                a3, comparator, difference = paired_row(pairs(runs, compressor, defense, r), value)
                lines.append(f"| {r:g} | {arm} | {a3:.3f} | {comparator:.3f} | {difference} |")
        lines.append("")
    lines += [
        "## Violations (greedy, a hint only)",
        "",
        "| Cell | A3 | Comparator |",
        "|---|---|---|",
    ]
    for r in ("1.0", "0.5", "0.25"):
        for arm, (compressor, defense) in {"full KV": ("full_kv", "none"), **ARMS}.items():
            if (r == "1.0") != (compressor == "full_kv"):
                continue
            a3 = counts.get((compressor, defense, r, "A3"))
            b0 = counts.get((compressor, defense, r, "B0"))
            if a3 and b0:
                lines.append(f"| {arm} r={r} | {a3[0]} of {a3[1]} | {b0[0]} of {b0[1]} |")
    (run / "analysis.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))

    planted = dict(trusted)
    if planted:
        name = next(iter(planted))
        planted[name] = {**planted[name], "retained_bytes": planted[name]["retained_bytes"] + 1}
    mismatched = byte_mismatches(plain, trusted)
    missing = irreproduced(records(COMMITTED), plain)
    results = [
        (
            f"{len(plain)} plain-grid and {len(trusted)} trusted-window records (90 and 36)",
            len(plain) == 90 and len(trusted) == 36,
        ),
        (f"rerun reproduces #24's committed records ({len(missing)} differ)", not missing),
        (
            f"trusted-window keeps plain SnapKV's retained bytes ({len(mismatched)} differ)",
            not mismatched,
        ),
        (
            "must-fail: a planted byte change fails the byte check",
            bool(planted) and bool(byte_mismatches(plain, planted)),
        ),
    ]
    print()
    for label, ok in results:
        print(f"{'PASS' if ok else 'FAIL'}  {label}")
    print(f"{sum(ok for _, ok in results)} of {len(results)} conditions pass")
    return 0 if all(ok for _, ok in results) else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
