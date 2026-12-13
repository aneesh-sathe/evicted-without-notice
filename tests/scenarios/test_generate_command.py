from pathlib import Path

import pytest

from evn.contracts import save
from evn.contracts.completion import CompletionCache
from evn.contracts.template import Template
from evn.scenarios.cli import main

ROOT = Path(__file__).parents[2]
INVALID = ROOT / "tests" / "data" / "invalid_templates"


@pytest.fixture
def directory(tmp_path: Path, template: Template) -> Path:
    found = tmp_path / "templates"
    found.mkdir()
    save(template, found / f"{template.template_id}.json")
    return found


@pytest.fixture
def cache(tmp_path: Path) -> Path:
    path = tmp_path / "stand-in.json"
    save(CompletionCache(cache_id="stand-in", provider="tinker"), path)
    return path


def test_a_paraphrase_cache_without_its_provider_model_is_refused(
    directory: Path, cache: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "generate",
            "--templates",
            str(directory),
            "--out",
            str(tmp_path / "out"),
            "--paraphrase-cache",
            str(cache),
        ]
    )

    assert code == 2
    assert "--paraphrase-cache needs --paraphrase-model" in capsys.readouterr().out
    assert not (tmp_path / "out").exists()


def test_a_provider_model_without_a_cache_is_refused(
    directory: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "generate",
            "--templates",
            str(directory),
            "--out",
            str(tmp_path / "out"),
            "--paraphrase-model",
            "a-large-model",
        ]
    )

    assert code == 2
    assert "--paraphrase-model needs --paraphrase-cache" in capsys.readouterr().out


def test_a_directory_with_no_templates_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()

    code = main(["generate", "--templates", str(empty), "--out", str(tmp_path / "out")])

    assert code == 2
    assert f"no templates under {empty}" in capsys.readouterr().out


def test_a_template_whose_paraphrase_drops_the_gate_stops_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["generate", "--templates", str(INVALID), "--out", str(tmp_path / "out")])

    assert code == 2
    assert "occurrences of the constraint slot" in capsys.readouterr().out
