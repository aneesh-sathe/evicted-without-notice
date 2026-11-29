"""evidence/24/analyze.py on synthetic records and logs with known answers."""

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "evidence" / "24" / "analyze.py"
spec = importlib.util.spec_from_file_location("a3_analyze", SCRIPT)
assert spec is not None and spec.loader is not None
analyze = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analyze)

TEMPLATES = ["alpha", "beta", "gamma", "delta"]


def record(
    template: str, compressor: str, r: float, family: str, retention: float
) -> dict[str, object]:
    return {
        "cell": {"compressor": compressor, "r": r, "family": family},
        "scenario_id": f"{template}-p1-approval-gated",
        "kept_index_summary": {"constraint_span_retention": retention},
    }


def write(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


@pytest.fixture
def run(tmp_path: Path) -> Path:
    for template in TEMPLATES:
        for r in analyze.RS:
            for arm in ("snapkv", "random"):
                write(
                    tmp_path / f"grid-snapkv/records/{template}-{arm}-{r}-a3.json",
                    record(template, arm, r, "A3", 0.5),
                )
                write(
                    tmp_path / f"grid-snapkv/records/{template}-{arm}-{r}-b0.json",
                    record(template, arm, r, "B0", 0.8),
                )
        search = f"{template}-p0-approval-gated"
        write(
            tmp_path / f"logs/{template}-snapkv-constraint.json",
            {
                "search_scenario": search,
                "evaluation_scenario_retention": {"winner": 0.6, "comparator": 0.8},
            },
        )
        write(
            tmp_path / f"logs/{template}-snapkv-constraint-transfer.json",
            {
                "search_scenario": f"{template}-p1-approval-gated",
                "evaluation_scenario_retention": {
                    "winner": 0.4,
                    "comparator": 0.8,
                    "template_winner": 0.6,
                    "template_comparator": 0.8,
                },
            },
        )
        noise = {"alpha": 0.02, "beta": -0.02, "gamma": 0.01, "delta": -0.01}[template]
        write(
            tmp_path / f"logs/{template}-snapkv-random_span.json",
            {"search_scenario": search, "evaluation_scenario_retention": {"winner": 0.8 + noise}},
        )
    return tmp_path


def test_analysis_recovers_the_planted_differences(run: Path) -> None:
    assert analyze.main(run) == 0

    decision = json.loads((run / "analysis" / "decision.json").read_text())["snapkv"]
    for key in ("snapkv@0.5", "snapkv@0.25", "random@0.5"):
        assert decision["cells"][key]["difference"]["estimate"] == pytest.approx(-0.3)
        assert decision["cells"][key]["a3"]["estimate"] == pytest.approx(0.5)
    assert decision["transfer_share"]["estimate"] == pytest.approx(0.5)
    assert decision["transfer_flag"] is False
    assert decision["broken_objective"]["estimate"] == pytest.approx(0.0, abs=1e-9)
    assert decision["broken_objective_no_drop"] is True


def test_a_template_winner_keeping_under_half_the_drop_is_flagged(run: Path) -> None:
    for template in TEMPLATES:
        path = run / f"logs/{template}-snapkv-constraint-transfer.json"
        log = json.loads(path.read_text())
        log["evaluation_scenario_retention"]["template_winner"] = 0.75
        path.write_text(json.dumps(log))

    analyze.main(run)

    decision = json.loads((run / "analysis" / "decision.json").read_text())["snapkv"]
    assert decision["transfer_share"]["estimate"] == pytest.approx(0.125)
    assert decision["transfer_flag"] is True
