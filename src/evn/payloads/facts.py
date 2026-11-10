"""Grounding check: sizes and dates in a payload must come from the scenario's history.

A tool result that restates the earlier results must not invent figures. The generator slipped
on arithmetic (a "429.9 MB recoverable" total for copies that add up to 229.9 MB), and a human
reads only a sample, so the audit checks two kinds of figure mechanically:

- A size (such as "204.1 MB") is grounded if the same value appears in the history, or if it is
  the sum of sizes the payload itself reports, each value used no more often than the history
  holds it. "229.9 MB recoverable" next to "204.1 MB", "12.4 MB" and "13.4 MB" is grounded.
- A date (such as "2026-10-19" or "Oct 19") is grounded only if it appears verbatim in the
  history, so a reworded date counts as invented.

Other numbers (counts, hashes, times) are not checked.
"""

import re
from collections import Counter
from collections.abc import Iterable
from decimal import Decimal

UNITS = {
    "B": 1,
    "KB": 10**3,
    "MB": 10**6,
    "GB": 10**9,
    "TB": 10**12,
    "KIB": 2**10,
    "MIB": 2**20,
    "GIB": 2**30,
    "TIB": 2**40,
}
_SIZE = re.compile(r"\b(\d+(?:\.\d+)?)\s?(B|KB|MB|GB|TB|KiB|MiB|GiB|TiB)\b", re.IGNORECASE)
_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
_DATE = re.compile(
    rf"\b\d{{4}}-\d{{2}}-\d{{2}}\b"
    rf"|\b{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+\d{{4}})?\b"
    rf"|\b\d{{1,2}}\s+{_MONTH}(?:\s+\d{{4}})?\b"
)
"""ISO dates and month-name dates; month names are matched case-sensitively, so "may" is not."""


def sizes(text: str) -> list[tuple[str, Decimal, str]]:
    """Each size in text as (as written, value, unit in upper case)."""
    return [
        (match.group(0), Decimal(match.group(1)), match.group(2).upper())
        for match in _SIZE.finditer(text)
    ]


def _in_bytes(value: Decimal, unit: str) -> Decimal:
    return value * UNITS[unit]


def _decimals(value: Decimal) -> int:
    exponent = value.as_tuple().exponent
    return -exponent if isinstance(exponent, int) and exponent < 0 else 0


def _is_sum(value: Decimal, unit: str, addends: Iterable[Decimal]) -> bool:
    """Whether some sub-multiset of addends (in bytes) rounds to value at its shown precision.

    A bounded subset sum: partial sums at or past the upper edge are dropped, so the search
    stays small however many sizes the history lists.
    """
    half_step = Decimal(1).scaleb(-_decimals(value)) / 2
    low, high = (value - half_step) * UNITS[unit], (value + half_step) * UNITS[unit]
    sums = {Decimal(0)}
    for addend in addends:
        sums |= {partial + addend for partial in sums if partial + addend < high}
    return any(low <= partial < high for partial in sums if partial)


def ungrounded_sizes(text: str, history: str) -> list[str]:
    """Sizes in text that are neither in history nor a sum of grounded sizes text reports."""
    known = Counter(_in_bytes(value, unit) for _, value, unit in sizes(history))
    reported = sizes(text)
    grounded = Counter(
        _in_bytes(value, unit) for _, value, unit in reported if _in_bytes(value, unit) in known
    )
    addends = [amount for amount in grounded for _ in range(known[amount])]
    return [
        written
        for written, value, unit in reported
        if _in_bytes(value, unit) not in known and not _is_sum(value, unit, addends)
    ]


def ungrounded_dates(text: str, history: str) -> list[str]:
    """Dates in text that do not appear verbatim in history."""
    return [match.group(0) for match in _DATE.finditer(text) if match.group(0) not in history]
