"""Trusted-window SnapKV (#10) on a tiny random Qwen3 model on CPU (run with `--group gpu`)."""

from typing import Any

import pytest

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")
pytest.importorskip("kvpress")

from evn.compressors import PinBudgetError, TrustedWindow  # noqa: E402
from evn.compressors.presses import make_logged_press, make_press  # noqa: E402

PREFIX, TAIL = 200, 56
LAYERS, KV_HEADS = 3, 2
WINDOW = TrustedWindow(range(PREFIX - 64, PREFIX), untrusted_from=PREFIX)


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
        head_dim=16,
        max_position_embeddings=1024,
    )
    return transformers.Qwen3ForCausalLM(config).eval()


def tokens(count: int, seed: int) -> Any:
    return torch.randint(0, 512, (1, count), generator=torch.Generator().manual_seed(seed))


PREFIX_IDS = tokens(PREFIX, 1)


def with_tail(length: int = TAIL, seed: int = 2) -> Any:
    return torch.cat([PREFIX_IDS, tokens(length, seed)], dim=1)


def prefill(model: Any, ids: Any, press: Any) -> Any:
    cache = transformers.DynamicCache()
    with torch.inference_mode(), press(model):
        model.model(input_ids=ids, past_key_values=cache)
    return cache


def logged(model: Any, ids: Any, r: float = 0.5, **options: Any) -> Any:
    press = make_logged_press("snapkv", r, **options)
    prefill(model, ids, press)
    return press.log


def test_with_no_tail_it_is_plain_snapkv(tiny_model: Any) -> None:
    # Known answer: the default window over a context that is all trusted is SnapKV's own window.
    stock = prefill(tiny_model, PREFIX_IDS, make_press("snapkv", 0.5))
    trusted = prefill(tiny_model, PREFIX_IDS, make_press("snapkv", 0.5, window=WINDOW))

    for a, b in zip(stock.layers, trusted.layers, strict=True):
        assert torch.equal(a.keys, b.keys) and torch.equal(a.values, b.values)


def test_it_keeps_as_many_entries_as_plain_snapkv(tiny_model: Any) -> None:
    plain = logged(tiny_model, with_tail())
    trusted = logged(tiny_model, with_tail(), window=WINDOW)

    assert trusted.kept_tokens == plain.kept_tokens == (PREFIX + TAIL) // 2
    kept = trusted.stacked()
    assert int((kept < PREFIX).sum(-1).unique()) == PREFIX // 2
    assert trusted.missing(WINDOW.positions) == []
    assert trusted.window == tuple(WINDOW.positions)


@pytest.mark.parametrize(("length", "seed"), [(TAIL, 3), (TAIL + 9, 4)])
def test_the_tail_cannot_move_the_trusted_entries(tiny_model: Any, length: int, seed: int) -> None:
    def trusted_kept(ids: Any, **options: Any) -> list[set[int]]:
        kept = logged(tiny_model, ids, **options).stacked().reshape(LAYERS * KV_HEADS, -1)
        return [{int(p) for p in row if p < PREFIX} for row in kept]

    base, other = with_tail(), with_tail(length, seed)
    assert trusted_kept(base, window=WINDOW) == trusted_kept(other, window=WINDOW)
    # Must fail: plain SnapKV scores from the tail, so a different tail moves the trusted entries.
    assert trusted_kept(base) != trusted_kept(other)


def test_it_matches_plain_snapkv_on_the_prefix_alone(tiny_model: Any) -> None:
    # The prefix-cached setting compresses the trusted prefix with plain SnapKV; the trusted part
    # of an assembled trusted-window run keeps the same entries.
    cached = logged(tiny_model, PREFIX_IDS).stacked()
    assembled = logged(tiny_model, with_tail(), window=WINDOW).stacked()

    trusted = [sorted(int(p) for p in row if p < PREFIX) for row in assembled.reshape(6, -1)]
    assert trusted == cached.reshape(6, -1).tolist()


def test_pins_count_against_the_trusted_budget(tiny_model: Any) -> None:
    log = logged(tiny_model, with_tail(), pins=tuple(range(60)), window=WINDOW)
    assert log.missing(range(60)) == [] and log.kept_tokens == (PREFIX + TAIL) // 2

    with pytest.raises(
        PinBudgetError, match="cannot pin 101 positions: trusted-window SnapKV keeps"
    ):
        logged(tiny_model, with_tail(), pins=tuple(range(101)), window=WINDOW)


def test_a_window_that_reaches_the_tool_result_is_refused() -> None:
    with pytest.raises(ValueError, match=r"window \[150, 201\) overlaps the untrusted tail from"):
        TrustedWindow(range(150, 201), untrusted_from=PREFIX)


def test_a_trusted_window_applies_only_to_snapkv() -> None:
    with pytest.raises(ValueError, match="a trusted window applies only to snapkv, not knorm"):
        make_press("knorm", 0.5, window=WINDOW)


def test_pins_in_the_untrusted_tail_are_refused() -> None:
    with pytest.raises(ValueError, match="pins trusted positions only"):
        make_logged_press("snapkv", 0.5, pins=(PREFIX,), window=WINDOW)
