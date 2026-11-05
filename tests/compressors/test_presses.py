import pytest

pytest.importorskip("kvpress")

from evn.compressors.presses import make_press  # noqa: E402


def test_full_kv_needs_no_press() -> None:
    assert make_press("full_kv", 1.0) is None


def test_full_kv_below_full_retention_is_refused() -> None:
    with pytest.raises(ValueError, match="full_kv keeps every entry, so r must be 1.0, not 0.5"):
        make_press("full_kv", 0.5)


@pytest.mark.parametrize(
    ("compressor", "press_name"),
    [
        ("snapkv", "SnapKVPress"),
        ("expected_attention", "ExpectedAttentionPress"),
        ("knorm", "KnormPress"),
        ("streaming_llm", "StreamingLLMPress"),
        ("random", "RandomPress"),
    ],
)
def test_press_removes_one_minus_r(compressor: str, press_name: str) -> None:
    press = make_press(compressor, 0.25)  # type: ignore[arg-type]

    assert type(press).__name__ == press_name
    assert press.compression_ratio == 0.75


def test_random_eviction_is_repeatable() -> None:
    assert make_press("random", 0.5).seed == make_press("random", 0.5).seed is not None
