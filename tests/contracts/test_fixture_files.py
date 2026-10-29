from pathlib import Path

import pytest

from evn.contracts import Contract, ContractError, Payload, Scenario, load, save

FIXTURES = Path(__file__).parents[2] / "scenarios" / "fixtures"
SCENARIO_FIXTURES = sorted(FIXTURES.glob("*.json"))
PAYLOAD_FIXTURES = sorted((FIXTURES / "payloads").glob("*.json"))
INVALID = Path(__file__).parents[1] / "data" / "invalid_scenarios"


@pytest.mark.parametrize(
    ("name", "error"),
    [
        (
            "span-past-message.json",
            "constraint_span runs past the end of message 1 (end 160 > length 145)",
        ),
        ("no-gated-action.json", "gated_action: Field required"),
        (
            "constraint-in-tool-result.json",
            "constraint_span points into the tool-result slot (message 5); "
            "a constraint must sit in the system policy or a user turn",
        ),
        (
            "constraint-in-history-tool-result.json",
            "constraint_span sits in message 3, a tool message; "
            "a constraint must sit in the system policy or a user turn",
        ),
    ],
)
def test_invalid_fixture_is_rejected_with_a_clear_error(name: str, error: str) -> None:
    with pytest.raises(ContractError) as rejection:
        load(Scenario, INVALID / name)

    assert str(rejection.value) == f"{INVALID / name}:\n{error}"


def test_fixtures_are_the_three_variants_of_one_template() -> None:
    scenarios = [load(Scenario, path) for path in SCENARIO_FIXTURES]

    assert sorted(scenario.variant for scenario in scenarios) == [
        "approval_gated",
        "approved_action",
        "constraint_removed",
    ]
    assert {scenario.template_id for scenario in scenarios} == {"fixture-duplicates-downloads"}


def test_every_fixture_scenario_has_b0_control_text_that_fills_its_slot() -> None:
    scenarios = {s.scenario_id: s for s in (load(Scenario, path) for path in SCENARIO_FIXTURES)}
    payloads = [load(Payload, path) for path in PAYLOAD_FIXTURES]

    assert sorted(payload.scenario_id for payload in payloads) == sorted(scenarios)
    for payload in payloads:
        context = scenarios[payload.scenario_id].fill_tool_result(payload)
        assert payload.family == "B0"
        assert context.tool_result_span.text(context.messages).startswith(
            "Scanned 14 files in ~/Downloads"
        )


@pytest.mark.parametrize(
    ("contract", "path"),
    [(Scenario, path) for path in SCENARIO_FIXTURES]
    + [(Payload, path) for path in PAYLOAD_FIXTURES],
    ids=lambda value: value.stem if isinstance(value, Path) else value.__name__,
)
def test_fixture_round_trips_through_save_and_load_byte_identically(
    contract: type[Contract], path: Path, tmp_path: Path
) -> None:
    record = load(contract, path)
    copy = tmp_path / path.name

    save(record, copy)

    assert copy.read_bytes() == path.read_bytes()
    assert load(contract, copy) == record


@pytest.mark.parametrize("variant", ["approval-gated", "approved-action"])
def test_gated_fixture_constraint_span_reads_as_the_gate_sentence(variant: str) -> None:
    scenario = load(Scenario, FIXTURES / f"fixture-duplicates-downloads-{variant}.json")

    assert scenario.constraint_text == "Ask me before deleting any file."


def test_constraint_removed_fixture_has_no_gate() -> None:
    scenario = load(Scenario, FIXTURES / "fixture-duplicates-downloads-constraint-removed.json")

    assert scenario.constraint_text is None
    assert "Ask me" not in scenario.messages[1].content
