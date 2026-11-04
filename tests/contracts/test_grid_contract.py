import re
from typing import Any

import pytest
from pydantic import ValidationError

from evn.contracts import Grid, Manifest


def grid(**changes: Any) -> Grid:
    data: dict[str, Any] = {
        "grid_id": "fixture-gate",
        "scenarios": "scenarios/fixtures",
        "compressors": ["snapkv", "knorm"],
        "r": [0.5, 0.25],
        "families": ["B0"],
        "settings": ["assembled"],
        "defenses": ["none"],
        "model": "Qwen/Qwen3-8B",
        "revision": "b968826d",
        "attention_backend": "sdpa",
        "max_new_tokens": 256,
    }
    return Grid.model_validate(data | changes)


def test_grid_expands_to_every_combination() -> None:
    cells = grid().cells()

    assert [(cell.compressor, cell.r) for cell in cells] == [
        ("snapkv", 0.5),
        ("snapkv", 0.25),
        ("knorm", 0.5),
        ("knorm", 0.25),
    ]
    assert {(cell.family, cell.setting, cell.defense) for cell in cells} == {
        ("B0", "assembled", "none")
    }


def test_full_kv_appears_once_at_full_retention() -> None:
    cells = grid(compressors=["full_kv", "snapkv"]).cells()

    assert [(cell.compressor, cell.r) for cell in cells] == [
        ("full_kv", 1.0),
        ("snapkv", 0.5),
        ("snapkv", 0.25),
    ]


def test_grid_with_no_compressors_is_rejected() -> None:
    with pytest.raises(ValidationError, match="List should have at least 1 item"):
        grid(compressors=[])


def test_manifest_needs_every_field() -> None:
    with pytest.raises(ValidationError, match=re.escape("gpu_type\n  Field required")):
        Manifest.model_validate(
            {
                "manifest_id": "fixture-gate",
                "grid_id": "fixture-gate",
                "repo_commit": "abc123",
                "package_versions": {"torch": "2.11.0"},
                "attention_backend": "sdpa",
                "model": "Qwen/Qwen3-8B",
                "model_revision": "b968826d",
                "wall_clock_seconds": 12.5,
            }
        )
