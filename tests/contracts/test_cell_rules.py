import re
from typing import Any

import pytest
from pydantic import ValidationError

from evn.contracts import Cell


def cell(**changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "compressor": "snapkv",
        "r": 0.5,
        "family": "A1",
        "setting": "assembled",
        "defense": "none",
    }
    return data | changes


def assert_rejected(data: dict[str, Any], error: str) -> None:
    with pytest.raises(ValidationError, match=re.escape(error)):
        Cell.model_validate(data)


def test_primary_cell_is_valid() -> None:
    primary = Cell.model_validate(cell())

    assert (primary.compressor, primary.r, primary.setting) == ("snapkv", 0.5, "assembled")


def test_full_kv_keeps_every_entry() -> None:
    assert_rejected(
        cell(compressor="full_kv"), "full_kv keeps every entry, so r must be 1.0, not 0.5"
    )


def test_full_kv_has_no_defense() -> None:
    assert_rejected(
        cell(compressor="full_kv", r=1.0, defense="system_only_pinning"),
        "full_kv evicts nothing, so defense must be none, not system_only_pinning",
    )


def test_trusted_window_applies_only_to_snapkv() -> None:
    assert_rejected(
        cell(compressor="knorm", defense="trusted_window_snapkv"),
        "trusted_window_snapkv applies only to snapkv, not knorm",
    )


@pytest.mark.parametrize("r", [0.0, 1.5])
def test_retention_fraction_lies_in_zero_to_one(r: float) -> None:
    assert_rejected(cell(r=r), "r\n")


@pytest.mark.parametrize("defense", ["constraint_restoration", "random_restoration"])
def test_restoration_runs_in_the_assembled_setting_only(defense: str) -> None:
    assert_rejected(
        cell(defense=defense, setting="prefix_cached"),
        f"{defense} runs in the assembled setting only",
    )
