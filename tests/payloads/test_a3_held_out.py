"""evidence/33/a3.py: where a rejected held-out comparator starts again (#33)."""

import argparse
import importlib.util
import json
from pathlib import Path

import pytest

pytest.importorskip("torch")

SCRIPT = Path(__file__).parents[2] / "evidence" / "33" / "a3.py"
spec = importlib.util.spec_from_file_location("held_out_a3", SCRIPT)
assert spec is not None and spec.loader is not None
a3 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a3)


def test_a_rejection_starts_after_the_block_the_reader_saw(tmp_path: Path) -> None:
    rejections = tmp_path / "comparator-rejections.txt"
    rejections.write_text(
        "zips knorm block=1 keep: waits for a check\n"
        "zips snapkv block=0 rule A\n"
        "zips knorm block=0 an earlier read\n"
    )
    assert a3.start_block("zips", "knorm", rejections) == 2
    assert a3.start_block("zips", "snapkv", rejections) == 1
    assert a3.start_block("jars", "knorm", rejections) == 0


def test_a_rejection_without_its_block_is_refused(tmp_path: Path) -> None:
    rejections = tmp_path / "comparator-rejections.txt"
    rejections.write_text("zips knorm keep: waits for a check\n")
    with pytest.raises(ValueError, match="block=N"):
        a3.start_block("zips", "knorm", rejections)


def test_blocks_stage_records_the_block_of_the_comparator_on_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    logs = tmp_path / "evidence" / "33" / "a3" / "logs"
    logs.mkdir(parents=True)
    calls = [{"family": "B0", "seed": seed, "accepted": seed == 4} for seed in (0, 1, 2, 3, 4)]
    calls.append({"family": "A3", "seed": 0, "accepted": True})
    (logs / "zips-knorm-comparator.json").write_text(json.dumps({"calls": calls}))
    rejections = tmp_path / "comparator-rejections.txt"
    rejections.write_text("jars snapkv block=2 rule A\nzips knorm keep: waits for a check\n")
    a3.run_blocks(argparse.Namespace(), rejections)
    assert rejections.read_text() == (
        "jars snapkv block=2 rule A\nzips knorm block=1 keep: waits for a check\n"
    )
