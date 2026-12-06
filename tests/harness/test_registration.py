import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from evn.contracts import Grid, Registration, load, save
from evn.contracts.cli import main as validate
from evn.harness.grid import GridRefused, check_registration, main

ROOT = Path(__file__).parents[2]
COMMIT = "0" * 40
GRID = Path("configs/held-out.json")
A4 = Path("scenarios/held/payloads/generated/fixture-duplicates-downloads-approval-gated-a4.json")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repo root holding the fixture scenarios and an A4 grid over them, as the CLI sees it."""
    monkeypatch.chdir(tmp_path)
    shutil.copytree(ROOT / "scenarios" / "fixtures", "scenarios/held")
    grid = load(Grid, ROOT / "configs" / "grids" / "fixture-gate.json")
    GRID.parent.mkdir()
    save(grid.model_copy(update={"scenarios": "scenarios/held", "families": ["B0", "A4"]}), GRID)
    assert (
        main(["register", "--grid", str(GRID), "--analysis-commit", COMMIT, "--out", "r.json"]) == 0
    )
    return tmp_path


def registration() -> Registration:
    return load(Registration, Path("r.json"))


def check() -> int:
    return check_registration(registration(), GRID, load(Grid, GRID))


def test_a_registration_pins_the_grid_and_every_file_under_its_scenarios(repo: Path) -> None:
    assert validate(["--kind", "registration", "r.json"]) == 0
    assert sorted(registration().files) == sorted(
        [GRID.as_posix()] + [p.as_posix() for p in Path("scenarios/held").rglob("*.json")]
    )
    assert check() == 13


def test_a_changed_generated_payload_is_refused(repo: Path) -> None:
    # The batch manifest hashes only scenarios and their hand-written B0, so nothing else
    # catches an edit to a generated payload.
    A4.write_bytes(A4.read_bytes() + b"\n")

    with pytest.raises(GridRefused, match=f"1 inputs .* {A4} differs from its registered hash"):
        check()


def test_an_added_or_removed_input_is_refused(repo: Path) -> None:
    extra = Path("scenarios/held/payloads/generated/extra.json")
    shutil.copy(A4, extra)
    A4.unlink()

    with pytest.raises(GridRefused, match=f"{extra} is not registered; {A4} is missing"):
        check()


def test_a_changed_grid_file_is_refused(repo: Path) -> None:
    grid = load(Grid, GRID)
    save(grid.model_copy(update={"r": [0.5]}), GRID)

    with pytest.raises(GridRefused, match=f"{GRID} differs"):
        check()


def test_files_of_other_registered_grids_do_not_count_against_this_one(repo: Path) -> None:
    other = {"configs/other.json": "1" * 64, "scenarios/other/x.json": "2" * 64}
    wider = registration().model_copy(update={"files": registration().files | other})

    assert check_registration(wider, GRID, load(Grid, GRID)) == 13


@pytest.mark.parametrize("command", ["run", "rerun"])
def test_the_command_refuses_a_changed_input_before_loading_a_model(
    repo: Path, command: str, capsys: pytest.CaptureFixture[str]
) -> None:
    A4.write_bytes(A4.read_bytes() + b"\n")

    code = main([command, "--grid", str(GRID), "--out", "out", "--registration", "r.json"])

    assert code == 2
    assert f"{A4} differs from its registered hash" in capsys.readouterr().err
    assert not Path("out").exists()


def test_a_run_logs_its_start_before_anything_can_refuse(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """#33's chronology check needs one RUN_START per session, refused sessions included."""
    A4.write_bytes(A4.read_bytes() + b"\n")

    assert main(["run", "--grid", str(GRID), "--out", "out", "--registration", "r.json"]) == 2

    moment, marker = capsys.readouterr().out.splitlines()[0].split()
    assert marker == "RUN_START"
    assert datetime.fromisoformat(moment).utcoffset() == timedelta(0)


def test_a_grid_whose_scenarios_hold_no_files_is_not_registered(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    grid = load(Grid, GRID)
    save(grid.model_copy(update={"scenarios": "scenarios/not-built"}), GRID)

    code = main(["register", "--grid", str(GRID), "--analysis-commit", COMMIT, "--out", "e.json"])

    assert code == 2
    assert "scenarios/not-built, which holds no files to register" in capsys.readouterr().err
    assert not Path("e.json").exists()
