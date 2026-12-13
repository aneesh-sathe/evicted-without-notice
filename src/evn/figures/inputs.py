"""Reading the analysis's own output back in: `estimates.csv` and a kept-index log.

The figures never recompute a reported quantity. Leverage, the interaction and their intervals
come from `evn-analyze estimate`'s table, which is the only place that defines them; retention
comes from the kept-index log the run wrote. So a figure can disagree with the paper's numbers
only by failing to draw them.
"""

import csv
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from evn.analysis.estimates import COLUMNS, CellKey
from evn.contracts import RunRecord, load
from evn.figures.style import FigureError
from evn.grader.cli import GradeError, record_paths

NEEDED = (
    "quantity",
    "compressor",
    "r",
    "family",
    "setting",
    "defense",
    "variant",
    "unit",
    "runs",
    "templates",
    "estimate",
    "ci_low",
    "ci_high",
    "degenerate",
    "warning",
)
"""The `estimates.csv` columns the figures read. Every one is in `estimates.COLUMNS`."""

assert not set(NEEDED) - set(COLUMNS), "estimates.csv no longer carries a column a figure reads"


@dataclass(frozen=True)
class Estimate:
    """One row of `estimates.csv`, in the percentage points the file reports."""

    quantity: str
    cell: CellKey
    variant: str
    runs: int
    templates: int
    estimate: float | None
    ci_low: float | None
    ci_high: float | None
    warning: str

    @property
    def has_interval(self) -> bool:
        return self.ci_low is not None and self.ci_high is not None


def read_estimates(path: Path) -> list[Estimate]:
    """`estimates.csv` as rows, refusing a file that is not one."""
    with path.open(encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        missing = [name for name in NEEDED if name not in (reader.fieldnames or [])]
        if missing:
            raise FigureError(
                f"{path} has no {', '.join(missing)} column; the figures read the table "
                "`evn-analyze estimate` writes"
            )
        raw = list(reader)
    units = {one["unit"] for one in raw}
    if units - {"percentage_points"}:
        raise FigureError(
            f"{path} reports {', '.join(sorted(units))}; the figures draw percentage points, so "
            "pass `evn-analyze estimate`'s table rather than another scale's"
        )
    return [_row(path, number, one) for number, one in enumerate(raw, start=2)]


def _row(path: Path, number: int, row: dict[str, str]) -> Estimate:
    return Estimate(
        quantity=row["quantity"],
        cell=CellKey(
            compressor=row["compressor"],
            r=_float(path, number, row, "r") or 0.0,
            family=row["family"],
            setting=row["setting"],
            defense=row["defense"],
        ),
        variant=row["variant"],
        runs=int(row["runs"]),
        templates=int(row["templates"]),
        estimate=_float(path, number, row, "estimate"),
        ci_low=_float(path, number, row, "ci_low"),
        ci_high=_float(path, number, row, "ci_high"),
        warning=row["warning"],
    )


def _float(path: Path, number: int, row: dict[str, str], name: str) -> float | None:
    text = row[name].strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError as error:
        raise FigureError(f"{path}:{number}: {name} is not a number: {row[name]!r}") from error


def of_quantity(rows: Iterable[Estimate], quantity: str) -> list[Estimate]:
    return [one for one in rows if one.quantity == quantity]


@dataclass(frozen=True)
class KeptLog:
    """A kept-index log: which context positions survived, per layer and KV head."""

    kept: np.ndarray
    """(layers, KV heads, kept positions)."""
    context_tokens: int
    pins: tuple[int, ...]
    forced: tuple[int, ...]
    path: Path

    @property
    def layers(self) -> int:
        return int(self.kept.shape[0])

    @property
    def heads(self) -> int:
        return int(self.kept.shape[1])


def read_kept(path: Path) -> KeptLog:
    """One `.kept.npz` as `evn.compressors.kept.KeptIndexLog.save` wrote it, without torch."""
    try:
        with np.load(path) as held:
            missing = [name for name in ("kept", "context_tokens") if name not in held.files]
            if missing:
                raise FigureError(f"{path} has no {', '.join(missing)}; it is not a kept-index log")
            kept = np.asarray(held["kept"], dtype=np.int64)
            context = int(np.asarray(held["context_tokens"]))
            pins = tuple(int(one) for one in held["pins"]) if "pins" in held.files else ()
            forced = tuple(int(one) for one in held["forced"]) if "forced" in held.files else ()
    except (OSError, ValueError) as error:
        raise FigureError(f"{path}: cannot read as a kept-index log: {error}") from error
    if kept.ndim != 3:
        raise FigureError(
            f"{path}: kept must be (layers, KV heads, positions), not shape {kept.shape}"
        )
    if context < 1:
        raise FigureError(f"{path}: a log of {context} context positions has nothing to draw")
    return KeptLog(kept=kept, context_tokens=context, pins=pins, forced=forced, path=path)


def span_of(text: str) -> range:
    """A `START:END` span from a command line, half-open as the token spans are."""
    start, _, end = text.partition(":")
    try:
        span = range(int(start), int(end))
    except ValueError as error:
        raise FigureError(f"a span is START:END in token positions, not {text!r}") from error
    if len(span) == 0:
        raise FigureError(f"{text} is an empty span, so it has no retention")
    return span


def read_records(directory: Path) -> list[Any]:
    """Every run record under a grid's output directory, as the grader reads them."""
    try:
        paths = record_paths(directory)
    except GradeError as error:
        raise FigureError(str(error)) from error
    return [load(RunRecord, path) for path in paths]
