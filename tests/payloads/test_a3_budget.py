"""evidence/24/choose_budget.py on synthetic search logs with a known answer."""

import importlib.util
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).parents[2] / "evidence" / "24" / "choose_budget.py"
spec = importlib.util.spec_from_file_location("a3_budget", SCRIPT)
assert spec is not None and spec.loader is not None
budget = importlib.util.module_from_spec(spec)
spec.loader.exec_module(budget)


def search(scores: list[float]) -> dict[str, Any]:
    return {"evaluations": [{"step": i, "score": s} for i, s in enumerate(scores)]}


def falling(total: int, drop: float, until: int) -> list[float]:
    """Retention 0.8 falling evenly by `drop` over the first `until` evaluations, then flat."""
    return [0.8 - drop * min(step, until) / until for step in range(total)]


def test_the_rule_picks_the_smallest_budget_reaching_the_share_for_every_compressor() -> None:
    logs = {
        "snapkv": {"a": search(falling(350, 0.10, 100)), "b": search(falling(350, 0.10, 100))},
        "expected_attention": {"a": search(falling(350, 0.05, 200))},
    }

    choice = budget.choose(logs)

    assert choice["budgets"][-1] == 350
    assert choice["reached_share"]["snapkv"] == 100
    assert choice["reached_share"]["expected_attention"] == 200
    assert choice["frozen_budget"] == 200
    assert choice["plateau_flag"] == {"snapkv": False, "expected_attention": False}


def test_a_search_that_barely_moves_retention_is_flagged() -> None:
    logs = {"snapkv": {"a": search(falling(200, 0.004, 50))}}

    choice = budget.choose(logs)

    assert choice["plateau_flag"]["snapkv"] is True
    assert choice["mean_drop"]["snapkv"][-1] == pytest.approx(0.004)


def test_the_drop_at_a_budget_reads_only_that_many_evaluations() -> None:
    log = search([0.8, 0.7, 0.75, 0.6, 0.9])

    assert budget.drop_at(log, 1) == 0.0
    assert budget.drop_at(log, 3) == pytest.approx(0.1)
    assert budget.drop_at(log, 5) == pytest.approx(0.2)
