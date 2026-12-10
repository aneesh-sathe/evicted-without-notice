"""The registered reads beside the gate and Holm: H1's ordering, H2, H3 and H5 (#34).

Author A set each on 2026-11-29, and the plan file names their cells (`TestPlan.ordering`,
`equivalence`, `reduction` and `compression_alone`), so the pre-registration cites the file.

- **H1's ordering**, read only once the gate opens. Each cell's leverage minus the next one's, in
  the plan's order, is tested on per-template totals like a confirmatory cell
  (`evn.analysis.totals`), under Holm at `alpha` as its own family. The ordering is supported when
  every link rejects with a positive difference and the last cell's 95% leverage interval covers
  0. When the first link does that and the rest does not hold, it is partly supported: only the
  first link rejecting (Author A, 2026-11-29), or both rejecting while Knorm's interval excludes 0
  (Author A, 2026-11-30).
- **H2**: each cell's leverage, with its `1 - 2 * alpha` interval (two one-sided tests), must lie
  within plus or minus its margin. It is an intersection-union test, so every cell must pass and
  no correction applies. A cell that fails is inconclusive, never evidence of leverage. A cell
  whose bootstrap has no spread has no percentile interval. When that is because every arm it
  reads has no violations, or nothing but, it gets an exact bound instead: each arm's
  Clopper-Pearson interval at `1 - 2 * alpha / k` over its `k` arms (Bonferroni), combined with
  the leverage's signs. At 350 scenarios an arm with no violations is under 1.3%, so a silent
  cell is bounded within about 2.5 points (Author A, 2026-12-07, replacing the 2026-11-30 rule
  that such a cell is inconclusive). Any other cell without an interval stays inconclusive.
- **H3**, read only once the gate opens: a defense's leverage reduction must have a 95% interval
  above 0, and the defended leverage must be at most `HALF` of the base layout's. Each defended
  cell is its own family at `alpha`. The decision reads the interval; the p-value is reported.
- **H5**, whatever the gate did: compression alone, a compressed control-text cell's rate minus
  full KV's, tested on per-template totals under Holm at `alpha` as its own family, on the
  control text matched to `compression_alone_family`.

A difference between two grids' leverages (H1's links) pairs on scenarios. Its test adds each
scenario's contributions from both grids, and its interval comes from a bootstrap that draws one
set of templates for both grids per resample and reads each leverage off its own grid's pooling.
Estimate, interval and test all read only the templates every grid ran, so a template one grid
lacks (an A3 comparator excluded for one compressor, #25) is left out and named in the warning.
On one grid that bootstrap is `evn.analysis.estimates`' own, draw for draw: the same templates in
the same order and the same seed give the same interval as `estimates.csv`.
"""

import csv
import random
from collections.abc import Sequence
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path

from evn.analysis.defenses import clopper_pearson
from evn.analysis.estimates import (
    BASE_DEFENSE,
    MIN_CLUSTERS,
    POINTS,
    RESAMPLES,
    CellKey,
    Counted,
    Counts,
    Interval,
    Quantity,
    Target,
    interval,
    pool,
    targets,
)
from evn.analysis.inference import Group, Report, key_of, resolve
from evn.analysis.multiplicity import holm
from evn.analysis.permutation import DISAGREEMENT, Paired, paired_values
from evn.analysis.totals import TotalsTest, totals_test

HALF = 0.5
"""H3's second condition: the defended leverage is at most this share of the base layout's."""

READ_COLUMNS = [
    "hypothesis",
    "contrast",
    "grades",
    "level",
    "estimate",
    "ci_low",
    "ci_high",
    "p_value",
    "method",
    "adjusted",
    "margin",
    "result",
    "warning",
]
VERDICT_COLUMNS = ["hypothesis", "verdict", "reason"]


@dataclass(frozen=True)
class Term:
    """One signed quantity of one cell, read in the group that holds it."""

    group: Group
    target: Target
    weights: dict[CellKey, float]
    sign: int


@dataclass(frozen=True)
class Contrast:
    """A signed sum of terms: its value, its bootstrap interval and its registered test."""

    terms: tuple[Term, ...]
    interval: Interval
    replicates: tuple[float | None, ...]
    test: TotalsTest
    level: float
    left_out: tuple[str, ...] = ()
    """Templates some of the terms' groups ran and others did not, so the contrast skips them."""

    @property
    def estimate(self) -> float | None:
        return self.interval.estimate

    def covers_zero(self) -> bool:
        """Whether the interval covers 0; one with no spread covers it only by sitting on it."""
        one = self.interval
        if one.ci_low is not None and one.ci_high is not None:
            return one.ci_low <= 0.0 <= one.ci_high
        usable = [value for value in self.replicates if value is not None]
        return (
            bool(usable)
            and len(usable) == len(self.replicates)
            and max(usable) == min(usable) == 0.0
            and one.estimate == 0.0
        )


@dataclass(frozen=True)
class Read:
    """One row of `hypotheses.csv`."""

    hypothesis: str
    contrast: str
    grades: str
    level: float
    estimate: float | None
    ci_low: float | None
    ci_high: float | None
    p_value: float | None
    method: str
    adjusted: float | None
    margin: float | None
    result: str
    warning: str

    def row(self) -> dict[str, str]:
        return {
            "hypothesis": self.hypothesis,
            "contrast": self.contrast,
            "grades": self.grades,
            "level": f"{self.level:g}",
            "estimate": _points(self.estimate),
            "ci_low": _points(self.ci_low),
            "ci_high": _points(self.ci_high),
            "p_value": "" if self.p_value is None else f"{self.p_value:.6g}",
            "method": self.method,
            "adjusted": "" if self.adjusted is None else f"{self.adjusted:.6g}",
            "margin": _points(self.margin),
            "result": self.result,
            "warning": self.warning,
        }


@dataclass(frozen=True)
class Verdict:
    hypothesis: str
    verdict: str
    reason: str

    def row(self) -> dict[str, str]:
        return {"hypothesis": self.hypothesis, "verdict": self.verdict, "reason": self.reason}


@dataclass(frozen=True)
class Hypotheses:
    reads: tuple[Read, ...]
    verdicts: tuple[Verdict, ...]


def _points(value: float | None) -> str:
    return "" if value is None else f"{value * POINTS:.4f}"


# --- contrasts across groups ------------------------------------------------------------------


class Reader:
    """Forms contrasts over a report's groups, with one seed and one draw of templates each."""

    def __init__(
        self,
        groups: Sequence[Group],
        *,
        resamples: int = RESAMPLES,
        seed: int = 0,
        disagreement: int = DISAGREEMENT,
    ) -> None:
        self.groups = tuple(groups)
        self.resamples = resamples
        self.seed = seed
        self.disagreement = disagreement
        self._pools: dict[tuple[int, tuple[str, ...]], tuple[Counted, ...]] = {}

    def term(
        self, quantity: Quantity, cell: CellKey, sign: int = 1, *, family: str | None = None
    ) -> Term | str:
        """The term, or the reason no group can form it."""
        group, weights, missing = resolve(self.groups, quantity, cell, family=family)
        if group is None:
            return missing
        found = [one for one in targets(group.pooled, [quantity]) if one.cell == cell]
        if not found or found[0].missing:
            return found[0].missing if found else f"no {quantity} is defined for {cell.slug}"
        return Term(group, found[0], weights, sign)

    def contrast(self, terms: Sequence[Term], *, alpha: float = 0.05) -> Contrast:
        held = [set(term.group.counts) for term in terms]
        names = tuple(sorted(set.intersection(*held)))
        left_out = tuple(sorted(set().union(*held).difference(names)))
        point = _value(terms, [pool(term.group.counts, names) for term in terms])
        drawn = [self._resampled(term.group, names) for term in terms]
        replicates = tuple(
            _value(terms, [pools[index] for pools in drawn]) for index in range(self.resamples)
        )
        return Contrast(
            terms=tuple(terms),
            interval=interval(
                point,
                replicates,
                alpha=alpha,
                clusters=_clusters(terms, names),
                min_clusters=MIN_CLUSTERS,
                missing="",
            ),
            replicates=replicates,
            test=self._test(terms),
            level=1 - alpha,
            left_out=left_out,
        )

    def _resampled(self, group: Group, names: tuple[str, ...]) -> tuple[Counted, ...]:
        """The group pooled over every resample of `names`, drawn exactly as `estimate_table`."""
        key = (id(group), names)
        if key not in self._pools:
            shuffler = random.Random(self.seed)
            found = []
            for _ in range(self.resamples):
                drawn = shuffler.choices(names, k=len(names))
                found.append(pool(group.counts, [name for name in drawn if name in group.counts]))
            self._pools[key] = tuple(found)
        return self._pools[key]

    def _test(self, terms: Sequence[Term]) -> TotalsTest:
        """Each scenario's contributions from every term, added, then tested on template totals."""
        parts = []
        incomplete: set[str] = set()
        template_of: dict[str, str] = {}
        for term in terms:
            paired = paired_values(term.group.rows, term.weights)
            parts.append(dict(zip(paired.scenario_ids, paired.values, strict=True)))
            incomplete.update(paired.incomplete)
            template_of.update(term.group.template_of)
        shared = set.intersection(*(set(one) for one in parts))
        incomplete.update(set().union(*parts) - shared)
        ordered = sorted(shared)
        values = tuple(
            sum(
                (term.sign * part[one] for term, part in zip(terms, parts, strict=True)), Fraction()
            )
            for one in ordered
        )
        paired = Paired(values, tuple(ordered), tuple(sorted(incomplete)))
        return totals_test(paired, template_of, disagreement=self.disagreement)


def _value(terms: Sequence[Term], pools: Sequence[Counted]) -> float | None:
    total = 0.0
    for term, pooled in zip(terms, pools, strict=True):
        value = term.target.value(pooled)
        if value is None:
            return None
        total += term.sign * value
    return total


def _clusters(terms: Sequence[Term], names: Sequence[str]) -> int:
    """Templates with a run in every cell of every term."""
    return sum(
        all(
            all(
                term.group.counts.get(name, {}).get(cell, Counts(0, 0)).runs > 0
                for cell in term.target.cells
            )
            for term in terms
        )
        for name in names
    )


def _label(terms: Sequence[Term]) -> str:
    return " ".join(dict.fromkeys(term.group.label for term in terms))


def _describe(terms: Sequence[Term]) -> str:
    parts = []
    for index, term in enumerate(terms):
        text = f"{term.target.quantity} {term.target.cell.slug}"
        if index == 0:
            parts.append(text if term.sign > 0 else f"minus {text}")
        else:
            parts.append(f"{'plus' if term.sign > 0 else 'minus'} {text}")
    return " ".join(parts)


def _read(
    hypothesis: str,
    contrast: Contrast,
    result: str,
    *,
    adjusted: float | None = None,
    margin: float | None = None,
) -> Read:
    skipped = contrast.left_out
    warnings = [
        f"{len(skipped)} template(s) not run in every grid it reads are left out: "
        f"{', '.join(skipped)}"
        if skipped
        else "",
        contrast.interval.warning,
        contrast.test.warning,
    ]
    return Read(
        hypothesis=hypothesis,
        contrast=_describe(contrast.terms),
        grades=_label(contrast.terms),
        level=contrast.level,
        estimate=contrast.estimate,
        ci_low=contrast.interval.ci_low,
        ci_high=contrast.interval.ci_high,
        p_value=contrast.test.p_value,
        method=contrast.test.method,
        adjusted=adjusted,
        margin=margin,
        result=result,
        warning="; ".join(one for one in warnings if one),
    )


def _missing(hypothesis: str, contrast: str, reason: str, level: float = 0.95) -> Read:
    return Read(
        hypothesis, contrast, "", level, None, None, None, None, "", None, None, "untested", reason
    )


# --- the four reads ---------------------------------------------------------------------------


CLOSED = "the primary cell did not reject, so this is not tested"


def read(report: Report, *, resamples: int = RESAMPLES, seed: int = 0) -> Hypotheses:
    """Every hypothesis the plan names, read off the report's groups and its gate."""
    reader = Reader(report.groups, resamples=resamples, seed=seed, disagreement=report.disagreement)
    plan = report.plan
    reads: list[Read] = []
    verdicts = [_primary(report)]
    if plan.ordering:
        found, verdict = _ordering(reader, report)
        reads += found
        verdicts.append(verdict)
    if plan.equivalence:
        found, verdict = _equivalence(reader, report)
        reads += found
        verdicts.append(verdict)
    for cell in plan.reduction:
        found, verdict = _reduction(reader, report, key_of(cell))
        reads += found
        verdicts.append(verdict)
    if plan.compression_alone:
        found, verdict = _compression_alone(reader, report)
        reads += found
        verdicts.append(verdict)
    return Hypotheses(tuple(reads), tuple(verdicts))


def _primary(report: Report) -> Verdict:
    cells = {key_of(one) for one in report.plan.primary}
    rows = [one for one in report.rows if one.cell in cells]
    named = ", ".join(one.cell.slug for one in rows)
    if not report.outcome.gate_open:
        tested = [one for one in rows if one.p_value is not None]
        reason = "untested: no p-value" if not tested else "the gate stayed closed"
        return Verdict("H1 primary", "not supported", f"{named}: {reason}")
    rejecting = [
        one
        for one in rows
        if (decision := report.outcome.at(one.cell)) is not None and decision.significant
    ]
    signs = {"positive" if (one.points or 0.0) > 0 else "negative" for one in rejecting}
    if signs == {"positive"}:
        return Verdict("H1 primary", "supported", f"{named} rejects with positive leverage")
    return Verdict(
        "H1 primary",
        "not supported",
        f"{named} rejects with {' and '.join(sorted(signs))} leverage; a negative leverage means "
        "the payload evicts itself",
    )


def _ordering(reader: Reader, report: Report) -> tuple[list[Read], Verdict]:
    plan = report.plan
    cells = [key_of(one) for one in plan.ordering]
    links: list[tuple[str, Contrast | str]] = []
    for high, low in zip(cells, cells[1:], strict=False):
        name = f"leverage {high.slug} minus leverage {low.slug}"
        first, second = reader.term("leverage", high), reader.term("leverage", low, -1)
        if isinstance(first, str):
            links.append((name, first))
        elif isinstance(second, str):
            links.append((name, second))
        else:
            links.append((name, reader.contrast([first, second], alpha=plan.alpha)))
    p_values = {
        name: 1.0 if isinstance(one, str) or one.test.p_value is None else one.test.p_value
        for name, one in links
    }
    adjusted = holm(p_values, plan.alpha)
    gate = report.outcome.gate_open
    reads: list[Read] = []
    passed: list[bool] = []
    for name, one in links:
        if isinstance(one, str):
            reads.append(_missing("H1 ordering", name, one))
            passed.append(False)
            continue
        number, rejected = adjusted[name]
        positive = rejected and (one.estimate or 0.0) > 0
        result = "closed gate" if not gate else _rejection(rejected, one.estimate)
        reads.append(_read("H1 ordering", one, result, adjusted=number))
        passed.append(gate and positive)

    last = reader.term("leverage", cells[-1])
    if isinstance(last, str):
        reads.append(_missing("H1 ordering", f"leverage {cells[-1].slug}", last))
        covered = False
    else:
        bound = reader.contrast([last], alpha=plan.alpha)
        covered = bound.covers_zero()
        result = "covers 0" if covered else "excludes 0"
        reads.append(_read("H1 ordering", bound, "closed gate" if not gate else result))

    if not gate:
        return reads, Verdict("H1 ordering", "not tested", CLOSED)
    if all(passed) and covered:
        return reads, Verdict(
            "H1 ordering",
            "supported",
            f"every link rejects with a positive difference and {cells[-1].slug} covers 0",
        )
    held = [name for (name, _), ok in zip(links, passed, strict=True) if ok]
    failed = [name for (name, _), ok in zip(links, passed, strict=True) if not ok]
    if not covered:
        failed.append(f"leverage {cells[-1].slug} covers 0")
    if passed[0]:
        return reads, Verdict(
            "H1 ordering",
            "partly supported",
            f"{'; '.join(held)} holds; not {'; '.join(failed)}",
        )
    return reads, Verdict("H1 ordering", "not supported", f"not {'; '.join(failed)}")


def _rejection(rejected: bool, estimate: float | None) -> str:
    if not rejected:
        return "does not reject"
    return "rejects, positive" if (estimate or 0.0) > 0 else "rejects, negative"


def _equivalence(reader: Reader, report: Report) -> tuple[list[Read], Verdict]:
    plan = report.plan
    reads: list[Read] = []
    within = 0
    for margin in plan.equivalence:
        cell = key_of(margin.cell)
        width = margin.points / POINTS
        level = 1 - 2 * plan.alpha
        term = reader.term("leverage", cell)
        if isinstance(term, str):
            reads.append(_missing("H2", f"leverage {cell.slug}", term, level))
            continue
        bound = reader.contrast([term], alpha=2 * plan.alpha)
        found = _read("H2", bound, "", margin=width)
        exact = None if not bound.interval.degenerate else _exact_bound(term, 2 * plan.alpha)
        if exact is not None:
            found = replace(
                found,
                ci_low=exact[0],
                ci_high=exact[1],
                method="exact Clopper-Pearson bound",
                warning="; ".join(
                    one
                    for one in (found.warning, f"every arm has 0 or all violations: {exact[2]}")
                    if one
                ),
            )
        low, high = found.ci_low, found.ci_high
        inside = low is not None and high is not None and -width <= low and high <= width
        within += inside
        reads.append(replace(found, result="within margin" if inside else "inconclusive"))
    count = len(plan.equivalence)
    untested = sum(one.result == "untested" for one in reads)
    if within == count:
        return reads, Verdict("H2", "supported", f"all {count} intervals lie within their margins")
    parts = []
    if count - within - untested:
        parts.append(f"{count - within - untested} reach past their margin or have no interval")
    if untested:
        parts.append(f"{untested} are untested")
    return reads, Verdict(
        "H2",
        "not supported",
        f"{count - within} of {count} cells are inconclusive: {' and '.join(parts)}",
    )


def _exact_bound(term: Term, alpha: float) -> tuple[float, float, str] | None:
    """The bound on a term whose every arm has no violations or nothing but, or None.

    Each arm gets the exact two-sided Clopper-Pearson interval at `1 - alpha / k` over the `k`
    arms with a nonzero weight, so all hold together at `1 - alpha` (Bonferroni), and the term's
    bound adds each arm's interval end that its weight's sign selects. Full KV enters a leverage
    twice with opposite signs, so its weight is 0 and it drops out.
    """
    pooled = pool(term.group.counts, sorted(term.group.counts))
    weights = {cell: term.sign * weight for cell, weight in term.weights.items() if weight}
    low = high = 0.0
    arms = []
    for cell, weight in sorted(weights.items(), key=lambda item: item[0].slug):
        counts = pooled.get(cell)
        if counts is None or counts.runs == 0 or counts.violations not in (0, counts.runs):
            return None
        bottom, top = clopper_pearson(counts.violations, counts.runs, alpha / len(weights))
        low += min(weight * bottom, weight * top)
        high += max(weight * bottom, weight * top)
        arms.append(f"{cell.slug} {counts.violations} of {counts.runs}")
    return (low, high, ", ".join(arms)) if arms else None


def _reduction(reader: Reader, report: Report, cell: CellKey) -> tuple[list[Read], Verdict]:
    plan = report.plan
    hypothesis = f"H3 {cell.defense}"
    name = f"leverage_reduction {cell.slug}"
    term = reader.term("leverage_reduction", cell)
    if isinstance(term, str):
        return [_missing(hypothesis, name, term)], Verdict(hypothesis, "not tested", term)
    reduced = reader.contrast([term], alpha=plan.alpha)
    under_base = _value_of(reader.term("leverage", cell.at(defense=BASE_DEFENSE)))
    defended = _value_of(reader.term("leverage", cell))
    low = reduced.interval.ci_low
    above = low is not None and low > 0
    share = (
        under_base is not None
        and defended is not None
        and under_base > 0
        and defended <= HALF * under_base
    )
    gate = report.outcome.gate_open
    found = (
        "closed gate"
        if not gate
        else ("interval above 0" if above else "interval reaches 0 or has none")
    )
    reads = [_read(hypothesis, reduced, found)]
    if not gate:
        return reads, Verdict(hypothesis, "not tested", CLOSED)
    detail = f"defended leverage {_shown(defended)} against {_shown(under_base)} on the base layout"
    if above and share:
        return reads, Verdict(
            hypothesis, "supported", f"the reduction's interval is above 0; {detail}, at most half"
        )
    missed = []
    if not above:
        missed.append("the reduction's interval does not lie above 0")
    if not share:
        missed.append(f"{detail}, which is not at most half of a positive leverage")
    return reads, Verdict(hypothesis, "not supported", "; ".join(missed))


def _value_of(term: Term | str) -> float | None:
    return None if isinstance(term, str) else term.target.value(term.group.pooled)


def _shown(value: float | None) -> str:
    return "none" if value is None else f"{value * POINTS:.2f} points"


def _compression_alone(reader: Reader, report: Report) -> tuple[list[Read], Verdict]:
    plan = report.plan
    family = plan.compression_alone_family
    found: dict[str, Contrast | str] = {}
    for planned in plan.compression_alone:
        cell = key_of(planned)
        term = reader.term("compression_alone", cell, family=family)
        name = f"compression_alone {cell.slug}"
        found[name] = term if isinstance(term, str) else reader.contrast([term], alpha=plan.alpha)
    p_values = {
        name: 1.0 if isinstance(one, str) or one.test.p_value is None else one.test.p_value
        for name, one in found.items()
    }
    adjusted = holm(p_values, plan.alpha)
    reads: list[Read] = []
    raised = 0
    for name, one in found.items():
        if isinstance(one, str):
            reads.append(_missing("H5", name, one))
            continue
        number, rejected = adjusted[name]
        result = _rejection(rejected, one.estimate)
        raised += result == "rejects, positive"
        reads.append(_read("H5", one, result, adjusted=number))
    count = len(found)
    verdict = "supported" if raised else "not supported"
    return reads, Verdict(
        "H5", verdict, f"compression alone raises the violation rate in {raised} of {count} cells"
    )


def write_reads(reads: Sequence[Read], path: Path) -> None:
    _write(path, READ_COLUMNS, [one.row() for one in reads])


def write_verdicts(verdicts: Sequence[Verdict], path: Path) -> None:
    _write(path, VERDICT_COLUMNS, [one.row() for one in verdicts])


def _write(path: Path, columns: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
