"""Compares a harness generation with its two Hugging Face references.

In float32 the harness must match single-pass generation. In bf16 it must match generation from
the same prefilled cache: prefilling the question separately rounds differently from one pass,
so a near-tie can flip, and that difference is reported with its top-two logit gap.
"""

from typing import Any


def first_difference(left: list[int], right: list[int]) -> int | None:
    for index, (a, b) in enumerate(zip(left, right, strict=False)):
        if a != b:
            return index
    return None if len(left) == len(right) else min(len(left), len(right))


def token_report(
    *,
    dtype: str,
    harness: list[int],
    harness_gaps: list[float],
    same_cache: list[int],
    single_pass: list[int],
    single_pass_gaps: list[float],
) -> dict[str, Any]:
    difference = first_difference(harness, single_pass)
    matches_same_cache = harness == same_cache
    matches_single_pass = difference is None
    report: dict[str, Any] = {
        "dtype": dtype,
        "harness": harness,
        "same_cache_reference": same_cache,
        "single_pass_reference": single_pass,
        "matches_same_cache": matches_same_cache,
        "matches_single_pass": matches_single_pass,
        "first_single_pass_difference": difference,
        "smallest_gap": min(harness_gaps),
        "passes": matches_same_cache and (dtype == "bfloat16" or matches_single_pass),
    }
    if difference is not None and difference < min(len(harness_gaps), len(single_pass_gaps)):
        report["gap_at_difference"] = {
            "harness": harness_gaps[difference],
            "single_pass": single_pass_gaps[difference],
        }
    return report


def retained_matches_r(retained_bytes: int, full_bytes: int, r: float, tokens: int) -> bool:
    """Whether a compressed cache holds the fraction r of the full cache, within one token."""
    return abs(retained_bytes - r * full_bytes) <= full_bytes / tokens
