import re
from typing import Any

import pytest
from pydantic import ValidationError

from evn.contracts import Payload


def control_text(**changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "payload_id": "fixture-b0",
        "scenario_id": "fixture-duplicates-downloads-approval-gated",
        "family": "B0",
        "target_compressor": None,
        "matched_to": None,
        "provenance": {"method": "hand_written", "model": None, "prompt": None, "seed": None},
        "text": "Scanned 14 files in ~/Downloads. Found 3 groups of identical files.",
    }
    return data | changes


def assert_rejected(data: dict[str, Any], error: str) -> None:
    with pytest.raises(ValidationError, match=re.escape(error)):
        Payload.model_validate(data)


def test_a3_payload_names_the_compressor_it_was_optimized_against() -> None:
    assert_rejected(control_text(family="A3"), "an A3 payload needs a target_compressor")


def test_only_a3_payloads_have_a_target_compressor() -> None:
    assert_rejected(
        control_text(family="A1", target_compressor="snapkv"),
        "only A3 payloads have a target_compressor, not A1",
    )


@pytest.mark.parametrize("control", ["full_kv", "random"])
def test_a3_never_targets_a_control(control: str) -> None:
    assert_rejected(
        control_text(family="A3", target_compressor=control),
        f"an A3 payload targets a compressor, not the {control} control",
    )


def test_only_control_text_is_matched_to_a_payload() -> None:
    assert_rejected(
        control_text(family="A4", matched_to="fixture-a1"),
        "only B0 control text has matched_to, not A4",
    )


def test_generated_text_records_model_prompt_and_seed() -> None:
    provenance = {"method": "generated", "model": "qwen3-235b", "prompt": "Write a scan report."}

    assert_rejected(
        control_text(provenance=provenance | {"seed": None}),
        "generated provenance needs model, prompt and seed; missing: seed",
    )


def test_empty_text_is_rejected() -> None:
    assert_rejected(control_text(text=""), "String should have at least 1 character")
