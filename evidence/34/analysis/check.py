"""#34's analysis gate: one PASS or FAIL line per condition, exit 1 if any fails.

Usage: uv run python evidence/34/analysis/check.py RUN

Reads what `commands.sh` wrote into RUN. The infer run on three dev grids must read each plan cell
from the grid that ran it, give every tested cell the leverage that grid's own `estimates.csv`
gives, and give every one-grid hypothesis read (H3 and H5) the interval `estimates.csv` gives,
draw for draw. The known answer and the must-fails are `agreement.py` and the refused run.
"""

import csv
import sys
from pathlib import Path
from typing import Any

PLAN_CELLS = 28
"""ADR-0012's 24 confirmatory cells and StreamingLLM's 4 exploratory ones."""
VERDICTS = ["H1 primary", "H1 ordering", "H2", "H3 trusted_window_snapkv", "H5"]


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def passed(run: Path, step: str) -> bool:
    return (run / f"{step}.txt").read_text(encoding="utf-8").splitlines()[-1] == "exit 0"


def slug(row: dict[str, str]) -> str:
    return f"{row['compressor']}.r{row['r']}.{row['family']}.{row['setting']}.{row['defense']}"


def estimates(path: Path, quantity: str) -> dict[str, dict[str, str]]:
    return {slug(row): row for row in rows(path) if row["quantity"] == quantity}


def source(row: dict[str, str]) -> str:
    """Which dev grid a plan cell must be read from, or "" for one no dev grid ran."""
    if row["setting"] != "assembled":
        return ""
    if row["family"] == "A1":
        return "graded-31"
    return {"snapkv": "graded-base", "expected_attention": "graded-24-ea"}.get(
        row["compressor"], ""
    )


def read_from_its_grid(row: dict[str, str]) -> bool:
    expected = source(row)
    if not expected:
        return row["grades"] == "" and row["p_value"] == ""
    return expected in row["grades"] and row["p_value"] != ""


def main(run: Path) -> int:
    results: list[tuple[str, Any, bool]] = []
    results.append(("checks: pytest, ruff and mypy", "", passed(run, "checks")))
    results.append(("known answer: agreement with #32's p-values", "", passed(run, "agreement")))
    for name in ("grade-31", "grade-24-ea", "infer", "infer-all"):
        results.append((f"{name} ran", "", passed(run, name)))

    inferred = rows(run / "infer" / "inference.csv")
    results.append(("every plan cell has a row", len(inferred), len(inferred) == PLAN_CELLS))
    wrong = [slug(row) for row in inferred if not read_from_its_grid(row)]
    results.append(("each cell is read from the grid that ran it", wrong, not wrong))

    own = {
        "graded-31": estimates(run / "estimates-31" / "estimates.csv", "leverage"),
        "graded-base": estimates(run / "estimates-121" / "estimates.csv", "leverage"),
        "graded-24-ea": estimates(run / "estimates-24-ea" / "estimates.csv", "leverage"),
    }
    differ = [
        slug(row)
        for row in inferred
        if source(row) and own[source(row)][slug(row)]["estimate"] != row["points"]
    ]
    tested = sum(bool(row["p_value"]) for row in inferred)
    results.append(
        (f"each of {tested} tested cells' points equal its grid's leverage", differ, not differ)
    )

    reads = rows(run / "infer" / "hypotheses.csv")
    alone = estimates(run / "estimates-31" / "estimates.csv", "compression_alone")
    reduced = estimates(run / "estimates-121" / "estimates.csv", "leverage_reduction")
    mismatched = []
    compared = 0
    for read in reads:
        one_grid = read["hypothesis"] in ("H5", "H3 trusted_window_snapkv")
        if read["result"] == "untested" or not one_grid:
            continue
        name = read["contrast"].split(" ", 1)[1]
        table = alone if read["hypothesis"] == "H5" else reduced
        expected = table[name]
        compared += 1
        if (read["estimate"], read["ci_low"], read["ci_high"]) != (
            expected["estimate"],
            expected["ci_low"],
            expected["ci_high"],
        ):
            mismatched.append(name)
    results.append(
        (
            f"each of {compared} one-grid H3 and H5 reads has estimates.csv's interval",
            mismatched,
            compared > 0 and not mismatched,
        )
    )
    counts = {
        name: sum(read["hypothesis"] == name for read in reads)
        for name in ("H1 ordering", "H2", "H3 trusted_window_snapkv", "H5")
    }
    results.append(
        (
            "hypotheses.csv has 3 ordering, 12 H2, 1 H3 and 8 H5 reads",
            counts,
            list(counts.values()) == [3, 12, 1, 8],
        )
    )
    verdicts = [row["hypothesis"] for row in rows(run / "infer" / "verdicts.csv")]
    results.append(("verdicts.csv names every hypothesis", verdicts, verdicts == VERDICTS))

    log = (run / "must-fail.txt").read_text(encoding="utf-8")
    refused = log.splitlines()[-1] == "exit 2" and "can be read from" in log
    results.append(("must-fail: one grid in two groups is refused (exit 2)", "", refused))

    print("| Check | Observed | Result |")
    print("|---|---|---|")
    for label, observed, ok in results:
        print(f"| {label} | {observed} | {'PASS' if ok else 'FAIL'} |")
    print(f"\n{sum(ok for _, _, ok in results)} of {len(results)} checks pass")
    return 0 if all(ok for _, _, ok in results) else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
