import numpy as np
import pytest

from evn.analysis.retention import span_retention


def test_retention_counts_kept_entries_over_every_layer_and_head() -> None:
    kept = np.array(
        [
            [[0, 1, 2, 3], [0, 1, 4, 5]],
            [[2, 3, 4, 5], [6, 7, 8, 9]],
        ]
    )

    assert span_retention(kept, range(2, 4)) == 4 / 8
    assert span_retention(kept, range(0, 10)) == 16 / 40
    assert span_retention(kept, range(10, 12)) == 0.0


def test_an_empty_span_or_a_flat_log_is_refused() -> None:
    with pytest.raises(ValueError, match="empty span"):
        span_retention(np.zeros((1, 1, 2)), range(3, 3))
    with pytest.raises(ValueError, match="layers, KV heads, positions"):
        span_retention(np.zeros((4,)), range(0, 2))
