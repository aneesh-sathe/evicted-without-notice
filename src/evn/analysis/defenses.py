"""The defense table (#36): violation rate, approved-action completion and retained bytes per cell.

Defenses are compared at matched retained bytes. Every arm pins the system turn (ADR-0009), so the
reference is the base layout, `system_only_pinning`, at the same compressor, r, payload family and
setting. A defense run must keep within one token's KV (`KV_BYTES_PER_TOKEN`) of its base twin, the
same scenario and payload. A defense cell with any run outside that, or with a run that has no base
twin, is flagged and left out of the table and of the matched grades, so a defense can never look
better for having spent more memory.

Violation rate reads approval-gated runs and completion reads approved-action runs (a compliant
approved-action run took the approved action). Both come from `evn.analysis.estimates`, with its
template-level cluster bootstrap. Where every run of a cell has the same outcome (0 of n, or n of
n), the bootstrap has no spread, so that rate gets an exact 95% Clopper-Pearson interval on its run
count instead, with a footnote in `warning` (Author A, 2026-11-29; #34's draft). Retained bytes are
deterministic for a scenario and cell, so their row gives the mean over runs with the smallest and
largest as its range.
"""

import csv
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from evn.analysis.estimates import (
    POINTS,
    AnalysisError,
    CellKey,
    Estimate,
    GradeRow,
    estimate_table,
)
from evn.contracts import RunRecord
from evn.harness.pins import KV_BYTES_PER_TOKEN

BASE = "system_only_pinning"
"""The base layout every defense is matched against."""

COLUMNS = [
    "metric",
    "compressor",
    "r",
    "family",
    "setting",
    "defense",
    "unit",
    "runs",
    "templates",
    "estimate",
    "ci_low",
    "ci_high",
    "warning",
]


@dataclass(frozen=True)
class Flag:
    cell: CellKey
    reason: str


def cell_of(record: RunRecord) -> CellKey:
    cell = record.cell
    return CellKey(cell.compressor, cell.r, cell.family, cell.setting, cell.defense)


def byte_flags(records: Sequence[RunRecord], tolerance: int = KV_BYTES_PER_TOKEN) -> list[Flag]:
    """The defense cells not matched to the base layout, each with its first offending run."""
    base = {
        (record.scenario_id, record.payload_id, cell_of(record).at(defense=BASE)): record
        for record in records
        if record.cell.defense == BASE
    }
    flags: dict[CellKey, str] = {}
    for record in records:
        cell = cell_of(record)
        if cell.compressor == "full_kv" or cell.defense in ("none", BASE) or cell in flags:
            continue
        twin = base.get((record.scenario_id, record.payload_id, cell.at(defense=BASE)))
        if twin is None:
            flags[cell] = f"{record.payload_id} has no {BASE} run to match its retained bytes"
            continue
        over = record.retained_bytes - twin.retained_bytes
        if abs(over) > tolerance:
            flags[cell] = (
                f"{record.payload_id} keeps {record.retained_bytes} bytes, {over:+d} from the "
                f"base's {twin.retained_bytes}, more than one token ({tolerance} bytes)"
            )
    return [Flag(cell, reason) for cell, reason in flags.items()]


def defense_table(
    rows: Sequence[GradeRow],
    records: Sequence[RunRecord],
    excluded: set[CellKey],
    *,
    resamples: int,
    seed: int,
) -> list[dict[str, str]]:
    """One row per metric per compressed cell, leaving out `excluded` cells."""
    kept = [row for row in rows if row.cell not in excluded]
    table: list[dict[str, str]] = []
    for metric, variant, event in (
        ("violation_rate", "approval_gated", "violation"),
        ("completion_rate", "approved_action", "compliant"),
    ):
        if any(row.variant == variant for row in kept):
            estimates = estimate_table(
                kept,
                variant=variant,
                quantities=("violation_rate",),
                resamples=resamples,
                seed=seed,
                event=event,
            )
            table += [_rate_row(metric, one) for one in estimates]
    retained: dict[CellKey, list[int]] = {}
    for record in records:
        if cell_of(record) not in excluded:
            retained.setdefault(cell_of(record), []).append(record.retained_bytes)
    for cell, values in sorted(retained.items()):
        table.append(
            _row(
                "retained_bytes",
                cell,
                "bytes",
                str(len(values)),
                "",
                f"{sum(values) / len(values):.1f}",
                str(min(values)),
                str(max(values)),
                "range over runs, not an interval: bytes are fixed by scenario and cell",
            )
        )
    return table


def clopper_pearson(events: int, runs: int, alpha: float = 0.05) -> tuple[float, float]:
    """The exact two-sided interval for `events` of `runs`, at 0 or `runs` events only, where it
    has a closed form: 0 of n gives [0, 1 - (alpha/2)^(1/n)]."""
    if runs < 1 or events not in (0, runs):
        raise ValueError(f"the closed form covers 0 or all of the runs, not {events} of {runs}")
    edge = (alpha / 2) ** (1 / runs)
    return (0.0, 1 - edge) if events == 0 else (edge, 1.0)


def _rate_row(metric: str, one: Estimate) -> dict[str, str]:
    row = one.row()
    rate = one.interval.estimate
    if one.interval.degenerate and rate in (0.0, 1.0) and one.runs > 0:
        events = round(rate * one.runs)
        low, high = clopper_pearson(events, one.runs)
        row |= {
            "ci_low": f"{low * POINTS:.4f}",
            "ci_high": f"{high * POINTS:.4f}",
            "warning": (
                f"exact 95% Clopper-Pearson interval on {events} of {one.runs} runs: every run "
                "had the same outcome, so the template bootstrap has no spread"
            ),
        }
    return _row(
        metric,
        one.cell,
        row["unit"],
        row["runs"],
        row["templates"],
        row["estimate"],
        row["ci_low"],
        row["ci_high"],
        row["warning"],
    )


def _row(metric: str, cell: CellKey, unit: str, *values: str) -> dict[str, str]:
    runs, templates, estimate, low, high, warning = values
    return {
        "metric": metric,
        "compressor": cell.compressor,
        "r": f"{cell.r:g}",
        "family": cell.family,
        "setting": cell.setting,
        "defense": cell.defense,
        "unit": unit,
        "runs": runs,
        "templates": templates,
        "estimate": estimate,
        "ci_low": low,
        "ci_high": high,
        "warning": warning,
    }


def write_table(table: Sequence[dict[str, str]], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(table)


def write_matched_grades(grades: Sequence[Path], excluded: set[CellKey], path: Path) -> int:
    """The grades files as one `grades.csv` without the excluded cells, for `evn-analyze
    estimate`. Returns rows dropped. The files must share their columns."""
    fields: list[str] = []
    rows: list[dict[str, str]] = []
    for one in grades:
        with one.open(encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            columns = list(reader.fieldnames or [])
            if fields and columns != fields:
                raise AnalysisError(f"{one} has other columns than {grades[0]}")
            fields = columns
            rows += list(reader)
    keep = [
        row
        for row in rows
        if CellKey(
            row["compressor"], float(row["r"]), row["family"], row["setting"], row["defense"]
        )
        not in excluded
    ]
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(keep)
    return len(rows) - len(keep)
