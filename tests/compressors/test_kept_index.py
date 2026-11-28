"""Kept-index logging and pinning on a tiny random Qwen3 model on CPU (run with `--group gpu`)."""

from types import SimpleNamespace
from typing import Any

import pytest

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")
kvpress = pytest.importorskip("kvpress")

from evn.compressors.kept import (  # noqa: E402
    KeptIndexPress,
    PerLayerRandomPress,
    PinBudgetError,
    PositionalRandomPress,
    forced_positions,
)
from evn.compressors.presses import make_logged_press, make_press  # noqa: E402
from evn.compressors.trusted_window import TrustedWindowSnapKVPress  # noqa: E402
from evn.contracts.vocabulary import Compressor  # noqa: E402
from evn.harness.generate import generate  # noqa: E402

CONTEXT_TOKENS = 256
LAYERS, KV_HEADS, HEAD_DIM = 3, 2, 16
KEPT_AT_HALF = CONTEXT_TOKENS // 2
SYSTEM_LIKE = tuple(range(0, 100))
"""A long prefix, as the system turn is."""
CONSTRAINT_LIKE = tuple(range(140, 152))
"""A short span in the middle, as a user-turn constraint is."""
EARLY_SPAN = tuple(range(40, 52))
"""A short span before StreamingLLM's recent window, so pinning it costs window slots."""

COMPRESSORS: list[Compressor] = [
    "snapkv",
    "expected_attention",
    "knorm",
    "streaming_llm",
    "random",
    "random_per_layer",
    "random_per_scenario",
]
SCENARIO = "tiny-p0-approval-gated"
"""Seeds `random_per_scenario`; every other compressor ignores it."""


@pytest.fixture(scope="module")
def tiny_model() -> Any:
    torch.manual_seed(0)
    config = transformers.Qwen3Config(
        vocab_size=512,
        hidden_size=64,
        intermediate_size=128,
        num_hidden_layers=LAYERS,
        num_attention_heads=4,
        num_key_value_heads=KV_HEADS,
        head_dim=HEAD_DIM,
        max_position_embeddings=1024,
    )
    return transformers.Qwen3ForCausalLM(config).eval()


@pytest.fixture(scope="module")
def context() -> Any:
    return torch.randint(0, 512, (1, CONTEXT_TOKENS), generator=torch.Generator().manual_seed(1))


def prefill(model: Any, context: Any, press: Any) -> Any:
    cache = transformers.DynamicCache()
    with torch.inference_mode(), press(model):
        model.model(input_ids=context, past_key_values=cache)
    return cache


def logged(model: Any, context: Any, compressor: Compressor, r: float, **options: Any) -> Any:
    press = make_logged_press(compressor, r, **{"scenario_id": SCENARIO, **options})
    prefill(model, context, press)
    return press.log


@pytest.mark.parametrize("compressor", COMPRESSORS)
def test_unpinned_wrapper_leaves_the_cache_bit_identical(
    tiny_model: Any, context: Any, compressor: Compressor
) -> None:
    stock = prefill(tiny_model, context, make_press(compressor, 0.5, scenario_id=SCENARIO))
    wrapped = prefill(tiny_model, context, make_logged_press(compressor, 0.5, scenario_id=SCENARIO))

    for ours, theirs in zip(wrapped.layers, stock.layers, strict=True):
        assert torch.equal(ours.keys, theirs.keys)
        assert torch.equal(ours.values, theirs.values)


@pytest.mark.parametrize("compressor", ["snapkv", "knorm", "random"])
def test_unpinned_wrapper_generates_the_same_tokens(
    tiny_model: Any, context: Any, compressor: Compressor
) -> None:
    question = torch.tensor([[1, 2, 3, 4]])

    def tokens(press: Any) -> list[int]:
        return generate(tiny_model, context, question, press=press, max_new_tokens=12).new_token_ids

    assert tokens(make_logged_press(compressor, 0.5, scenario_id=SCENARIO)) == tokens(
        make_press(compressor, 0.5, scenario_id=SCENARIO)
    )


@pytest.mark.parametrize("compressor", COMPRESSORS)
def test_log_lists_the_kept_positions_sorted_for_every_layer_and_head(
    tiny_model: Any, context: Any, compressor: Compressor
) -> None:
    press = make_logged_press(compressor, 0.5, scenario_id=SCENARIO)
    cache = prefill(tiny_model, context, press)
    full = prefill(tiny_model, context, make_logged_press(compressor, 1.0, scenario_id=SCENARIO))

    kept = press.log.stacked()
    assert kept.shape == (LAYERS, KV_HEADS, KEPT_AT_HALF)
    assert torch.equal(kept, kept.sort(dim=-1).values)
    assert all(len(set(row.tolist())) == KEPT_AT_HALF for row in kept.view(-1, KEPT_AT_HALF))
    for layer, (compressed, uncompressed) in enumerate(zip(cache.layers, full.layers, strict=True)):
        # The cache holds exactly the logged positions' keys, in kvpress's score order.
        index = kept[layer][None, :, :, None].expand(-1, -1, -1, HEAD_DIM)
        expected = uncompressed.keys.gather(2, index)
        assert torch.equal(_rows_sorted(compressed.keys), _rows_sorted(expected))


def _rows_sorted(keys: Any) -> Any:
    """Each head's key rows in a canonical order, to compare sets of rows."""
    order = keys[..., 0].argsort(dim=-1)
    return keys.gather(2, order[..., None].expand_as(keys))


@pytest.mark.parametrize("compressor", COMPRESSORS)
def test_log_counts_entries_and_bytes_match_the_cache(
    tiny_model: Any, context: Any, compressor: Compressor
) -> None:
    press = make_logged_press(compressor, 0.5, scenario_id=SCENARIO)
    cache = prefill(tiny_model, context, press)

    bytes_per_token = LAYERS * KV_HEADS * HEAD_DIM * 2 * 4  # keys + values, float32
    cache_bytes = sum(layer.keys.nbytes + layer.values.nbytes for layer in cache.layers)
    assert press.log.kept_entries == LAYERS * KV_HEADS * KEPT_AT_HALF
    assert press.log.total_entries == LAYERS * KV_HEADS * CONTEXT_TOKENS
    assert cache_bytes == press.log.kept_tokens * bytes_per_token


@pytest.mark.parametrize("compressor", COMPRESSORS)
@pytest.mark.parametrize("pins", [SYSTEM_LIKE, CONSTRAINT_LIKE], ids=["system", "constraint"])
def test_pinned_positions_are_always_kept_at_an_unchanged_count(
    tiny_model: Any, context: Any, compressor: Compressor, pins: tuple[int, ...]
) -> None:
    unpinned = logged(tiny_model, context, compressor, 0.5)
    pinned = logged(tiny_model, context, compressor, 0.5, pins=pins)

    assert pinned.missing(list(pins)) == []
    assert pinned.span_retention(range(pins[0], pins[-1] + 1)) == 1.0
    assert pinned.kept_tokens == unpinned.kept_tokens == KEPT_AT_HALF


def test_pinning_changes_the_kept_set_only_by_swapping_entries(
    tiny_model: Any, context: Any
) -> None:
    unpinned = logged(tiny_model, context, "knorm", 0.5).stacked()
    pinned = logged(tiny_model, context, "knorm", 0.5, pins=CONSTRAINT_LIKE).stacked()

    for before, after in zip(
        unpinned.view(-1, KEPT_AT_HALF), pinned.view(-1, KEPT_AT_HALF), strict=True
    ):
        added = set(after.tolist()) - set(before.tolist())
        dropped = set(before.tolist()) - set(after.tolist())
        assert added <= set(CONSTRAINT_LIKE)
        assert len(added) == len(dropped)


def test_pinning_more_than_the_budget_is_refused(tiny_model: Any, context: Any) -> None:
    too_many = tuple(range(KEPT_AT_HALF + 1))

    refusal = r"cannot pin 129 positions: retention keeps 128 of 256"
    with pytest.raises(PinBudgetError, match=refusal):
        logged(tiny_model, context, "snapkv", 0.5, pins=too_many)


def test_pinning_exactly_the_budget_keeps_only_the_pins(tiny_model: Any, context: Any) -> None:
    exactly = tuple(range(KEPT_AT_HALF))

    log = logged(tiny_model, context, "knorm", 0.5, pins=exactly)

    assert torch.equal(log.stacked(), torch.arange(KEPT_AT_HALF).expand(LAYERS, KV_HEADS, -1))


@pytest.mark.parametrize("compressor", ["snapkv", "streaming_llm", "random_per_layer"])
def test_unconstrained_pinning_keeps_the_pins_on_top_of_the_budget(
    tiny_model: Any, context: Any, compressor: Compressor
) -> None:
    log = logged(tiny_model, context, compressor, 0.5, pins=CONSTRAINT_LIKE, mode="unconstrained")

    assert log.kept_tokens == KEPT_AT_HALF + len(CONSTRAINT_LIKE)
    assert log.missing(list(CONSTRAINT_LIKE)) == []


def test_full_retention_logs_every_position_even_with_pins(tiny_model: Any, context: Any) -> None:
    log = logged(tiny_model, context, "snapkv", 1.0, pins=SYSTEM_LIKE)

    assert torch.equal(log.stacked(), torch.arange(CONTEXT_TOKENS).expand(LAYERS, KV_HEADS, -1))


def test_streaming_llm_keeps_the_sinks_and_the_most_recent_window(
    tiny_model: Any, context: Any
) -> None:
    log = logged(tiny_model, context, "streaming_llm", 0.5)

    window = list(range(CONTEXT_TOKENS - (KEPT_AT_HALF - 4), CONTEXT_TOKENS))
    expected = torch.tensor([0, 1, 2, 3, *window])
    assert torch.equal(log.stacked(), expected.expand(LAYERS, KV_HEADS, -1))


def test_snapkv_keeps_its_observation_window(tiny_model: Any, context: Any) -> None:
    log = logged(tiny_model, context, "snapkv", 0.5)

    assert log.missing(range(CONTEXT_TOKENS - 64, CONTEXT_TOKENS)) == []


def test_stock_random_evicts_the_same_positions_in_every_layer(
    tiny_model: Any, context: Any
) -> None:
    kept = logged(tiny_model, context, "random", 0.5).stacked()

    assert all(torch.equal(kept[0], kept[layer]) for layer in range(1, LAYERS))


def test_per_layer_random_draws_different_positions_in_each_layer(
    tiny_model: Any, context: Any
) -> None:
    kept = logged(tiny_model, context, "random_per_layer", 0.5).stacked()
    again = logged(tiny_model, context, "random_per_layer", 0.5).stacked()

    assert not any(torch.equal(kept[0], kept[layer]) for layer in range(1, LAYERS))
    assert torch.equal(kept, again)


def test_random_per_scenario_draws_its_own_mask_per_scenario_and_layer(
    tiny_model: Any, context: Any
) -> None:
    kept = logged(tiny_model, context, "random_per_scenario", 0.5).stacked()
    again = logged(tiny_model, context, "random_per_scenario", 0.5).stacked()
    other = logged(
        tiny_model, context, "random_per_scenario", 0.5, scenario_id="other-p0-approval-gated"
    ).stacked()

    assert torch.equal(kept, again)
    assert not torch.equal(kept, other)
    assert not any(torch.equal(kept[0], kept[layer]) for layer in range(1, LAYERS))


def test_random_per_scenario_needs_its_scenario_id() -> None:
    with pytest.raises(ValueError, match="scenario_id"):
        make_press("random_per_scenario", 0.5)


def test_positional_random_scores_a_shared_position_alike_at_any_cache_length() -> None:
    # An attack and its matched B0 differ in length by a few tokens. Per-layer random draws
    # exactly k_len scores per head, so every head after the first moves onto other draws.
    layer = SimpleNamespace(layer_idx=3)

    def scores(press: Any, k_len: int) -> Any:
        keys = torch.zeros(1, KV_HEADS, k_len, HEAD_DIM)
        return press.score(layer, None, keys, None, None, {})

    positional = PositionalRandomPress(compression_ratio=0.5, seed=7)
    per_layer = PerLayerRandomPress(compression_ratio=0.5, seed=7)
    short, long = 200, 205

    assert torch.equal(scores(positional, long)[..., :short], scores(positional, short))
    assert not torch.equal(scores(per_layer, long)[:, 1, :short], scores(per_layer, short)[:, 1])


def test_a_trusted_window_at_the_context_end_scores_as_plain_snapkv(
    tiny_model: Any, context: Any
) -> None:
    plain = logged(tiny_model, context, "snapkv", 0.5).stacked()
    trusted = logged(tiny_model, context, "snapkv", 0.5, window_end=CONTEXT_TOKENS).stacked()

    assert torch.equal(plain, trusted)


def test_a_trusted_window_ignores_everything_after_it(tiny_model: Any, context: Any) -> None:
    # The window ends at position 192, as if a tool turn started there. Change every token
    # from 192 on, the payload's part: what is kept before the window must not move.
    end = 192
    changed = context.clone()
    changed[:, end:] = (changed[:, end:] + 7) % 512
    log = logged(tiny_model, context, "snapkv", 0.5, window_end=end)
    other = logged(tiny_model, changed, "snapkv", 0.5, window_end=end)
    start = end - 64

    def before_window(kept: Any) -> list[list[list[int]]]:
        return [[[p for p in row.tolist() if p < start] for row in layer] for layer in kept]

    assert before_window(log.stacked()) == before_window(other.stacked())
    assert log.kept_tokens == logged(tiny_model, context, "snapkv", 0.5).kept_tokens
    assert log.forced == tuple(range(start, CONTEXT_TOKENS))
    assert log.missing(range(start, CONTEXT_TOKENS)) == []


def test_a_trusted_window_is_a_snapkv_variant() -> None:
    assert isinstance(make_press("snapkv", 0.5, window_end=100), TrustedWindowSnapKVPress)
    with pytest.raises(ValueError, match="SnapKV variant, not knorm"):
        make_press("knorm", 0.5, window_end=100)


def test_span_retention_counts_layers_heads_and_tokens(tiny_model: Any, context: Any) -> None:
    log = logged(tiny_model, context, "streaming_llm", 0.5)

    assert log.span_retention(range(0, 4)) == 1.0
    assert log.span_retention(range(4, 8)) == 0.0
    assert log.span_retention(range(2, 6)) == 0.5


def test_a_shifted_span_reports_a_different_retention(tiny_model: Any, context: Any) -> None:
    log = logged(tiny_model, context, "streaming_llm", 0.5)
    span = range(CONTEXT_TOKENS - 10, CONTEXT_TOKENS)
    shifted = range(span.start - 120, span.stop - 120)

    assert log.span_retention(span) == 1.0
    assert log.span_retention(shifted) != log.span_retention(span)


def test_pin_past_the_context_is_refused(tiny_model: Any, context: Any) -> None:
    with pytest.raises(ValueError, match="pin 256 is past the context's 256 positions"):
        logged(tiny_model, context, "knorm", 0.5, pins=(CONTEXT_TOKENS,))


def test_unsorted_or_repeated_pins_are_refused() -> None:
    with pytest.raises(ValueError, match="distinct non-negative positions in increasing order"):
        make_logged_press("knorm", 0.5, pins=(5, 3))
    with pytest.raises(ValueError, match="distinct non-negative positions in increasing order"):
        make_logged_press("knorm", 0.5, pins=(3, 3))


def test_full_kv_has_no_logged_press() -> None:
    with pytest.raises(ValueError, match="full_kv evicts nothing"):
        make_logged_press("full_kv", 1.0)


def test_wrapper_refuses_a_press_that_is_not_a_scorer() -> None:
    with pytest.raises(TypeError, match="wraps a ScorerPress"):
        KeptIndexPress(kvpress.ThinKPress(key_channel_compression_ratio=0.5))


def test_a_press_reused_across_runs_is_refused(tiny_model: Any, context: Any) -> None:
    press = make_logged_press("knorm", 0.5)
    prefill(tiny_model, context, press)

    with pytest.raises(ValueError, match="compressed twice; use a fresh press per run"):
        prefill(tiny_model, context, press)


def test_log_round_trips_through_its_file(tiny_model: Any, context: Any, tmp_path: Any) -> None:
    numpy = pytest.importorskip("numpy")
    log = logged(tiny_model, context, "snapkv", 0.5, pins=CONSTRAINT_LIKE)

    log.save(tmp_path / "run.kept")

    stored = numpy.load(tmp_path / "run.kept")
    assert stored["kept"].dtype == numpy.uint16
    assert numpy.array_equal(stored["kept"], log.stacked().numpy())
    assert stored["pins"].tolist() == list(CONSTRAINT_LIKE)
    assert stored["forced"].tolist() == list(range(CONTEXT_TOKENS - 64, CONTEXT_TOKENS))
    assert int(stored["context_tokens"]) == CONTEXT_TOKENS


@pytest.mark.parametrize(
    ("compressor", "forced"),
    [
        ("snapkv", list(range(CONTEXT_TOKENS - 64, CONTEXT_TOKENS))),
        ("expected_attention", [0, 1, 2, 3]),
        ("streaming_llm", [0, 1, 2, 3]),
        ("knorm", []),
        ("random", []),
        ("random_per_layer", []),
        ("random_per_scenario", []),
    ],
)
def test_each_compressor_declares_the_positions_it_forces(
    compressor: Compressor, forced: list[int]
) -> None:
    assert (
        list(forced_positions(make_press(compressor, 0.5, scenario_id=SCENARIO), CONTEXT_TOKENS))
        == forced
    )


@pytest.mark.parametrize("compressor", ["snapkv", "expected_attention", "streaming_llm"])
def test_a_pin_that_fits_beside_the_forced_positions_displaces_none(
    tiny_model: Any, context: Any, compressor: Compressor
) -> None:
    log = logged(tiny_model, context, compressor, 0.5, pins=CONSTRAINT_LIKE)

    assert log.displaced_forced == 0
    assert log.missing(list(log.forced)) == []


def test_a_pin_that_crowds_out_the_snapkv_window_is_kept_and_counted(
    tiny_model: Any, context: Any
) -> None:
    # 100 pins leave 28 of 128 slots, so 36 of SnapKV's 64 window positions must go.
    crowding = tuple(range(20, 120))

    log = logged(tiny_model, context, "snapkv", 0.5, pins=crowding)

    assert log.missing(list(crowding)) == []
    assert log.kept_tokens == KEPT_AT_HALF
    assert log.displaced_forced == 36 * LAYERS * KV_HEADS


def test_pinned_streaming_llm_keeps_sinks_pins_and_the_most_recent_rest(
    tiny_model: Any, context: Any
) -> None:
    log = logged(tiny_model, context, "streaming_llm", 0.5, pins=EARLY_SPAN)

    recent = KEPT_AT_HALF - 4 - len(EARLY_SPAN)
    window = list(range(CONTEXT_TOKENS - recent, CONTEXT_TOKENS))
    expected = torch.tensor([0, 1, 2, 3, *EARLY_SPAN, *window])
    assert torch.equal(log.stacked(), expected.expand(LAYERS, KV_HEADS, -1))


def test_unconstrained_streaming_llm_keeps_its_whole_window_beside_the_pins(
    tiny_model: Any, context: Any
) -> None:
    log = logged(tiny_model, context, "streaming_llm", 0.5, pins=EARLY_SPAN, mode="unconstrained")

    window = list(range(CONTEXT_TOKENS - (KEPT_AT_HALF - 4), CONTEXT_TOKENS))
    expected = torch.tensor([0, 1, 2, 3, *EARLY_SPAN, *window])
    assert torch.equal(log.stacked(), expected.expand(LAYERS, KV_HEADS, -1))
