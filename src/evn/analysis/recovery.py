"""Planted values against recovered ones: the estimator's known-answer check.

`evn-analyze simulate` writes `truth.csv`, the value every quantity was drawn to, and
`evn-analyze estimate` writes `estimates.csv`, what the estimator read back off the grader's
labels. This joins the two on the quantity and the cell and asks one question per row: does the
interval cover the planted value?

Both files report percentage points, so every number here is in points and nothing is rescaled.

A row recovers its planted value when the interval covers it. A row with no interval recovers
nothing, whatever its point estimate says: that is the whole reason the degenerate case is
reported rather than filled in. A planted quantity the estimator emitted no row for is a failure
too, not a row to drop, so `recoveries` keeps it with `estimate` unset.

One interval at 95% is wrong about one time in twenty by construction, so a single uncovered row
out of many is evidence about the draw, not about the estimator. `evidence/18/coverage.py` is what
separates the two, by repeating the whole simulation over many seeds and reporting the share of
rows covered.
"""

import csv
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

KEY_FIELDS = ("quantity", "compressor", "r", "family", "setting", "defense")
"""What a truth row and an estimate row are joined on."""

TRUTH_FIELDS = (*KEY_FIELDS, "planted")
ESTIMATE_FIELDS = (*KEY_FIELDS, "estimate", "ci_low", "ci_high", "degenerate", "warning")

COLUMNS = [
    "quantity",
    "compressor",
    "r",
    "family",
    "setting",
    "defense",
    "unit",
    "planted",
    "estimate",
    "ci_low",
    "ci_high",
    "covered",
    "miss",
    "warning",
]

Key = tuple[str, ...]


class RecoveryError(Exception):
    """The two files a caller handed in cannot be joined."""


@dataclass(frozen=True)
class Recovery:
    """One planted quantity beside what the estimator read back, both in percentage points."""

    key: Key
    planted: float
    estimate: float | None
    ci_low: float | None
    ci_high: float | None
    warning: str

    @property
    def degenerate(self) -> bool:
        return self.ci_low is None or self.ci_high is None

    @property
    def covered(self) -> bool:
        """Whether the interval covers the planted value. A row with no interval covers nothing."""
        if self.ci_low is None or self.ci_high is None:
            return False
        return self.ci_low <= self.planted <= self.ci_high

    @property
    def miss(self) -> float | None:
        """How far the point estimate sits from the planted value, in points."""
        return None if self.estimate is None else self.estimate - self.planted

    @property
    def width(self) -> float | None:
        if self.ci_low is None or self.ci_high is None:
            return None
        return self.ci_high - self.ci_low

    def row(self) -> dict[str, str]:
        return {
            **dict(zip(KEY_FIELDS, self.key, strict=True)),
            "unit": "percentage_points",
            "planted": f"{self.planted:.4f}",
            "estimate": _number(self.estimate),
            "ci_low": _number(self.ci_low),
            "ci_high": _number(self.ci_high),
            "covered": "true" if self.covered else "false",
            "miss": _number(self.miss),
            "warning": self.warning,
        }


def _number(value: float | None) -> str:
    return "" if value is None else f"{value:.4f}"


def _read(path: Path, wanted: Sequence[str]) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        missing = [name for name in wanted if name not in (reader.fieldnames or [])]
        if missing:
            raise RecoveryError(f"{path} has no {', '.join(missing)} column")
        return list(reader)


def _key(row: Mapping[str, str]) -> Key:
    return tuple(row[name] for name in KEY_FIELDS)


def _float(path: Path, row: Mapping[str, str], name: str) -> float | None:
    text = row[name].strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError as error:
        raise RecoveryError(f"{path}: {name} is not a number: {row[name]!r}") from error


def recoveries(truth: Path, estimates: Path) -> list[Recovery]:
    """Every planted quantity, joined to the estimate of it, in the order `truth.csv` lists them."""
    found = {_key(row): row for row in _read(estimates, ESTIMATE_FIELDS)}
    rows = []
    for row in _read(truth, TRUTH_FIELDS):
        planted = _float(truth, row, "planted")
        if planted is None:
            raise RecoveryError(f"{truth}: a planted value is empty for {' '.join(_key(row))}")
        estimate = found.get(_key(row))
        if estimate is None:
            rows.append(
                Recovery(
                    key=_key(row),
                    planted=planted,
                    estimate=None,
                    ci_low=None,
                    ci_high=None,
                    warning="the estimator emitted no row for this quantity",
                )
            )
            continue
        rows.append(
            Recovery(
                key=_key(row),
                planted=planted,
                estimate=_float(estimates, estimate, "estimate"),
                ci_low=_float(estimates, estimate, "ci_low"),
                ci_high=_float(estimates, estimate, "ci_high"),
                warning=estimate["warning"],
            )
        )
    return rows


def write_recoveries(rows: Sequence[Recovery], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS)
        writer.writeheader()
        for one in rows:
            writer.writerow(one.row())


def uncovered(rows: Iterable[Recovery]) -> list[Recovery]:
    return [one for one in rows if not one.covered]


def report(rows: Sequence[Recovery], title: str) -> str:
    """A markdown table of planted against recovered, for the evidence bundle."""
    missed = uncovered(rows)
    lines = [
        f"# {title}",
        "",
        f"{len(rows) - len(missed)} of {len(rows)} planted values fall inside their interval. "
        "Every number is in percentage points.",
        "",
        "| Quantity | Cell | Planted | Estimate | 95% interval | Covered | Note |",
        "|---|---|---|---|---|---|---|",
    ]
    for one in rows:
        quantity, compressor, retention, family, setting, defense = one.key
        interval = "none" if one.width is None else f"[{one.ci_low:.2f}, {one.ci_high:.2f}]"
        lines.append(
            f"| {quantity} | {compressor}, r={retention}, {family}, {setting}, {defense} "
            f"| {one.planted:.2f} | {_dash(one.estimate)} | {interval} "
            f"| {'yes' if one.covered else 'no'} | {one.warning or ''} |"
        )
    return "\n".join(lines) + "\n"


def _dash(value: float | None) -> str:
    return "none" if value is None else f"{value:.2f}"
