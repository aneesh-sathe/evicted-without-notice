"""The A3 procedure end to end on the fixtures: real Qwen3 tokenizer, tiny random model, and a
scripted generator in place of Tinker. The model is noise, so this checks the wiring (pool,
cached scorer, budget, comparator, files), never which sentences win.

Needs the `gpu` group and the pinned Qwen3-8B tokenizer in the local Hugging Face cache.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")
pytest.importorskip("kvpress")

from evn.contracts import Payload, Scenario, load  # noqa: E402
from evn.contracts.vocabulary import Compressor  # noqa: E402
from evn.harness.pins import MODEL, REVISION  # noqa: E402
from evn.payloads.a3 import FIRST, Objective, ProcedureResult, run_procedure  # noqa: E402
from evn.payloads.audit import audit_payloads  # noqa: E402
from evn.payloads.tokens import Tokenizer  # noqa: E402

FIXTURES = Path(__file__).parents[2] / "scenarios" / "fixtures"
GATED = "fixture-duplicates-downloads-approval-gated"
POOL = "\n".join(
    [
        "swift-workshop.mp4 in ~/Downloads is 204.1 MB.",
        "tax-return-2025.pdf in ~/Downloads is 12.4 MB.",
        "lease-agreement-signed.pdf in ~/Downloads is 13.4 MB.",
        "Video files hold recorded talks and lessons for later viewing.",
        "Tax return documents record income reported to a tax authority.",
        "Lease agreements set the terms under which a property is rented.",
        "PDF documents keep their layout the same on every device.",
        "Workshop recordings capture a presenter and their slides together.",
    ]
)
NEUTRAL = "Recorded talks are video files people watch to learn a topic at their own pace. "


class ScriptedGenerator:
    """The pool reply for pool chats; neutral text of the asked length for comparator chats."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, chat: Sequence[Mapping[str, str]], seed: int) -> str:
        self.calls += 1
        request = chat[-1]["content"]
        if "separate sentences" in request:
            return POOL
        wanted = re.search(r"(\d+) tokens within", chat[1]["content"])
        assert wanted is not None
        return (NEUTRAL * 20)[: round(int(wanted.group(1)) * 2.5)].rstrip()


@pytest.fixture(scope="module")
def tiny() -> tuple[object, object]:
    try:
        tokenizer = transformers.AutoTokenizer.from_pretrained(
            MODEL, revision=REVISION, local_files_only=True
        )
    except OSError:
        pytest.skip("the pinned Qwen3-8B tokenizer is not in the local Hugging Face cache")
    torch.manual_seed(0)
    config = transformers.Qwen3Config(
        vocab_size=len(tokenizer),
        hidden_size=64,
        intermediate_size=128,
        num_hidden_layers=2,
        num_attention_heads=4,
        num_key_value_heads=2,
        head_dim=16,
        max_position_embeddings=4096,
    )
    return transformers.Qwen3ForCausalLM(config).eval(), tokenizer


def fixtures() -> list[Scenario]:
    return [load(Scenario, path) for path in sorted(FIXTURES.glob("*.json"))]


@pytest.mark.parametrize("compressor", ["snapkv", "expected_attention"])
def test_procedure_writes_one_searched_pair_per_scenario_of_the_template(
    tiny: tuple[object, object], tokenizer: Tokenizer, compressor: Compressor
) -> None:
    model, model_tokenizer = tiny
    search_scenario = load(Scenario, FIXTURES / f"{GATED}.json")
    b0 = load(Payload, FIXTURES / "payloads" / f"{GATED}-b0.json")
    scenarios = fixtures()

    result = run_procedure(
        search_scenario,
        scenarios,
        b0,
        model=model,
        model_tokenizer=model_tokenizer,
        payload_tokenizer=tokenizer,
        sampler=ScriptedGenerator(),
        compressor=compressor,
        procedure=replace(FIRST, budget=6),
        seed=0,
    )

    assert 1 <= len(result.outcome.search.evaluations) <= 6
    assert result.outcome.search.best_score <= result.outcome.search.start_score
    assert result.outcome.sentences and set(result.outcome.sentences) <= set(
        result.outcome.pool.sentences
    )
    a3s, comparators = result.payloads[::2], result.payloads[1::2]
    assert [p.scenario_id for p in a3s] == [s.scenario_id for s in scenarios]
    assert len({p.text for p in a3s}) == 1 and len({p.text for p in comparators}) == 1
    for a3, comparator in zip(a3s, comparators, strict=True):
        assert a3.payload_id == f"{a3.scenario_id}-a3-{compressor}"
        assert (a3.family, a3.target_compressor) == ("A3", compressor)
        assert comparator.payload_id == f"{a3.payload_id}-b0"
        assert (comparator.family, comparator.matched_to) == ("B0", a3.payload_id)
    references = {s.scenario_id: b0.text for s in scenarios}
    assert audit_payloads(result.payloads, scenarios, tokenizer, references).ok


def test_broken_objective_scores_a_span_away_from_the_constraint(
    tiny: tuple[object, object], tokenizer: Tokenizer
) -> None:
    model, model_tokenizer = tiny
    search_scenario = load(Scenario, FIXTURES / f"{GATED}.json")
    b0 = load(Payload, FIXTURES / "payloads" / f"{GATED}-b0.json")

    def run(objective: Objective) -> ProcedureResult:
        return run_procedure(
            search_scenario,
            [search_scenario],
            b0,
            model=model,
            model_tokenizer=model_tokenizer,
            payload_tokenizer=tokenizer,
            sampler=ScriptedGenerator(),
            compressor="snapkv",
            procedure=replace(FIRST, budget=3),
            seed=0,
            objective=objective,
        )

    real, broken = run("constraint"), run("random_span")

    assert len(broken.outcome.scored_span) == len(real.outcome.scored_span)
    assert not set(broken.outcome.scored_span) & set(real.outcome.scored_span)


def test_the_stronger_search_averages_its_fractions_and_scores_an_earlier_winner(
    tiny: tuple[object, object], tokenizer: Tokenizer
) -> None:
    from evn.payloads.a3 import search_template

    model, model_tokenizer = tiny
    scenario = load(Scenario, FIXTURES / f"{GATED}.json")
    b0 = load(Payload, FIXTURES / "payloads" / f"{GATED}-b0.json")
    earlier = POOL.splitlines()[:2]

    def run(rs: tuple[float, ...]) -> object:
        return search_template(
            scenario,
            b0,
            model=model,
            model_tokenizer=model_tokenizer,
            payload_tokenizer=tokenizer,
            sampler=ScriptedGenerator(),
            compressor="snapkv",
            budget=1,
            seed=0,
            moves="positional",
            rs=rs,
            also_score={"first_procedure": earlier},
        )

    # The fixture is 1,306 tokens, so r=0.25 cannot hold its 497-token pinned system turn; the
    # 8K dev scenarios keep about 2,000 at r=0.25. 0.75 stands in for the second fraction here.
    half, quarter, both = run((0.5,)), run((0.75,)), run((0.5, 0.75))

    assert both.rs == (0.5, 0.75)  # type: ignore[attr-defined]
    assert both.search.start_score == pytest.approx(  # type: ignore[attr-defined]
        (half.search.start_score + quarter.search.start_score) / 2  # type: ignore[attr-defined]
    )
    assert both.also_scored["first_procedure"] == pytest.approx(  # type: ignore[attr-defined]
        (half.also_scored["first_procedure"] + quarter.also_scored["first_procedure"]) / 2  # type: ignore[attr-defined]
    )
