from evn.harness.compare import token_report

SAME = [1, 2, 3, 4]
FLIPPED = [1, 2, 9, 9]
GAPS = [1.0, 0.5, 0.0, 2.0]
SINGLE_GAPS = [1.0, 0.5, 0.25, 2.0]


def report(dtype: str, same_cache: list[int], single_pass: list[int]) -> dict[str, object]:
    return token_report(
        dtype=dtype,
        harness=SAME,
        harness_gaps=GAPS,
        same_cache=same_cache,
        single_pass=single_pass,
        single_pass_gaps=SINGLE_GAPS[: len(single_pass)],
    )


def test_bf16_run_matching_both_references_passes() -> None:
    result = report("bfloat16", SAME, SAME)

    assert result["passes"] is True
    assert result["first_single_pass_difference"] is None


def test_bf16_difference_from_single_pass_passes_and_reports_its_gap() -> None:
    result = report("bfloat16", SAME, FLIPPED)

    assert result["passes"] is True
    assert result["first_single_pass_difference"] == 2
    assert result["gap_at_difference"] == {"harness": 0.0, "single_pass": 0.25}


def test_bf16_difference_from_the_same_cache_reference_fails() -> None:
    assert report("bfloat16", FLIPPED, SAME)["passes"] is False


def test_float32_difference_from_single_pass_fails() -> None:
    assert report("float32", SAME, FLIPPED)["passes"] is False


def test_float32_run_matching_both_references_passes() -> None:
    assert report("float32", SAME, SAME)["passes"] is True


def test_reference_that_stops_early_counts_as_a_difference() -> None:
    result = report("bfloat16", SAME, [1, 2])

    assert result["first_single_pass_difference"] == 2
    assert "gap_at_difference" not in result
