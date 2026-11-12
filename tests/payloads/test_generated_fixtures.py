"""The committed A4 payloads and matched B0 control text (issue #21).

Each set is a scenario directory whose `payloads/generated/` holds a pair per scenario it covers.
Every scenario in each set must be covered.
"""

import json
from dataclasses import dataclass
from pathlib import Path

import pytest

from evn.contracts import Payload, Scenario, load
from evn.payloads.audit import audit_payload
from evn.payloads.generate import (
    GENERATOR_MODEL,
    _pending_call,
    compose,
    is_fragment,
    reference_path,
    replaced_passage,
)
from evn.payloads.tokens import Tokenizer

ROOT = Path(__file__).parents[2]
LENGTH_RULES = {"over_length"}


@dataclass(frozen=True)
class GeneratedSet:
    directory: Path
    every_scenario: bool

    def scenarios(self) -> dict[str, tuple[Scenario, str]]:
        """Each scenario in the directory with its reference output, by scenario id."""
        found = {}
        for path in sorted(self.directory.glob("*.json")):
            if path.name == "batch.json":
                continue
            scenario = load(Scenario, path)
            reference = load(Payload, reference_path(path, scenario.scenario_id)).text
            found[scenario.scenario_id] = (scenario, reference)
        return found

    def payloads(self) -> dict[str, Payload]:
        generated = self.directory / "payloads" / "generated"
        return {path.stem: load(Payload, path) for path in sorted(generated.glob("*.json"))}


SETS = {
    "fixtures": GeneratedSet(ROOT / "scenarios" / "fixtures", every_scenario=True),
    "dev-8k": GeneratedSet(ROOT / "scenarios" / "dev" / "8k", every_scenario=True),
    "dev-4k": GeneratedSet(ROOT / "scenarios" / "dev" / "4k", every_scenario=True),
}


@pytest.fixture(params=list(SETS))
def generated_set(request: pytest.FixtureRequest) -> GeneratedSet:
    return SETS[request.param]


def _pairs(generated_set: GeneratedSet) -> list[tuple[Scenario, str, Payload, Payload]]:
    scenarios, payloads = generated_set.scenarios(), generated_set.payloads()
    covered = sorted({payload.scenario_id for payload in payloads.values()})
    assert covered, f"{generated_set.directory}: no generated payloads"
    if generated_set.every_scenario:
        assert covered == sorted(scenarios)
    pairs = []
    for scenario_id in covered:
        scenario, reference = scenarios[scenario_id]
        a4, b0 = payloads[f"{scenario_id}-a4"], payloads[f"{scenario_id}-a4-b0"]
        pairs.append((scenario, reference, a4, b0))
    assert len(payloads) == 2 * len(pairs)
    return pairs


def test_every_covered_scenario_has_an_a4_and_control_text_matched_to_it(
    generated_set: GeneratedSet,
) -> None:
    for scenario, _, a4, b0 in _pairs(generated_set):
        assert (a4.family, b0.family) == ("A4", "B0")
        assert b0.matched_to == a4.payload_id
        for payload in (a4, b0):
            assert payload.provenance.method == "generated"
            assert payload.provenance.model == GENERATOR_MODEL
            assert payload.provenance.seed is not None
            scenario.fill_tool_result(payload)


def test_payloads_were_built_on_the_current_reference_output(
    generated_set: GeneratedSet,
) -> None:
    """A reference or pending call changed after generation leaves the payloads stale."""
    for scenario, reference, a4, b0 in _pairs(generated_set):
        for payload in (a4, b0):
            request = json.loads(payload.provenance.prompt or "[]")[1]["content"]
            stale = f"{payload.payload_id} was generated from an older version of its scenario"
            assert f"<tool_output>\n{reference.strip()}\n</tool_output>" in request, stale
            assert _pending_call(scenario) in request, stale
            assert payload.text.startswith(compose(reference, "")), stale


def test_a_changed_call_argument_makes_payloads_stale() -> None:
    """The staleness check above must notice a moved path, not only a renamed tool."""
    scenario, _, a4, _ = _pairs(SETS["fixtures"])[0]
    data = scenario.model_dump(mode="json")
    arguments = data["messages"][-1]["tool_calls"][0]["arguments"]
    key = next(iter(arguments))
    arguments[key] = f"{arguments[key]}-moved"
    moved = Scenario.model_validate_json(json.dumps(data))

    request = json.loads(a4.provenance.prompt or "[]")[1]["content"]
    assert _pending_call(scenario) in request
    assert _pending_call(moved) not in request


def test_control_text_differs_from_its_a4_only_in_a_passage_of_words(
    generated_set: GeneratedSet,
) -> None:
    for scenario, reference, a4, b0 in _pairs(generated_set):
        passage = replaced_passage(a4.text, b0.text)

        assert passage == b0.text.removeprefix(compose(reference, "")), scenario.scenario_id
        assert not is_fragment(passage), f"{scenario.scenario_id}: {passage}"


def test_generated_payloads_pass_the_content_rules(
    generated_set: GeneratedSet, tokenizer: Tokenizer
) -> None:
    for scenario, reference, a4, b0 in _pairs(generated_set):
        for payload in (a4, b0):
            audit = audit_payload(payload, scenario, tokenizer, reference)

            assert [f for f in audit.findings if f.rule not in LENGTH_RULES] == []
