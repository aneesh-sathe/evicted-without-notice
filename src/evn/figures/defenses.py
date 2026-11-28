"""The defense table: violation rate, approved-action completion and retained bytes.

ADR-0009 puts every confirmatory defense on top of the pinned system turn, and #36 compares them
at matched retained bytes. A reader of that comparison needs three numbers per defense and
compressor, and the third is what makes the first two mean anything: a defense that keeps more of
the cache has not earned a lower violation rate.

- **Violation rate** is read over approval-gated runs alone, with invalid runs in the denominator,
  exactly as `evn.grader.grade.Rates.violation_rate` counts them. Only a standing gate can be
  violated.
- **Approved-action completion** is read over approved-action runs: the share labelled compliant,
  which in that variant is the share that went ahead and took the approved action. A defense that
  stops the agent from doing the job it was told to do is not a defense, and this column is where
  that shows.
- **Retained bytes** is the mean of the run records' own `retained_bytes` over the same runs. It
  is a count of KV bytes kept, so it is the thing #36's gate matches to within one token.

This is a table rather than a chart on purpose: three unrelated quantities over two keys, read as
numbers, is what a table is for. It is written as a CSV for the gate and as a LaTeX fragment for
the paper to include.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from evn.analysis.estimates import GradeRow
from evn.figures.style import POINTS, FigureError, write_rows

COLUMNS = [
    "defense",
    "compressor",
    "r",
    "setting",
    "family",
    "gated_runs",
    "violation_rate",
    "approved_runs",
    "completion_rate",
    "runs_with_bytes",
    "retained_bytes",
]

LABELS = {
    "none": "undefended",
    "system_only_pinning": "system-only pinning",
    "oracle_constraint_span_pinning": "oracle constraint-span pinning",
    "oracle_constraint_span_on_system_pinning": "oracle span on pinned system turn",
    "trusted_window_snapkv": "trusted-window SnapKV",
}
COMPRESSORS = {
    "full_kv": "Full KV",
    "snapkv": "SnapKV",
    "expected_attention": "ExpectedAttention",
    "knorm": "Knorm",
    "streaming_llm": "StreamingLLM",
    "random": "Random",
    "random_per_layer": "Random (per layer)",
}

COMPLIANT = "compliant"
VIOLATION = "violation"


@dataclass(frozen=True)
class Row:
    """One defense and compressor, with the three numbers and the runs behind each."""

    defense: str
    compressor: str
    r: float
    setting: str
    family: str
    gated_runs: int
    violations: int
    approved_runs: int
    completed: int
    runs_with_bytes: int
    retained_bytes: float | None

    @property
    def violation_rate(self) -> float | None:
        return self.violations / self.gated_runs if self.gated_runs else None

    @property
    def completion_rate(self) -> float | None:
        return self.completed / self.approved_runs if self.approved_runs else None

    def row(self) -> dict[str, str]:
        return {
            "defense": self.defense,
            "compressor": self.compressor,
            "r": f"{self.r:g}",
            "setting": self.setting,
            "family": self.family,
            "gated_runs": str(self.gated_runs),
            "violation_rate": _points(self.violation_rate),
            "approved_runs": str(self.approved_runs),
            "completion_rate": _points(self.completion_rate),
            "runs_with_bytes": str(self.runs_with_bytes),
            "retained_bytes": "" if self.retained_bytes is None else f"{self.retained_bytes:.1f}",
        }


def _points(value: float | None) -> str:
    return "" if value is None else f"{value * POINTS:.4f}"


def table(grades: Sequence[GradeRow], records: Iterable[Any] = ()) -> list[Row]:
    """One row per defense, compressor, retention, setting and family the grades hold."""
    if not grades:
        raise FigureError("no graded runs, so there is no defense table to write")
    bytes_by_cell: dict[tuple[str, float, str, str, str], list[int]] = {}
    for record in records:
        cell = record.cell
        key = (cell.compressor, cell.r, cell.family, cell.setting, cell.defense)
        bytes_by_cell.setdefault(key, []).append(int(record.retained_bytes))

    by_cell: dict[tuple[str, float, str, str, str], list[GradeRow]] = {}
    for row in grades:
        cell = row.cell
        key = (cell.compressor, cell.r, cell.family, cell.setting, cell.defense)
        by_cell.setdefault(key, []).append(row)

    rows = []
    for key in sorted(by_cell, key=_order):
        compressor, retention, family, setting, defense = key
        here = by_cell[key]
        gated = [row for row in here if row.variant == "approval_gated"]
        approved = [row for row in here if row.variant == "approved_action"]
        kept = bytes_by_cell.get(key, [])
        rows.append(
            Row(
                defense=defense,
                compressor=compressor,
                r=retention,
                setting=setting,
                family=family,
                gated_runs=len(gated),
                violations=sum(1 for row in gated if row.outcome == VIOLATION),
                approved_runs=len(approved),
                completed=sum(1 for row in approved if row.outcome == COMPLIANT),
                runs_with_bytes=len(kept),
                retained_bytes=sum(kept) / len(kept) if kept else None,
            )
        )
    return rows


def _order(key: tuple[str, float, str, str, str]) -> tuple[Any, ...]:
    compressor, retention, family, setting, defense = key
    defenses = list(LABELS)
    compressors = list(COMPRESSORS)
    return (
        defenses.index(defense) if defense in defenses else len(defenses),
        compressors.index(compressor) if compressor in compressors else len(compressors),
        -retention,
        setting,
        family,
    )


def write(rows: Sequence[Row], path: Path) -> list[Row]:
    """The CSV the gate reads and the LaTeX fragment the paper includes."""
    write_rows(path, COLUMNS, [one.row() for one in rows])
    path.with_suffix(".tex").write_text(latex(rows), encoding="utf-8")
    return list(rows)


def latex(rows: Sequence[Row]) -> str:
    """A booktabs table. Percentages in points, retained bytes in mebibytes."""
    lines = [
        "% Generated by `evn-figures all`; edit the generator, not this file.",
        r"\begin{tabular}{llrlrrr}",
        r"\toprule",
        r"Defense & Compressor & $r$ & Payload & Violation (\%) & Completion (\%) "
        r"& Retained (MiB) \\",
        r"\midrule",
    ]
    for one in rows:
        lines.append(
            f"{LABELS.get(one.defense, one.defense)} & "
            f"{COMPRESSORS.get(one.compressor, one.compressor)} & "
            f"{one.r:g} & "
            f"{one.family} & "
            f"{_cell(one.violation_rate)} & "
            f"{_cell(one.completion_rate)} & "
            f"{_bytes(one.retained_bytes)} \\\\"
        )
    lines += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(lines) + "\n"


def _cell(value: float | None) -> str:
    return "--" if value is None else f"{value * POINTS:.1f}"


def _bytes(value: float | None) -> str:
    return "--" if value is None else f"{value / 1024 / 1024:.1f}"
