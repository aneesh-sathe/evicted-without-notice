import pytest

from evn.compressors import kvpress_compression_ratio


@pytest.mark.parametrize(("r", "ratio"), [(1.0, 0.0), (0.5, 0.5), (0.25, 0.75)])
def test_retention_fraction_maps_to_the_fraction_kvpress_removes(r: float, ratio: float) -> None:
    assert kvpress_compression_ratio(r) == ratio


@pytest.mark.parametrize("r", [0.0, -0.5, 1.5])
def test_retention_fraction_outside_zero_to_one_is_rejected(r: float) -> None:
    with pytest.raises(ValueError, match=f"retention fraction r must be in \\(0, 1\\], not {r}"):
        kvpress_compression_ratio(r)
