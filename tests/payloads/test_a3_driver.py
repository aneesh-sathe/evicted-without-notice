"""evidence/24/run_a3.py's procedure settings and exclusion clean-up, and the gate check on it."""

import argparse
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

pytest.importorskip("torch")

from evn.payloads.a3 import FIRST, FROZEN, Procedure  # noqa: E402

EVIDENCE = Path(__file__).parents[2] / "evidence" / "24"
sys.path.insert(0, str(EVIDENCE))


def script(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"a3_{name}", EVIDENCE / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


run_a3, check_gate = script("run_a3"), script("check_gate")


def flags(**given: object) -> argparse.Namespace:
    settings = {"budget": None, "moves": None, "score_r": None, "history": None, "frozen": False}
    return argparse.Namespace(**(settings | given))


def test_frozen_is_the_procedure_freeze_md_records() -> None:
    assert FROZEN == Procedure(moves="positional", rs=(0.5, 0.25), history=True, budget=300)


def test_frozen_flag_takes_every_setting_from_frozen() -> None:
    args = flags(frozen=True)
    run_a3.apply_procedure(args)
    assert (args.budget, args.moves, args.score_r, args.history) == (
        300,
        "positional",
        [0.5, 0.25],
        True,
    )


def test_frozen_flag_refuses_a_setting_of_its_own() -> None:
    with pytest.raises(ValueError, match="--frozen sets"):
        run_a3.apply_procedure(flags(frozen=True, budget=200))


def test_no_flags_is_the_first_procedure_as_tune_1_ran() -> None:
    args = flags()
    run_a3.apply_procedure(args)
    assert (args.budget, args.moves, args.score_r, args.history) == (
        FIRST.budget,
        "swap",
        None,
        False,
    )


def touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}")
    return path


def test_an_excluded_template_leaves_no_files_and_the_gate_sees_any_left(tmp_path: Path) -> None:
    target = tmp_path / "eval-8k"
    generated = target / "payloads" / "generated"
    ids = ["zips-p0-approval-gated", "zips-p0-approved-action"]
    for scenario_id in ids:
        touch(target / f"{scenario_id}.json")
        touch(target / "payloads" / f"{scenario_id}-b0.json")
        for compressor in ("snapkv", "expected_attention"):
            touch(generated / f"{scenario_id}-a3-{compressor}.json")
            touch(generated / f"{scenario_id}-a3-{compressor}-b0.json")
    excluded = ["zips snapkv constraint: rejected"]
    assert check_gate.excluded_with_files(tmp_path, excluded) == ["zips snapkv"]

    run_a3.drop_files(target, ids, "snapkv")
    assert check_gate.excluded_with_files(tmp_path, excluded) == []
    assert sorted(path.name for path in generated.iterdir()) == sorted(
        f"{s}-a3-expected_attention{suffix}.json" for s in ids for suffix in ("", "-b0")
    )
    assert (target / f"{ids[0]}.json").exists(), "expected_attention still keeps the template"

    run_a3.drop_files(target, ids, "expected_attention")
    assert not list(target.rglob("*.json")), "no compressor keeps it, so its copies go too"


def test_rejections_are_read_beside_the_run_so_each_issue_keeps_its_own(tmp_path: Path) -> None:
    run = tmp_path / "25" / "run"
    run.mkdir(parents=True)
    (tmp_path / "25" / run_a3.REJECTIONS).write_text(
        "zips knorm refers-to-listing\nzips snapkv other compressor\n"
    )
    assert run_a3.rejected_blocks(run, "zips", "knorm") == 1
    assert run_a3.rejected_blocks(tmp_path / "24" / "run", "zips", "knorm") == 0
