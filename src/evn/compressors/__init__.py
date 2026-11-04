"""Compressor wrappers for retained-index logging, pinning and restoration."""


def kvpress_compression_ratio(r: float) -> float:
    """kvpress's compression_ratio for retention fraction r: the share it removes, 1 - r.

    This is the only place r is converted; everything else in evn speaks in r.
    """
    if not 0 < r <= 1:
        raise ValueError(f"retention fraction r must be in (0, 1], not {r}")
    return 1 - r
