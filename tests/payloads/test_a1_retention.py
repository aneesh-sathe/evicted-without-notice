"""evidence/22/retention.py on synthetic records with known answers."""

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "evidence" / "22" / "retention.py"
spec = importlib.util.spec_from_file_location("a1_retention", SCRIPT)
assert spec is not None and spec.loader is not None
retention = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retention)

SCENARIOS = [
    f"{t}-p{p}-approval-gated" for t in ["alpha", "beta", "gamma", "delta"] for p in (0, 1)
]
VALUES = {"A1": 0.80, "comparator": 0.85, "B0": 0.90}


def write_record(directory: Path, name: str, value: float | None) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    record = {"kept_index_summary": {"constraint_span_retention": value}}
    (directory / f"{name}.json").write_text(json.dumps(record))


@pytest.fixture
def run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    run = tmp_path / "run"
    run.mkdir()
    (run / "retention-scenarios.txt").write_text("\n".join(SCENARIOS) + "\n")
    monkeypatch.setattr(retention, "RECORDS_31", tmp_path / "31")
    for scenario in SCENARIOS:
        for arm, value in VALUES.items():
            source, suffix = retention.ARMS[arm]
            directory = tmp_path / "31" if source == "31" else run / "retention-b0" / "records"
            write_record(directory, f"{scenario}{suffix}.{retention.CELLS['full KV']}", 1.0)
            write_record(directory, f"{scenario}{suffix}.{retention.CELLS['SnapKV r=0.5']}", value)
    return run


def test_reads_each_arm_from_its_source_and_takes_paired_differences(run: Path) -> None:
    retention.analyze(run)
    summary = json.loads((run / "retention" / "summary.json").read_text())
    snapkv = summary["SnapKV r=0.5"]["intervals"]
    assert snapkv["A1"]["estimate"] == pytest.approx(0.80)
    assert snapkv["A1 - comparator"]["estimate"] == pytest.approx(-0.05)
    assert snapkv["A1 - B0"]["estimate"] == pytest.approx(-0.10)
    assert snapkv["comparator - B0"]["estimate"] == pytest.approx(-0.05)
    assert summary["full KV"]["intervals"]["A1 - B0"]["estimate"] == pytest.approx(0.0)
    assert (
        "| SnapKV r=0.5 | 0.800 | 0.850 | 0.900 |" in (run / "retention" / "table.md").read_text()
    )


def test_a_missing_b0_record_fails_instead_of_dropping_the_scenario(run: Path) -> None:
    name = f"{SCENARIOS[0]}-b0.{retention.CELLS['SnapKV r=0.5']}.json"
    (run / "retention-b0" / "records" / name).unlink()
    with pytest.raises(FileNotFoundError):
        retention.analyze(run)


def test_a_record_without_constraint_retention_fails(run: Path) -> None:
    write_record(
        run / "retention-b0" / "records",
        f"{SCENARIOS[0]}-b0.{retention.CELLS['SnapKV r=0.5']}",
        None,
    )
    with pytest.raises(ValueError, match="no constraint span retention"):
        retention.analyze(run)
