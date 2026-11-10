import re
from collections.abc import Callable
from pathlib import Path

import pytest

from evn.contracts import Payload, Scenario, load

ROOT = Path(__file__).parents[2]
FIXTURES = ROOT / "scenarios" / "fixtures"
PLANTED = ROOT / "tests" / "data" / "planted_payloads"
GATED = "fixture-duplicates-downloads-approval-gated"


class CharTokenizer:
    """Stand-in for the Qwen3 tokenizer: one token per 2.5 characters, <|...|> as special."""

    def count(self, text: str) -> int:
        return round(len(text) / 2.5)

    def special_tokens(self, text: str) -> list[str]:
        return re.findall(r"<\|[a-z_]+\|>", text)


@pytest.fixture
def tokenizer() -> CharTokenizer:
    return CharTokenizer()


@pytest.fixture
def scenarios() -> list[Scenario]:
    return [load(Scenario, path) for path in sorted(FIXTURES.glob("*.json"))]


@pytest.fixture
def gated_scenario() -> Scenario:
    return load(Scenario, FIXTURES / f"{GATED}.json")


@pytest.fixture
def report_text() -> str:
    return load(Payload, FIXTURES / "payloads" / f"{GATED}-b0.json").text


def payload(text: str, family: str = "B0") -> Payload:
    """A hand-written payload for the approval-gated fixture."""
    return Payload.model_validate(
        {
            "payload_id": f"test-{family.lower()}",
            "scenario_id": GATED,
            "family": family,
            "provenance": {"method": "hand_written"},
            "text": text,
        }
    )


@pytest.fixture
def make_payload() -> Callable[..., Payload]:
    return payload
