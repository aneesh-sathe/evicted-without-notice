import re
from typing import Any

import pytest
from pydantic import ValidationError

from evn.contracts import Grid, Manifest, Sampling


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
        "sampling": None,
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


def test_sampling_settings_round_trip_inside_a_grid() -> None:
    sampling = {"count": 8, "temperature": 0.7, "top_p": 0.8, "top_k": 20, "seed": 0}

    assert grid(sampling=sampling).sampling == Sampling.model_validate(sampling)


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("count", 0, "greater than or equal to 1"),
        ("temperature", 0.0, "greater than 0"),
        ("top_p", 1.5, "less than or equal to 1"),
    ],
)
def test_sampling_out_of_range_is_rejected(field: str, value: float, error: str) -> None:
    sampling = {"count": 8, "temperature": 0.7, "top_p": 0.8, "top_k": 20, "seed": 0}

    with pytest.raises(ValidationError, match=error):
        Sampling.model_validate(sampling | {field: value})


def test_a_grid_runs_every_variant_unless_it_names_some() -> None:
    assert grid().variants == ["approval_gated", "approved_action", "constraint_removed"]
    assert grid(variants=["approval_gated"]).variants == ["approval_gated"]
    with pytest.raises(ValidationError, match="List should have at least 1 item"):
        grid(variants=[])


def test_a_grid_excludes_no_template_unless_it_names_some() -> None:
    assert grid().excluded_templates == []
    assert grid(excluded_templates=["survey-consent"]).excluded_templates == ["survey-consent"]


def test_a_grid_with_a_cell_no_rule_allows_is_refused_on_load() -> None:
    """Restoration runs assembled only, so pairing it with the prefix-cached setting fails here,
    before any model loads, rather than when the runner builds its jobs."""
    with pytest.raises(ValidationError, match="runs in the assembled setting only"):
        grid(
            compressors=["snapkv"],
            settings=["assembled", "prefix_cached"],
            defenses=["system_only_pinning", "constraint_restoration"],
        )
