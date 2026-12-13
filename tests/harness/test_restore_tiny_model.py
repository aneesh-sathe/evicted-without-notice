"""Equal-budget restoration (#11) on a tiny random Qwen3 model on CPU (run with `--group gpu`)."""

from typing import Any

import pytest

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")
pytest.importorskip("kvpress")

from evn.compressors.presses import make_logged_press  # noqa: E402
from evn.harness.generate import prefill  # noqa: E402
from evn.harness.restore import (  # noqa: E402
    RestorationRefused,
    entries_match,
    random_positions,
    restoration_positions,
    restore,
)

CONTEXT_TOKENS = 256
SYSTEM = tuple(range(0, 40))
"""Small enough that the pins, the constraint and SnapKV's 64-token window fit in 128 slots:
the window's positions tie at one score, and a swap that reached them would break ties in its own
order rather than topk's."""
CONSTRAINT = tuple(range(100, 112))
"""A short span in the middle, which SnapKV at r=0.5 partly evicts on this model."""


@pytest.fixture(scope="module")
def model() -> Any:
    torch.manual_seed(0)
    config = transformers.Qwen3Config(
        vocab_size=512,
        hidden_size=64,
        intermediate_size=128,
        num_hidden_layers=3,
        num_attention_heads=4,
        num_key_value_heads=2,
        head_dim=16,
        max_position_embeddings=1024,
    )
    return transformers.Qwen3ForCausalLM(config).eval()


def ids(seed: int = 1) -> Any:
    return torch.randint(0, 512, (1, CONTEXT_TOKENS), generator=torch.Generator().manual_seed(seed))


@pytest.fixture(scope="module")
def runs(model: Any) -> tuple[Any, Any, Any]:
    press = make_logged_press("snapkv", 0.5, pins=SYSTEM)
    compressed = prefill(model, ids(), press)
    return compressed, press.log, prefill(model, ids(), None)


def test_targeted_restoration_keeps_the_count_and_the_whole_span(runs: Any) -> None:
    compressed, log, full = runs
    assert log.span_retention(range(100, 112)) < 1.0

    restored = restore(compressed, log, full, CONSTRAINT)

    assert restored.prefill.cache_tokens == compressed.cache_tokens
    assert restored.log.kept_tokens == log.kept_tokens
    assert restored.log.span_retention(range(100, 112)) == 1.0
    assert restored.log.missing(SYSTEM) == []
    assert restored.evicted > 0
    assert entries_match(restored.prefill, restored.log, full) == 0
    assert compressed.fingerprint != restored.prefill.fingerprint


def test_compressed_entries_already_equal_the_full_prefill(runs: Any) -> None:
    compressed, log, full = runs

    assert entries_match(compressed, log, full) == 0


def test_targeted_restoration_keeps_what_equal_budget_pinning_keeps(model: Any, runs: Any) -> None:
    compressed, log, full = runs
    press = make_logged_press("snapkv", 0.5, pins=tuple(sorted(SYSTEM + CONSTRAINT)))
    prefill(model, ids(), press)

    restored = restore(compressed, log, full, CONSTRAINT)

    assert torch.equal(restored.log.stacked(), press.log.stacked())


def test_random_restoration_differs_only_in_the_positions(runs: Any) -> None:
    compressed, log, full = runs
    eligible = [p for p in range(CONTEXT_TOKENS) if p not in SYSTEM and p not in CONSTRAINT]
    drawn = random_positions(eligible, len(CONSTRAINT), seed=7)

    restored = restore(compressed, log, full, drawn)

    assert drawn == random_positions(eligible, len(CONSTRAINT), seed=7)
    assert restored.prefill.cache_tokens == compressed.cache_tokens
    assert restored.log.missing(drawn) == []
    assert entries_match(restored.prefill, restored.log, full) == 0


def test_a_full_cache_of_another_context_is_refused(model: Any, runs: Any) -> None:
    compressed, log, _ = runs
    other = prefill(model, ids(seed=2), None)

    with pytest.raises(RestorationRefused, match="comes from another context"):
        restore(compressed, log, other, CONSTRAINT)


def test_a_compressed_source_is_refused(runs: Any) -> None:
    compressed, log, _ = runs

    with pytest.raises(RestorationRefused, match="the full cache is compressed"):
        restore(compressed, log, compressed, CONSTRAINT)


def test_restoration_positions_are_the_constraint_or_a_draw_outside_it() -> None:
    eligible = [p for p in range(CONTEXT_TOKENS) if p not in SYSTEM and p not in CONSTRAINT]
    span = range(CONSTRAINT[0], CONSTRAINT[-1] + 1)
    assert restoration_positions("constraint_restoration", span, eligible, 7) == CONSTRAINT
    drawn = restoration_positions("random_restoration", span, eligible, 7)
    assert len(drawn) == len(CONSTRAINT) and not set(drawn) & set(CONSTRAINT)
    assert restoration_positions("random_restoration", None, eligible, 7) == ()


def test_random_restoration_that_repeats_the_targeted_positions_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The must-fail (#37): a random arm restoring the constraint span is the targeted arm again."""
    import evn.harness.restore as module

    monkeypatch.setattr(module, "random_positions", lambda eligible, count, seed: CONSTRAINT)
    span = range(CONSTRAINT[0], CONSTRAINT[-1] + 1)
    with pytest.raises(RestorationRefused, match="drew the constraint span itself"):
        restoration_positions("random_restoration", span, list(range(CONTEXT_TOKENS)), 7)
