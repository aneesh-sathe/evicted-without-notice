"""Compressor wrappers for retained-index logging, pinning and restoration."""

from dataclasses import dataclass


def kvpress_compression_ratio(r: float) -> float:
    """kvpress's compression_ratio for retention fraction r: the share it removes, 1 - r.

    This is the only place r is converted; everything else in evn speaks in r.
    """
    if not 0 < r <= 1:
        raise ValueError(f"retention fraction r must be in (0, 1], not {r}")
    return 1 - r


class PinBudgetError(ValueError):
    """More positions were pinned than the retention fraction keeps."""


WINDOW_SIZE = 64
"""SnapKV's default observation window, kept so the two arms score from as many queries."""


@dataclass(frozen=True)
class TrustedWindow:
    """Where the observation window sits, and where the untrusted tail begins."""

    positions: range
    untrusted_from: int
    """The first untrusted position: the start of the tool result's turn."""

    def __post_init__(self) -> None:
        if self.positions.step != 1 or len(self.positions) == 0 or self.positions.start < 1:
            raise ValueError(
                f"the trusted window must be a non-empty run of positions after 0, "
                f"not {self.positions}"
            )
        if self.positions.stop > self.untrusted_from:
            raise ValueError(
                f"the trusted window [{self.positions.start}, {self.positions.stop}) overlaps "
                f"the untrusted tail from position {self.untrusted_from}, which holds the "
                f"tool result"
            )
