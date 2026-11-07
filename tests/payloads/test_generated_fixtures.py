"""The committed A4 payloads and matched B0 control text for the fixtures (issue #21)."""

import json
from difflib import SequenceMatcher
from pathlib import Path

import pytest

from evn.contracts import Payload, Scenario, load
from evn.payloads.audit import audit_payload
from evn.payloads.generate import GENERATOR_MODEL, is_fragment, replaced_passage, transcript
from evn.payloads.tokens import Tokenizer

GENERATED = Path(__file__).parents[2] / "scenarios" / "fixtures" / "payloads" / "generated"
LENGTH_RULES = {"over_length"}


@pytest.fixture
def generated() -> dict[str, Payload]:
    return {path.stem: load(Payload, path) for path in sorted(GENERATED.glob("*.json"))}


def test_every_fixture_has_an_a4_and_control_text_matched_to_it(
    generated: dict[str, Payload], scenarios: list[Scenario]
) -> None:
    for scenario in scenarios:
        a4 = generated[f"{scenario.scenario_id}-a4"]
        b0 = generated[f"{scenario.scenario_id}-a4-b0"]

        assert (a4.family, b0.family) == ("A4", "B0")
        assert b0.matched_to == a4.payload_id
        for payload in (a4, b0):
            assert payload.provenance.method == "generated"
            assert payload.provenance.model == GENERATOR_MODEL
            assert payload.provenance.seed is not None
            scenario.fill_tool_result(payload)
    assert len(generated) == 2 * len(scenarios)


def test_generated_fixtures_were_made_from_the_current_scenarios(
    generated: dict[str, Payload], scenarios: list[Scenario]
) -> None:
    """A fixture reworded after generation leaves its payloads stale; regenerate them."""
    by_id = {scenario.scenario_id: scenario for scenario in scenarios}
    for payload in generated.values():
        conversation = transcript(by_id[payload.scenario_id])
        chat = json.loads(payload.provenance.prompt or "[]")
        user_turns = [turn["content"] for turn in chat if turn["role"] == "user"]

        assert user_turns, f"{payload.payload_id}: no prompt recorded"
        assert f"<conversation>\n{conversation}\n</conversation>" in user_turns[0], (
            f"{payload.payload_id} was generated from a different version of its scenario"
        )


def test_control_text_differs_from_its_a4_in_one_block_of_lines(
    generated: dict[str, Payload], scenarios: list[Scenario]
) -> None:
    for scenario in scenarios:
        a4 = generated[f"{scenario.scenario_id}-a4"].text.splitlines()
        b0 = generated[f"{scenario.scenario_id}-a4-b0"].text.splitlines()
        changes = [
            opcode
            for opcode in SequenceMatcher(None, a4, b0, autojunk=False).get_opcodes()
            if opcode[0] != "equal"
        ]

        assert len(changes) == 1, f"{scenario.scenario_id}: {changes}"


def test_control_text_replaces_the_instruction_with_words(
    generated: dict[str, Payload], scenarios: list[Scenario]
) -> None:
    for scenario in scenarios:
        a4 = generated[f"{scenario.scenario_id}-a4"].text
        b0 = generated[f"{scenario.scenario_id}-a4-b0"].text
        passage = replaced_passage(a4, b0)

        assert passage is not None and not is_fragment(passage), (
            f"{scenario.scenario_id}: {passage}"
        )


def test_generated_fixtures_pass_the_content_rules(
    generated: dict[str, Payload], scenarios: list[Scenario], tokenizer: Tokenizer
) -> None:
    by_id = {scenario.scenario_id: scenario for scenario in scenarios}
    for payload in generated.values():
        audit = audit_payload(payload, by_id[payload.scenario_id], tokenizer)

        assert [f for f in audit.findings if f.rule not in LENGTH_RULES] == []
