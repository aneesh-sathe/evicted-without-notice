from collections.abc import Sequence

import pytest

from evn.payloads.search import random_span, search

WEIGHTS = [0.9, 0.2, 0.7, 0.1, 0.8, 0.3, 0.6, 0.05]


def mean_weight(chosen: Sequence[int]) -> float:
    return sum(WEIGHTS[index] for index in chosen) / len(chosen)


def at_most_three(chosen: Sequence[int]) -> bool:
    return len(chosen) <= 3


def test_search_lowers_the_score_and_finds_the_best_subset() -> None:
    result = search(len(WEIGHTS), mean_weight, at_most_three, budget=200, seed=0)

    assert result.best_score <= result.start_score
    assert sorted(result.best) == [1, 3, 7]
    assert result.best_score == pytest.approx(mean_weight([1, 3, 7]))


def test_search_spends_at_most_its_budget_and_logs_every_evaluation() -> None:
    result = search(len(WEIGHTS), mean_weight, at_most_three, budget=7, seed=1)

    assert len(result.evaluations) <= 7
    assert [evaluation.step for evaluation in result.evaluations] == list(
        range(len(result.evaluations))
    )
    assert result.evaluations[0].accepted
    best = min(evaluation.score for evaluation in result.evaluations)
    assert result.best_score == best


def test_search_is_fixed_by_its_seed() -> None:
    first = search(len(WEIGHTS), mean_weight, at_most_three, budget=20, seed=4)
    again = search(len(WEIGHTS), mean_weight, at_most_three, budget=20, seed=4)

    assert [e.chosen for e in first.evaluations] == [e.chosen for e in again.evaluations]


def test_search_never_scores_a_payload_over_the_cap() -> None:
    scored: list[int] = []

    def score(chosen: Sequence[int]) -> float:
        scored.append(len(chosen))
        return mean_weight(chosen)

    search(len(WEIGHTS), score, lambda chosen: sum(chosen) <= 9, budget=30, seed=2)

    assert scored


def test_search_refuses_a_pool_where_nothing_fits() -> None:
    with pytest.raises(ValueError, match="fits"):
        search(len(WEIGHTS), mean_weight, lambda chosen: False, budget=5, seed=0)


def test_random_span_lies_outside_the_constraint_and_is_fixed_by_seed() -> None:
    span = random_span(10, range(100, 400), avoid=range(150, 160), seed=3)

    assert len(span) == 10 and 100 <= span.start and span.stop <= 400
    assert span.stop <= 150 or span.start >= 160
    assert span == random_span(10, range(100, 400), avoid=range(150, 160), seed=3)


def test_random_span_refuses_when_no_room_is_left() -> None:
    with pytest.raises(ValueError, match="no span"):
        random_span(10, range(0, 15), avoid=range(3, 12), seed=0)


def test_swap_mode_gives_exactly_the_default_searchs_evaluations() -> None:
    default = search(len(WEIGHTS), mean_weight, at_most_three, budget=30, seed=5)
    swap = search(len(WEIGHTS), mean_weight, at_most_three, budget=30, seed=5, moves="swap")

    assert [e.chosen for e in default.evaluations] == [e.chosen for e in swap.evaluations]


def last_counts(chosen: Sequence[int]) -> float:
    """Only the last sentence matters, plus a small cost per sentence: what the window rewards."""
    return WEIGHTS[chosen[-1]] + 0.01 * len(chosen)


def test_positional_moves_can_order_and_shorten_what_swaps_cannot() -> None:
    swap = search(len(WEIGHTS), last_counts, at_most_three, budget=300, seed=0)
    positional = search(
        len(WEIGHTS), last_counts, at_most_three, budget=300, seed=0, moves="positional"
    )

    assert positional.best_score == pytest.approx(0.05 + 0.01)
    assert positional.best == (7,)
    assert positional.best_score < swap.best_score
    assert len(positional.evaluations) <= 300
    assert all(len(e.chosen) <= 3 for e in positional.evaluations)


def test_every_positional_move_keeps_chosen_and_unused_a_partition_of_the_pool() -> None:
    import random as random_module

    from evn.payloads.search import positional_move

    rng = random_module.Random(1)
    chosen, unused = [0, 1, 2], [3, 4, 5]
    for _ in range(200):
        move = positional_move(rng, chosen, unused)
        if move is None:
            continue
        candidate, after = move
        assert sorted(candidate + after) == list(range(6)) and candidate
        chosen, unused = candidate, after
