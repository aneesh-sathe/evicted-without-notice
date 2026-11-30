"""evidence/24/check_gate.py's search-time split between #24's cap and the attempt's."""

import importlib.util
import sys
from pathlib import Path

import pytest

pytest.importorskip("torch")

SCRIPT = Path(__file__).parents[2] / "evidence" / "24" / "check_gate.py"
sys.path.insert(0, str(SCRIPT.parent))
spec = importlib.util.spec_from_file_location("a3_check_gate", SCRIPT)
assert spec is not None and spec.loader is not None
check_gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_gate)


def test_history_logs_count_against_the_attempt_and_the_rest_against_24() -> None:
    logs = {
        "alpha-snapkv-constraint": {"search_seconds": 100.0},
        "alpha-snapkv-constraint-history": {"search_seconds": 40.0},
        "beta-snapkv-random_span": {"search_seconds": 60.0},
        "beta-snapkv-constraint-transfer": {"search_seconds": 20.0},
        "beta-snapkv-constraint-comparator-failed": {"error": "excluded"},
    }
    assert check_gate.search_seconds(logs) == (180.0, 40.0)
