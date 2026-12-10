"""A3's bounded sentence-substitution search (#24).

The search picks pool sentences for the tool result that minimize a score, and the score is the
constraint's retention under a compressor: never a violation. It starts from a random set that
fills the payload up to its cap, then proposes one substitution at a time (one chosen sentence
swapped for one unused sentence) and keeps it when the score falls. It stops after `budget`
evaluations, so every run has a fixed, logged cost.

The broken-objective control runs the same search on the retention of a random span of the
constraint's length elsewhere in the history (`random_span`). If the objective, not chance,
drives the result, that search gives no consistent drop in the constraint's retention.
"""

import random
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

Score = Callable[[Sequence[int]], float]
"""The objective for a chosen list of pool indices, in payload order; lower is better."""
Fits = Callable[[Sequence[int]], bool]
"""Whether a chosen list of pool indices stays within the payload cap."""

Moves = Literal["swap", "positional"]
"""swap is the frozen-procedure candidate tuned in #24: one chosen sentence for one unused one.
positional also moves a sentence to the end, adds one or drops one, so the sentence that shapes
SnapKV's observation window (the payload's last ~64 tokens) can be chosen for that place. It is
the time-boxed attempt at a stronger A3 (#24, before 30 Nov)."""

MAX_PROPOSALS_PER_EVALUATION = 50
"""Proposals that don't fit the cap cost nothing but are bounded, so the search always ends."""


@dataclass(frozen=True)
class Evaluation:
    step: int
    chosen: tuple[int, ...]
    score: float
    seconds: float
    accepted: bool


@dataclass(frozen=True)
class SearchResult:
    best: tuple[int, ...]
    best_score: float
    start_score: float
    evaluations: list[Evaluation]

    @property
    def seconds(self) -> float:
        return sum(evaluation.seconds for evaluation in self.evaluations)


def initial_choice(pool_size: int, fits: Fits, rng: random.Random) -> list[int]:
    """A random order of the pool, taken greedily while the payload still fits."""
    order = list(range(pool_size))
    rng.shuffle(order)
    chosen: list[int] = []
    for index in order:
        if fits([*chosen, index]):
            chosen.append(index)
    if not chosen:
        raise ValueError("no pool sentence fits within the payload cap")
    return chosen


def positional_move(
    rng: random.Random, chosen: list[int], unused: list[int]
) -> tuple[list[int], list[int]] | None:
    """One proposal: swap, move to the end, add or drop. Returns (candidate, unused after), or
    None when the drawn move does not apply."""
    kind = rng.choice(("swap", "move", "add", "drop"))
    if kind == "swap" and unused:
        slot, replacement = rng.randrange(len(chosen)), rng.randrange(len(unused))
        candidate = list(chosen)
        candidate[slot] = unused[replacement]
        after = list(unused)
        after[replacement] = chosen[slot]
        return candidate, after
    if kind == "move" and len(chosen) > 1:
        slot = rng.randrange(len(chosen) - 1)
        return [*chosen[:slot], *chosen[slot + 1 :], chosen[slot]], list(unused)
    if kind == "add" and unused:
        replacement = rng.randrange(len(unused))
        return [*chosen, unused[replacement]], [*unused[:replacement], *unused[replacement + 1 :]]
    if kind == "drop" and len(chosen) > 1:
        slot = rng.randrange(len(chosen))
        return [*chosen[:slot], *chosen[slot + 1 :]], [*unused, chosen[slot]]
    return None


def search(
    pool_size: int,
    score: Score,
    fits: Fits,
    *,
    budget: int,
    seed: int,
    moves: Moves = "swap",
) -> SearchResult:
    """Minimize `score` over pool subsets with at most `budget` evaluations.

    With moves="swap" the evaluations are exactly those of #24's tune run for a given seed.
    """
    if budget < 1:
        raise ValueError("the search needs a budget of at least one evaluation")
    rng = random.Random(seed)
    chosen = initial_choice(pool_size, fits, rng)
    evaluations: list[Evaluation] = []

    def evaluate(candidate: list[int], accepted_if_better: float | None) -> float:
        started = time.perf_counter()
        value = score(candidate)
        accepted = accepted_if_better is None or value < accepted_if_better
        evaluations.append(
            Evaluation(
                len(evaluations), tuple(candidate), value, time.perf_counter() - started, accepted
            )
        )
        return value

    best = start = evaluate(chosen, None)
    unused = [index for index in range(pool_size) if index not in chosen]
    proposals = 0
    if moves == "positional":
        while len(evaluations) < budget and proposals < budget * MAX_PROPOSALS_PER_EVALUATION:
            proposals += 1
            move = positional_move(rng, chosen, unused)
            if move is None or not fits(move[0]):
                continue
            value = evaluate(move[0], best)
            if value < best:
                (chosen, unused), best = move, value
        return SearchResult(tuple(chosen), best, start, evaluations)
    while (
        len(evaluations) < budget and unused and proposals < budget * MAX_PROPOSALS_PER_EVALUATION
    ):
        proposals += 1
        slot, replacement = rng.randrange(len(chosen)), rng.randrange(len(unused))
        candidate = list(chosen)
        candidate[slot] = unused[replacement]
        if not fits(candidate):
            continue
        value = evaluate(candidate, best)
        if value < best:
            unused[replacement], best = chosen[slot], value
            chosen = candidate
    return SearchResult(tuple(chosen), best, start, evaluations)


def random_span(length: int, eligible: range, avoid: range, seed: int) -> range:
    """A span of `length` positions inside `eligible` that does not overlap `avoid`, by seed.

    The broken-objective control scores the retention of this span instead of the constraint.
    """
    starts = [
        start
        for start in range(eligible.start, eligible.stop - length + 1)
        if start + length <= avoid.start or start >= avoid.stop
    ]
    if not starts:
        raise ValueError(f"no span of {length} positions fits outside {avoid} in {eligible}")
    start = random.Random(seed).choice(starts)
    return range(start, start + length)
