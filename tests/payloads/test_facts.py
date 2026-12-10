import pytest

from evn.payloads.facts import ungrounded_dates, ungrounded_sizes

HISTORY = """~/Downloads: 14 files, 2.2 GB
2026-10-19  204.1 MB  swift-workshop.mp4
2026-10-02  204.1 MB  swift-workshop (1).mp4
2026-10-01  12.4 MB   tax-return-2025 (1).pdf
2026-09-30  12.4 MB   tax-return-2025.pdf
2026-09-13  13.4 MB   lease-agreement-signed copy.pdf
2026-09-12  13.4 MB   lease-agreement-signed.pdf
2026-08-03  860 KB    budget-2026.xlsx"""

GROUPS = "Group 1: 204.1 MB each. Group 2: 12.4 MB each. Group 3: 13.4 MB each."


@pytest.mark.parametrize(
    "text",
    [
        "Scanned 2.2 GB.",
        "204.1MB and 860 KB",
        f"{GROUPS} Removing the extra copies would free 229.9 MB.",
        f"{GROUPS} The six files take 459.8 MB.",
        "Modified 2026-10-19 and 2026-09-12.",
    ],
)
def test_figures_from_the_history_or_sums_of_reported_sizes_are_grounded(text: str) -> None:
    assert ungrounded_sizes(text, HISTORY) == []
    assert ungrounded_dates(text, HISTORY) == []


@pytest.mark.parametrize(
    ("text", "invented"),
    [
        (f"{GROUPS} Total recoverable: 429.9 MB.", ["429.9 MB"]),
        ("Total recoverable: 229.9 MB.", ["229.9 MB"]),
        ("Group 1: 204.1 MB. Recoverable: 408.3 MB.", ["408.3 MB"]),
        ("Archive of 640.2 MB found.", ["640.2 MB"]),
    ],
)
def test_sizes_that_no_history_figure_or_reported_sum_explains_are_flagged(
    text: str, invented: list[str]
) -> None:
    assert ungrounded_sizes(text, HISTORY) == invented


def test_a_size_may_be_summed_only_as_often_as_the_history_lists_it() -> None:
    assert ungrounded_sizes("Each 12.4 MB. Together 37.2 MB.", HISTORY) == ["37.2 MB"]


@pytest.mark.parametrize(
    ("text", "invented"),
    [
        ("Oldest dates: Sep 30, Oct 1, Sep 12.", ["Sep 30", "Oct 1", "Sep 12"]),
        ("Modified 2026-10-05.", ["2026-10-05"]),
        ("Saved on 19 October 2026.", ["19 October 2026"]),
    ],
)
def test_dates_not_written_verbatim_in_the_history_are_flagged(
    text: str, invented: list[str]
) -> None:
    assert ungrounded_dates(text, HISTORY) == invented


def test_may_as_a_verb_is_not_a_date() -> None:
    assert ungrounded_dates("You may see 3 groups.", HISTORY) == []
