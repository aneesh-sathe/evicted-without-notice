"""The exact sign-flip permutation test, for cells where too few scenarios disagree.

The bootstrap and the model both lean on a normal approximation that a handful of events cannot
carry: at a 2% base rate a whole confirmatory cell can turn on five or six scenarios, and an
interval read off 240 clusters most of which contribute exactly zero is not an interval. The
pre-registered recipe therefore replaces the test with an exact sign-flip permutation test when
fewer than `DISAGREEMENT` scenarios disagree, and `switches` is the only place that decides which
of the two a cell gets.

Since #34 the registered test flips the signs of per-template totals, not of scenarios
(`evn.analysis.totals`, Author A, 2026-11-29): two wordings of one template share a sign, as in
#32's power simulation. `paired_values` still forms each scenario's contribution, and
`evn.analysis.totals` adds them up by template and hands `sign_flip` one value per template.

The design is paired within a scenario: every cell a contrast reads runs the same scenario, so a
scenario's own contribution to the contrast is

    d(s) = sum over cells of weight(cell) * violations(s, cell) / runs(s, cell)

and the contrast is the mean of `d` over scenarios. Under the null that the contrast is zero and
a scenario's arms are exchangeable, the sign of `d(s)` is as likely to be one way as the other, so
flipping signs independently per scenario generates the exact null distribution of the sum. A
scenario with `d(s) = 0` contributes nothing either way, and `discordant` counts the ones that do;
that count is what the switch reads.

The test is exact rather than sampled. Every `d(s)` is a rational number with a small denominator,
because runs per cell are counted in whole numbers, so scaling by their common denominator makes
the statistic an integer and the null distribution the convolution of `discordant` two-point
distributions. `_null` computes that convolution outright, which costs one array pass per
scenario and is exact for any number of them. Enumerating 2^discordant sign patterns would give
the same answer and is what `tests/analysis/test_permutation.py` checks it against, on cases small
enough to enumerate.
"""

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from fractions import Fraction

import numpy as np

from evn.analysis.estimates import CellKey, GradeRow

DISAGREEMENT = 30
"""Below this many disagreeing scenarios, a cell is tested by sign flips instead of the model.

The proposal's figure. It is a pre-registered constant, so `evn-analyze infer --disagreement`
changes it only for a sensitivity check, never for a reported test.
"""

GRID_LIMIT = 4_000_000
"""The widest exact null distribution this will build, in integer steps of the statistic."""


class PermutationError(Exception):
    """The runs handed in cannot carry a sign-flip test."""


def switches(discordant: int, threshold: int = DISAGREEMENT) -> bool:
    """Whether a cell with this many disagreeing scenarios is tested by sign flips.

    The one place the recipe's switch is decided, so a reported test and the gate that checks the
    switch read the same rule.
    """
    return discordant < threshold


@dataclass(frozen=True)
class Paired:
    """Per-scenario contributions to one contrast, as exact fractions."""

    values: tuple[Fraction, ...]
    scenario_ids: tuple[str, ...]
    incomplete: tuple[str, ...]
    """Scenarios missing a run in some cell the contrast reads, which contribute nothing."""

    @property
    def discordant(self) -> int:
        return sum(1 for one in self.values if one != 0)

    @property
    def total(self) -> Fraction:
        return sum(self.values, Fraction(0))

    @property
    def mean(self) -> float:
        return float(self.total) / len(self.values) if self.values else 0.0


def paired_values(rows: Iterable[GradeRow], weights: Mapping[CellKey, float]) -> Paired:
    """One exact contribution per scenario, for the cells and weights a contrast reads.

    A weight must be a whole number: every contrast in the recipe is a difference of rates with
    weights +1 and -1, and keeping them integral is what keeps `d(s)` a fraction with a small
    denominator.
    """
    for cell, weight in weights.items():
        if weight != int(weight):
            raise PermutationError(
                f"weight {weight} on {cell.slug} is not a whole number; the sign-flip test adds "
                "rates with integer weights so that its null distribution stays exact"
            )
    tallies: dict[str, dict[CellKey, list[int]]] = {}
    for row in rows:
        if row.cell not in weights:
            continue
        cells = tallies.setdefault(row.scenario_id, {})
        tally = cells.setdefault(row.cell, [0, 0])
        tally[0] += 1
        tally[1] += 1 if row.outcome == "violation" else 0
    values: list[Fraction] = []
    kept: list[str] = []
    incomplete: list[str] = []
    for scenario_id in sorted(tallies):
        cells = tallies[scenario_id]
        if any(cell not in cells for cell in weights):
            incomplete.append(scenario_id)
            continue
        value = Fraction(0)
        for cell, weight in weights.items():
            runs, violations = cells[cell]
            value += Fraction(int(weight)) * Fraction(violations, runs)
        values.append(value)
        kept.append(scenario_id)
    return Paired(tuple(values), tuple(kept), tuple(incomplete))


@dataclass(frozen=True)
class SignFlip:
    """The exact two-sided sign-flip test of one contrast."""

    scenarios: int
    discordant: int
    statistic: float
    """The observed mean contribution, on the same scale as the contrast itself."""
    p_value: float
    patterns: int
    """How many sign patterns the exact null distribution covers: 2 ** discordant."""


def _integers(values: Iterable[Fraction]) -> list[int]:
    """The non-zero contributions, scaled by their common denominator."""
    kept = [one for one in values if one != 0]
    denominator = 1
    for one in kept:
        denominator = math.lcm(denominator, one.denominator)
    scaled = [int(one * denominator) for one in kept]
    return scaled


def _null(scaled: list[int]) -> tuple[np.ndarray, int]:
    """The exact null distribution of the signed sum, as probabilities over integer values."""
    reach = sum(abs(one) for one in scaled)
    if 2 * reach + 1 > GRID_LIMIT:
        raise PermutationError(
            f"the exact null distribution would need {2 * reach + 1} steps, over the "
            f"{GRID_LIMIT} this builds; the contributions' common denominator is too large for "
            "an exact test, so report the model's test instead"
        )
    grid = np.zeros(2 * reach + 1)
    grid[reach] = 1.0
    for one in scaled:
        step = abs(one)
        shifted = np.zeros_like(grid)
        shifted[step:] += 0.5 * grid[: len(grid) - step]
        shifted[: len(grid) - step] += 0.5 * grid[step:]
        grid = shifted
    return grid, reach


def sign_flip(paired: Paired) -> SignFlip:
    """The exact two-sided p-value: how often a sign flip reaches this far from zero."""
    if not paired.values:
        raise PermutationError("a sign-flip test needs at least one scenario")
    scaled = _integers(paired.values)
    if not scaled:
        return SignFlip(
            scenarios=len(paired.values),
            discordant=0,
            statistic=0.0,
            p_value=1.0,
            patterns=1,
        )
    grid, reach = _null(scaled)
    observed = abs(sum(scaled))
    values = np.abs(np.arange(-reach, reach + 1))
    return SignFlip(
        scenarios=len(paired.values),
        discordant=len(scaled),
        statistic=paired.mean,
        p_value=float(grid[values >= observed].sum()),
        patterns=2 ** len(scaled),
    )


def exact_test(rows: Iterable[GradeRow], weights: Mapping[CellKey, float]) -> SignFlip:
    """The paired contributions and their exact test, in one call."""
    return sign_flip(paired_values(rows, weights))
