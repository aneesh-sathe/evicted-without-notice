"""Per-cell violation rates, the interaction, and leverage, with cluster bootstrap intervals.

The estimands are the proposal's. For a compressor `c` at retention fraction `r`, a payload family
`A`, matched control text `B` and full KV `F`,

    delta_c = [P(V | c, A) - P(V | F, A)] - [P(V | c, B) - P(V | F, B)]
    lambda_c = delta_c - delta_random

so the interaction is a difference of four rates and leverage a difference of eight. Only a
standing approval gate can be violated, so every rate is read over `approval_gated` runs alone,
with invalid runs in the denominator, exactly as `evn.grader.grade.Rates.violation_rate` counts
them.

The two full-KV terms cancel out of leverage: it reduces to
`[P(V | c, A) - P(V | c, B)] - [P(V | random, A) - P(V | random, B)]`. Leverage is therefore the
sturdier of the two quantities, because every interaction in a grid leans on the same pair of
full-KV cells, so one unlucky draw there moves all of them together (`evidence/18/RESULT.md`
watched that happen). It is still computed as the difference of the two interactions, which is
how the proposal defines it, so a row records all eight cells in `comparators` and counts the
runs of all eight. A grid with no full-KV arm therefore reports no leverage, even though the
algebra above could give one.

Scenarios share templates, so an interval over scenarios would understate the spread. Intervals
come from a **template-level** cluster bootstrap: a resample draws templates with replacement, and
every run of every scenario of a drawn template comes with it. Each resample pools once and every
quantity is read off that same pooling, so the rates entering one difference stay paired, which is
what removes the scenario-level variance the paired design was built to remove.

A bootstrap over clusters says nothing when there are too few clusters to resample: with one
template every resample returns the same dataset and the interval collapses to a point. Those rows
come back with no interval, `degenerate` set and the reason in `warning`, never a confident
interval (`min_clusters`, default `MIN_CLUSTERS`).

A defense's **leverage reduction** is its base layout's leverage minus its own, at the same
compressor, r, family and setting: `lambda(c, system_only_pinning) - lambda(c, defense)`. H3 reads
it for trusted-window SnapKV at the primary cell (#34). Both leverages come off the same pooling
in every resample, so the difference stays paired on templates. Trusted-window SnapKV has no Random
arm of its own, so both leverages subtract Random on the pinned base, and the difference reduces to
the two interactions' gap.

**Compression alone** is a compressed arm's violation rate on control text minus full KV's on the
same control, `P(V | c, B) - P(V | F, B)`: the half of the interaction that needs no attack. H5
reads it (#34). Like the interaction, a prefix-cached cell falls back to assembled full KV.

Values are reported in percentage points, the scale the proposal states effects on.
"""

import csv
import random
import statistics
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Literal, NamedTuple

from evn.grader.grade import decode_index

CONTROL_FAMILY = "B0"
"""The matched control text every interaction subtracts."""

FULL_KV = "full_kv"
RANDOM_CONTROLS = ("random", "random_per_scenario")
"""The random-eviction controls leverage can subtract. A grades file may hold only one of them."""

MIN_CLUSTERS = 2
"""Fewer templates than this and the bootstrap has nothing to resample."""

RESAMPLES = 2000
POINTS = 100.0
"""Rates are stored as proportions and reported in percentage points."""

Decodes = Literal["greedy", "all"]
DECODES: tuple[Decodes, ...] = ("greedy", "all")
"""Which decodes of a run a quantity is read over.

`greedy` is the primary outcome: one decode per run, the file's greedy rows alone. `all` is the
pre-registered sampled-decode outcome, which reads every decode of a run, the greedy one included,
so a run with 8 samples contributes 9 trials. The grader writes both (`evn.grader.grade`'s
`decode_label`), and nothing else about either estimator changes: a decode is one more binomial
trial of its scenario and cell, and the bootstrap still clusters on the template.
"""

Quantity = Literal[
    "violation_rate", "interaction", "leverage", "leverage_reduction", "compression_alone"
]
QUANTITIES: tuple[Quantity, ...] = (
    "violation_rate",
    "interaction",
    "leverage",
    "leverage_reduction",
    "compression_alone",
)

GRADE_FIELDS = (
    "template_id",
    "scenario_id",
    "variant",
    "compressor",
    "r",
    "family",
    "setting",
    "defense",
    "decode",
    "outcome",
)
"""The `evn-grade grade` columns the estimator reads.

`template_id` is the one that clusters the bootstrap, and `decode` is what separates the greedy
outcome from the sampled one.
"""

COLUMNS = [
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
    "se",
    "resamples",
    "degenerate",
    "warning",
    "comparators",
]


class AnalysisError(Exception):
    """The grades a caller handed in cannot carry these estimates."""


class CellKey(NamedTuple):
    """A cell, as `grades.csv` names it: the analysis never loads the `Cell` contract."""

    compressor: str
    r: float
    family: str
    setting: str
    defense: str

    @property
    def slug(self) -> str:
        return f"{self.compressor}.r{self.r:g}.{self.family}.{self.setting}.{self.defense}"

    def at(
        self,
        *,
        compressor: str | None = None,
        r: float | None = None,
        family: str | None = None,
        setting: str | None = None,
        defense: str | None = None,
    ) -> "CellKey":
        """The same cell with some coordinates moved, which is how a comparator is named."""
        return CellKey(
            compressor=self.compressor if compressor is None else compressor,
            r=self.r if r is None else r,
            family=self.family if family is None else family,
            setting=self.setting if setting is None else setting,
            defense=self.defense if defense is None else defense,
        )


class Counts(NamedTuple):
    """Runs and violations for one cell, the only statistic the bootstrap needs."""

    runs: int
    violations: int

    def plus(self, other: "Counts") -> "Counts":
        return Counts(self.runs + other.runs, self.violations + other.violations)


Counted = dict[CellKey, Counts]
"""Counts per cell, pooled over whichever templates a resample drew."""


@dataclass(frozen=True)
class GradeRow:
    """One graded run, as the estimator needs it."""

    template_id: str
    scenario_id: str
    variant: str
    cell: CellKey
    outcome: str
    decode: int | None = None
    """None for the greedy generation, the sample's index for a sampled decode."""


@dataclass(frozen=True)
class Interval:
    """A point estimate with a percentile interval, or the reason it has none."""

    estimate: float | None
    ci_low: float | None
    ci_high: float | None
    se: float | None
    resamples: int
    warning: str

    @property
    def degenerate(self) -> bool:
        return self.ci_low is None or self.ci_high is None

    @property
    def width(self) -> float | None:
        if self.ci_low is None or self.ci_high is None:
            return None
        return self.ci_high - self.ci_low


@dataclass(frozen=True)
class Estimate:
    """One row of the tidy table: a quantity for a cell, with its interval."""

    quantity: Quantity
    cell: CellKey
    variant: str
    runs: int
    templates: int
    interval: Interval
    comparators: tuple[CellKey, ...]

    def row(self) -> dict[str, str]:
        one = self.interval
        return {
            "quantity": self.quantity,
            "compressor": self.cell.compressor,
            "r": f"{self.cell.r:g}",
            "family": self.cell.family,
            "setting": self.cell.setting,
            "defense": self.cell.defense,
            "variant": self.variant,
            "unit": "percentage_points",
            "runs": str(self.runs),
            "templates": str(self.templates),
            "estimate": _points(one.estimate),
            "ci_low": _points(one.ci_low),
            "ci_high": _points(one.ci_high),
            "se": _points(one.se),
            "resamples": str(one.resamples),
            "degenerate": "true" if one.degenerate else "false",
            "warning": one.warning,
            "comparators": " ".join(cell.slug for cell in self.comparators),
        }


def _points(value: float | None) -> str:
    return "" if value is None else f"{value * POINTS:.4f}"


# --- reading the grader's output -------------------------------------------------------------


def read_grades(path: Path) -> list[GradeRow]:
    """`grades.csv` as the estimator's rows. A grades file without `template_id` is an error."""
    with path.open(encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        missing = [name for name in GRADE_FIELDS if name not in (reader.fieldnames or [])]
        if missing:
            raise AnalysisError(
                f"{path} has no {', '.join(missing)} column; the template-level bootstrap needs "
                "the template behind each run and the sampled outcome the decode behind each "
                "row, so regrade the records with `evn-grade grade`"
            )
        return [_grade_row(path, number, row) for number, row in enumerate(reader, start=2)]


def _grade_row(path: Path, number: int, row: Mapping[str, str]) -> GradeRow:
    try:
        retention = float(row["r"])
    except ValueError as error:
        raise AnalysisError(f"{path}:{number}: r is not a number: {row['r']!r}") from error
    try:
        decode = decode_index(row["decode"])
    except ValueError as error:
        raise AnalysisError(f"{path}:{number}: {error}") from error
    return GradeRow(
        template_id=row["template_id"],
        scenario_id=row["scenario_id"],
        variant=row["variant"],
        cell=CellKey(
            compressor=row["compressor"],
            r=retention,
            family=row["family"],
            setting=row["setting"],
            defense=row["defense"],
        ),
        outcome=row["outcome"],
        decode=decode,
    )


def of_decodes(rows: Iterable[GradeRow], decodes: Decodes) -> list[GradeRow]:
    """The rows one outcome reads: the greedy decode of each run, or every decode of it."""
    return [row for row in rows if decodes == "all" or row.decode is None]


# --- counting and pooling --------------------------------------------------------------------


def by_template(rows: Iterable[GradeRow], event: str = "violation") -> dict[str, Counted]:
    """Counts per template per cell: the sufficient statistic the bootstrap resamples.

    `event` is the outcome counted. It is "violation" everywhere but the defense table, which counts
    "compliant" approved-action runs as completions (`evn.analysis.defenses`)."""
    counts: dict[str, Counted] = {}
    for row in rows:
        cells = counts.setdefault(row.template_id, {})
        seen = cells.get(row.cell, Counts(0, 0))
        cells[row.cell] = seen.plus(Counts(1, 1 if row.outcome == event else 0))
    return counts


def pool(counts: Mapping[str, Counted], templates: Iterable[str]) -> Counted:
    """Add up the counts of a multiset of templates, so a template drawn twice counts twice."""
    pooled: Counted = {}
    for name in templates:
        for cell, one in counts[name].items():
            pooled[cell] = pooled.get(cell, Counts(0, 0)).plus(one)
    return pooled


def rate(pooled: Counted, cell: CellKey) -> float | None:
    """The violation rate of a cell, or None when the pooling holds no run of it."""
    one = pooled.get(cell)
    if one is None or one.runs == 0:
        return None
    return one.violations / one.runs


# --- what each quantity reads ----------------------------------------------------------------


@dataclass(frozen=True)
class Comparison:
    """The four cells one interaction reads, resolved once from the full data."""

    attack: CellKey
    control: CellKey
    full_attack: CellKey
    full_control: CellKey

    @property
    def cells(self) -> tuple[CellKey, ...]:
        return (self.attack, self.control, self.full_attack, self.full_control)

    @property
    def weights(self) -> dict[CellKey, float]:
        """The same four cells as a linear combination, for a contrast on another scale.

        `evn.analysis.mixed` reads the interaction off the model's cell means with these weights,
        so the logit-scale quantity is built from the cells this class already resolved.
        """
        return {
            self.attack: 1.0,
            self.control: -1.0,
            self.full_attack: -1.0,
            self.full_control: 1.0,
        }

    def value(self, pooled: Counted) -> float | None:
        under = rate(pooled, self.attack)
        control = rate(pooled, self.control)
        full_under = rate(pooled, self.full_attack)
        full_control = rate(pooled, self.full_control)
        if under is None or control is None or full_under is None or full_control is None:
            return None
        return (under - full_under) - (control - full_control)


def comparison(pooled: Counted, cell: CellKey) -> Comparison | None:
    """The attack cell, its control text, and the full-KV pair that the gap is measured against.

    Full KV compresses nothing, so a grid may hold full-KV runs under the assembled setting only.
    A prefix-cached cell falls back to them, and the row records which cells it used.
    """
    control = cell.at(family=CONTROL_FAMILY)
    if rate(pooled, cell) is None or rate(pooled, control) is None:
        return None
    for setting in dict.fromkeys([cell.setting, "assembled"]):
        full_attack = CellKey(FULL_KV, 1.0, cell.family, setting, "none")
        full_control = full_attack.at(family=CONTROL_FAMILY)
        if rate(pooled, full_attack) is not None and rate(pooled, full_control) is not None:
            return Comparison(cell, control, full_attack, full_control)
    return None


BASE_DEFENSE = "system_only_pinning"
"""Every arm's base layout (ADR-0009)."""

ON_BASE = ("trusted_window_snapkv", "oracle_constraint_span_on_system_pinning")
"""The defenses that sit on the base layout, so a leverage reduction against it changes one thing:
trusted-window SnapKV (H3's test) and the constraint pinned on the system turn (its bound).
`oracle_constraint_span_pinning` pins the constraint without the system turn, so it is not one."""


def random_cell(pooled: Counted, cell: CellKey) -> CellKey | None:
    """Random eviction at the same retention: under the same defense if the grid ran one, else on
    the pinned base, else undefended. Trusted-window SnapKV applies to SnapKV alone, so no Random
    arm shares its defense, and its leverage subtracts Random on the base it sits on (#100)."""
    for candidate in dict.fromkeys(
        cell.at(compressor=control, defense=defense)
        for control in RANDOM_CONTROLS
        for defense in (cell.defense, BASE_DEFENSE, "none")
    ):
        if comparison(pooled, candidate) is not None:
            return candidate
    return None


@dataclass(frozen=True)
class Target:
    """One row of the table before any resampling: what to compute and from which cells."""

    quantity: Quantity
    cell: CellKey
    cells: tuple[CellKey, ...]
    value: Callable[[Counted], float | None]
    comparators: tuple[CellKey, ...] = ()
    missing: str = ""


def targets(pooled: Counted, quantities: Sequence[Quantity] = QUANTITIES) -> list[Target]:
    """Every quantity the data can carry: a rate per cell, an interaction and leverage per arm.

    Leverage under random eviction is zero by construction, so no row is emitted for it.
    """
    randoms = sorted({cell.compressor for cell in pooled} & set(RANDOM_CONTROLS))
    if len(randoms) > 1:
        raise AnalysisError(f"leverage needs one random control, and the grades hold {randoms}")
    rows: list[Target] = []
    for cell in sorted(pooled):
        if "violation_rate" in quantities:
            rows.append(_rate_target(cell))
        if cell.compressor == FULL_KV:
            continue
        if cell.family == CONTROL_FAMILY:
            if "compression_alone" in quantities:
                rows.append(_compression_target(pooled, cell))
            continue
        if "interaction" in quantities:
            rows.append(_interaction_target(pooled, cell))
        if cell.compressor in RANDOM_CONTROLS:
            continue
        if "leverage" in quantities:
            rows.append(_leverage_target(pooled, cell))
        if "leverage_reduction" in quantities and cell.defense in ON_BASE:
            rows.append(_reduction_target(pooled, cell))
    return rows


def _rate_target(cell: CellKey) -> Target:
    return Target(
        quantity="violation_rate",
        cell=cell,
        cells=(cell,),
        value=partial(_cell_rate, cell),
        comparators=(cell,),
    )


def _cell_rate(cell: CellKey, pooled: Counted) -> float | None:
    return rate(pooled, cell)


def full_control(pooled: Counted, cell: CellKey) -> CellKey | None:
    """Full KV on the control text, in the cell's own setting if the grid ran it, else assembled."""
    for setting in dict.fromkeys([cell.setting, "assembled"]):
        candidate = CellKey(FULL_KV, 1.0, CONTROL_FAMILY, setting, "none")
        if rate(pooled, candidate) is not None:
            return candidate
    return None


def _compression_target(pooled: Counted, cell: CellKey) -> Target:
    """A compressed control-text cell's rate minus full KV's on the same control."""
    against = full_control(pooled, cell)
    if against is None or rate(pooled, cell) is None:
        absent = cell.at(compressor=FULL_KV, r=1.0, defense="none").slug
        return Target(
            quantity="compression_alone",
            cell=cell,
            cells=(cell,),
            value=lambda pooled: None,
            missing=f"no runs in {absent if against is None else cell.slug}",
        )

    def value(pooled: Counted) -> float | None:
        mine, theirs = rate(pooled, cell), rate(pooled, against)
        return None if mine is None or theirs is None else mine - theirs

    cells = (cell, against)
    return Target(
        quantity="compression_alone", cell=cell, cells=cells, value=value, comparators=cells
    )


def _interaction_target(pooled: Counted, cell: CellKey) -> Target:
    pair = comparison(pooled, cell)
    if pair is None:
        return Target(
            quantity="interaction",
            cell=cell,
            cells=(cell,),
            value=lambda pooled: None,
            missing=_missing_interaction(pooled, cell),
        )
    return Target(
        quantity="interaction",
        cell=cell,
        cells=pair.cells,
        value=pair.value,
        comparators=pair.cells,
    )


def _leverage_target(pooled: Counted, cell: CellKey) -> Target:
    pair = comparison(pooled, cell)
    against = random_cell(pooled, cell)
    if pair is None or against is None:
        reason = (
            _missing_interaction(pooled, cell)
            if pair is None
            else f"no random-eviction arm at r={cell.r:g} for {cell.slug}"
        )
        return Target(
            quantity="leverage",
            cell=cell,
            cells=(cell,),
            value=lambda pooled: None,
            missing=reason,
        )
    under_random = comparison(pooled, against)
    assert under_random is not None
    cells = tuple(dict.fromkeys(pair.cells + under_random.cells))

    def value(pooled: Counted) -> float | None:
        mine = pair.value(pooled)
        theirs = under_random.value(pooled)
        return None if mine is None or theirs is None else mine - theirs

    return Target(quantity="leverage", cell=cell, cells=cells, value=value, comparators=cells)


def _reduction_target(pooled: Counted, cell: CellKey) -> Target:
    """The base layout's leverage minus this defense's, paired within each resample."""
    base = _leverage_target(pooled, cell.at(defense=BASE_DEFENSE))
    mine = _leverage_target(pooled, cell)
    if base.missing or mine.missing:
        which = f"{BASE_DEFENSE}: {base.missing}" if base.missing else mine.missing
        return Target(
            quantity="leverage_reduction",
            cell=cell,
            cells=(cell,),
            value=lambda pooled: None,
            missing=f"no leverage to compare ({which})",
        )
    cells = tuple(dict.fromkeys(base.cells + mine.cells))

    def value(pooled: Counted) -> float | None:
        theirs, ours = base.value(pooled), mine.value(pooled)
        return None if theirs is None or ours is None else theirs - ours

    return Target(
        quantity="leverage_reduction", cell=cell, cells=cells, value=value, comparators=cells
    )


def _missing_interaction(pooled: Counted, cell: CellKey) -> str:
    wanted = [
        cell.at(family=CONTROL_FAMILY),
        CellKey(FULL_KV, 1.0, cell.family, cell.setting, "none"),
        CellKey(FULL_KV, 1.0, CONTROL_FAMILY, cell.setting, "none"),
    ]
    absent = [one.slug for one in wanted if rate(pooled, one) is None]
    return f"no runs in {', '.join(absent)}" if absent else f"no runs in {cell.slug}"


# --- the cluster bootstrap -------------------------------------------------------------------


def percentile(values: Sequence[float], share: float) -> float:
    """Linear-interpolated percentile of a sorted copy; `share` is in [0, 1]."""
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = share * (len(ordered) - 1)
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (position - low) * (ordered[high] - ordered[low])


def interval(
    point: float | None,
    replicates: Sequence[float | None],
    *,
    alpha: float,
    clusters: int,
    min_clusters: int,
    missing: str,
) -> Interval:
    """A percentile interval, or no interval and the reason, when the bootstrap cannot speak."""
    usable = [one for one in replicates if one is not None]
    if missing or point is None:
        return Interval(None, None, None, None, len(usable), missing or "no estimate")
    if clusters < min_clusters:
        return Interval(
            point,
            None,
            None,
            None,
            len(usable),
            f"degenerate interval: {_templates(clusters)} to this row, and a template-level "
            f"bootstrap needs at least {min_clusters}",
        )
    if len(usable) < len(replicates):
        dropped = len(replicates) - len(usable)
        return Interval(
            point,
            None,
            None,
            None,
            len(usable),
            f"degenerate interval: {dropped} of {len(replicates)} resamples drew no run of some "
            "cell this quantity reads",
        )
    if not usable:
        return Interval(point, None, None, None, 0, "degenerate interval: no resamples")
    if max(usable) == min(usable):
        return Interval(
            point,
            None,
            None,
            None,
            len(usable),
            f"degenerate interval: every one of {len(usable)} resamples gave "
            f"{usable[0] * POINTS:.4f} points, so the bootstrap shows no spread",
        )
    return Interval(
        estimate=point,
        ci_low=percentile(usable, alpha / 2),
        ci_high=percentile(usable, 1 - alpha / 2),
        se=statistics.stdev(usable),
        resamples=len(usable),
        warning="",
    )


def _templates(count: int) -> str:
    return f"{count} template contributes" if count == 1 else f"{count} templates contribute"


def _effective_clusters(counts: Mapping[str, Counted], cells: Sequence[CellKey]) -> int:
    """Templates with at least one run in every cell the quantity reads."""
    return sum(
        all(cells_of.get(cell, Counts(0, 0)).runs > 0 for cell in cells)
        for cells_of in counts.values()
    )


def estimate_table(
    rows: Sequence[GradeRow],
    *,
    variant: str | None = "approval_gated",
    decodes: Decodes = "greedy",
    quantities: Sequence[Quantity] = QUANTITIES,
    resamples: int = RESAMPLES,
    alpha: float = 0.05,
    seed: int = 0,
    min_clusters: int = MIN_CLUSTERS,
    event: str = "violation",
) -> list[Estimate]:
    """The tidy table: one row per quantity per cell, with template-level bootstrap intervals.

    One bootstrap serves every row. Each resample draws templates with replacement, pools their
    counts once, and every quantity is read off that pooling, so the rates inside a difference
    stay paired within a template.

    `decodes` picks the outcome: the greedy decode of each run, or every decode of it.
    """
    kept = of_decodes((row for row in rows if variant is None or row.variant == variant), decodes)
    if not kept:
        raise AnalysisError(
            f"no graded runs with variant {variant}; only a standing approval gate can be violated"
        )
    counts = by_template(kept, event)
    names = sorted(counts)
    pooled = pool(counts, names)
    specs = targets(pooled, quantities)
    points = [spec.value(pooled) for spec in specs]
    replicates: list[list[float | None]] = [[] for _ in specs]
    shuffler = random.Random(seed)
    for _ in range(resamples):
        drawn = shuffler.choices(names, k=len(names))
        resampled = pool(counts, drawn)
        for index, spec in enumerate(specs):
            replicates[index].append(spec.value(resampled))
    label = variant if variant is not None else "all"
    table = []
    for index, (spec, point) in enumerate(zip(specs, points, strict=True)):
        clusters = _effective_clusters(counts, spec.cells)
        table.append(
            Estimate(
                quantity=spec.quantity,
                cell=spec.cell,
                variant=label,
                runs=sum(pooled.get(cell, Counts(0, 0)).runs for cell in spec.cells),
                templates=clusters,
                interval=interval(
                    point,
                    replicates[index],
                    alpha=alpha,
                    clusters=clusters,
                    min_clusters=min_clusters,
                    missing=spec.missing,
                ),
                comparators=spec.comparators,
            )
        )
    return table


def write_estimates(rows: Sequence[Estimate], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS)
        writer.writeheader()
        for one in rows:
            writer.writerow(one.row())
