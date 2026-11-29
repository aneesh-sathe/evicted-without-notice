"""The exploratory ablations (#37): restoration (H4) and constraint placement, arm against arm.

Both compare arms that ran the same templates: the pinned base, targeted restoration and random
restoration of one grid, or the five constraint placements of one template set. For each cell (the
compressor, r, family and setting, the same in every arm) this reports each arm's mean and each
arm's difference from a baseline arm, over approval-gated greedy runs. Two metrics: the violation
rate, from `grades.csv`, and constraint-span retention, from the run records.

Intervals come from the same template-level cluster bootstrap as `evn.analysis.estimates`: a
resample draws templates with replacement and every arm is read off that same draw, so a
difference stays paired on templates. A violation rate with no spread (0 of n, n of n) gets an
exact Clopper-Pearson interval on its run count instead, as in the defense table. Both ablations are
secondary and exploratory (ADR-0003), so nothing here is a test.
"""

import csv
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from evn.analysis.defenses import clopper_pearson
from evn.analysis.estimates import (
    MIN_CLUSTERS,
    POINTS,
    RESAMPLES,
    AnalysisError,
    CellKey,
    GradeRow,
    interval,
)
from evn.contracts import RunRecord

BASE = "system_only_pinning"
COLUMNS = [
    "metric",
    "arm",
    "quantity",
    "compressor",
    "r",
    "family",
    "setting",
    "defense",
    "runs",
    "templates",
    "estimate",
    "ci_low",
    "ci_high",
    "warning",
]

Totals = dict[str, dict[str, dict[CellKey, tuple[float, int]]]]
"""Arm to template to cell to (sum of values, runs)."""


@dataclass(frozen=True)
class Observation:
    arm: str
    template_id: str
    cell: CellKey
    """The comparison key, the same in every arm."""
    value: float


class ArmOf:
    """Which arm a run belongs to, and its cell with the arm taken out."""

    def __init__(self, by: str) -> None:
        if by not in ("defense", "placement"):
            raise AnalysisError(f"arms are by defense or placement, not {by}")
        self.by = by

    def __call__(self, scenario_id: str, cell: CellKey) -> tuple[str, CellKey]:
        if self.by == "defense":
            return cell.defense, cell.at(defense=BASE)
        _, marker, placement = scenario_id.partition("approval-gated-")
        if not marker:
            raise AnalysisError(f"{scenario_id} names no placement after approval-gated-")
        return placement, cell


def violations(rows: Sequence[GradeRow], arm_of: ArmOf) -> list[Observation]:
    """1 for a violation, else 0, over approval-gated greedy rows; invalid runs count as 0."""
    found = []
    for row in rows:
        if row.variant != "approval_gated" or row.decode is not None:
            continue
        arm, cell = arm_of(row.scenario_id, row.cell)
        found.append(Observation(arm, row.template_id, cell, float(row.outcome == "violation")))
    return found


def retentions(
    records: Sequence[RunRecord], templates: Mapping[str, str], arm_of: ArmOf
) -> list[Observation]:
    """Constraint-span retention of every compressed run with a constraint whose scenario is in
    `templates`, which maps the approval-gated scenarios of the grades to their templates."""
    found = []
    for record in records:
        kept = record.kept_index_summary.constraint_span_retention
        if (
            record.scenario_id not in templates
            or kept is None
            or record.cell.compressor == "full_kv"
        ):
            continue
        one = record.cell
        cell = CellKey(one.compressor, one.r, one.family, one.setting, one.defense)
        arm, key = arm_of(record.scenario_id, cell)
        found.append(Observation(arm, templates[record.scenario_id], key, kept))
    return found


def compare(
    observations: Sequence[Observation],
    baseline: str,
    metric: str,
    *,
    resamples: int = RESAMPLES,
    seed: int = 0,
    alpha: float = 0.05,
    min_clusters: int = MIN_CLUSTERS,
) -> list[dict[str, str]]:
    """Each arm's mean and its difference from `baseline`, per cell the baseline ran."""
    totals: Totals = {}
    for one in observations:
        per = totals.setdefault(one.arm, {}).setdefault(one.template_id, {})
        total, runs = per.get(one.cell, (0.0, 0))
        per[one.cell] = (total + one.value, runs + 1)
    if baseline not in totals:
        raise AnalysisError(f"no runs in the baseline arm {baseline}; arms: {sorted(totals)}")
    names = sorted({name for arm in totals.values() for name in arm})
    cells = sorted({cell for per in totals[baseline].values() for cell in per})
    arms = [baseline, *sorted(set(totals) - {baseline})]

    def mean(arm: str, cell: CellKey, draw: Sequence[str], only: set[str] | None) -> float | None:
        total = runs = 0.0
        for name in draw:
            one = totals[arm].get(name, {}).get(cell)
            if one is not None and (only is None or name in only):
                total, runs = total + one[0], runs + one[1]
        return total / runs if runs else None

    def ran(arm: str, cell: CellKey) -> set[str]:
        return {name for name, per in totals[arm].items() if cell in per}

    shared = {(arm, cell): ran(arm, cell) & ran(baseline, cell) for arm in arms for cell in cells}

    def read(draw: Sequence[str]) -> dict[tuple[str, str, CellKey], float | None]:
        """Each arm's mean over the draw, and its difference from the baseline over the drawn
        templates both arms ran, so a template one arm lacks never unpairs a difference."""
        values: dict[tuple[str, str, CellKey], float | None] = {}
        for cell in cells:
            for arm in arms:
                values[(arm, "mean", cell)] = mean(arm, cell, draw, None)
            for arm in arms[1:]:
                both = shared[(arm, cell)]
                mine, theirs = mean(arm, cell, draw, both), mean(baseline, cell, draw, both)
                values[(arm, "diff", cell)] = (
                    None if mine is None or theirs is None else mine - theirs
                )
        return values

    points = read(names)
    shuffler = random.Random(seed)
    draws = [read(shuffler.choices(names, k=len(names))) for _ in range(resamples)]
    rows = []
    for (arm, kind, cell), point in points.items():
        reading = [arm] if kind == "mean" else [arm, baseline]
        present = [
            name for name in names if all(cell in totals[one].get(name, {}) for one in reading)
        ]
        runs = sum(totals[one][name][cell][1] for one in reading for name in present)
        spread = interval(
            point,
            [draw[(arm, kind, cell)] for draw in draws],
            alpha=alpha,
            clusters=len(present),
            min_clusters=min_clusters,
            missing="" if present else f"no runs of {cell.slug} in {', '.join(reading)}",
        )
        low, high, warning = spread.ci_low, spread.ci_high, spread.warning
        if kind == "mean" and metric == "violation_rate" and point in (0.0, 1.0) and runs:
            if spread.degenerate:
                events = round(point * runs)
                low, high = clopper_pearson(events, runs, alpha)
                warning = f"exact Clopper-Pearson interval on {events} of {runs} runs"
        rows.append(
            {
                "metric": metric,
                "arm": arm,
                "quantity": "mean" if kind == "mean" else f"minus {baseline}",
                "compressor": cell.compressor,
                "r": f"{cell.r:g}",
                "family": cell.family,
                "setting": cell.setting,
                "defense": cell.defense,
                "runs": str(runs),
                "templates": str(len(present)),
                "estimate": _points(point),
                "ci_low": _points(low),
                "ci_high": _points(high),
                "warning": warning,
            }
        )
    return rows


def _points(value: float | None) -> str:
    return "" if value is None else f"{value * POINTS:.4f}"


def write(rows: Sequence[dict[str, str]], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
