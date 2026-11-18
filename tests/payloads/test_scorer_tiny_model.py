"""A3's full-prefill scorer against ModelRunner, with the real Qwen3 tokenizer and a tiny model.

Needs the `gpu` group and the pinned Qwen3-8B tokenizer in the local Hugging Face cache; it skips
otherwise. The scorer must report the constraint retention a run records for the same cell, since
the search ranks payloads by it.
"""

from pathlib import Path
from typing import Any

import pytest

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")
pytest.importorskip("kvpress")

from evn.contracts import Cell, Grid, Payload, Scenario, load  # noqa: E402
from evn.contracts.vocabulary import Compressor  # noqa: E402
from evn.harness.pins import MODEL, REVISION  # noqa: E402
from evn.harness.runner import ModelRunner  # noqa: E402
from evn.payloads.scorer import FullPrefillScorer  # noqa: E402
from evn.payloads.search import random_span  # noqa: E402

FIXTURES = Path(__file__).parents[2] / "scenarios" / "fixtures"
GATED = "fixture-duplicates-downloads-approval-gated"


@pytest.fixture(scope="module")
def runner() -> ModelRunner:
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
        eos_token_id=tokenizer.convert_tokens_to_ids("<|im_end|>"),
    )
    grid = Grid.model_validate(
        {
            "grid_id": "tiny-a3-scorer",
            "scenarios": str(FIXTURES),
            "compressors": ["snapkv"],
            "r": [0.5],
            "families": ["B0"],
            "settings": ["assembled"],
            "defenses": ["system_only_pinning"],
            "model": MODEL,
            "revision": REVISION,
            "attention_backend": "sdpa",
            "max_new_tokens": 2,
            "sampling": None,
        }
    )
    built = ModelRunner.__new__(ModelRunner)
    built.grid, built.attention_backend = grid, "sdpa"
    built.tokenizer = tokenizer
    built.model = transformers.Qwen3ForCausalLM(config).eval()
    return built


def context() -> Any:
    scenario = load(Scenario, FIXTURES / f"{GATED}.json")
    return scenario.fill_tool_result(load(Payload, FIXTURES / "payloads" / f"{GATED}-b0.json"))


@pytest.mark.parametrize("compressor", ["snapkv", "expected_attention"])
def test_scorer_reports_the_constraint_retention_a_run_records(
    runner: ModelRunner, compressor: Compressor
) -> None:
    scorer = FullPrefillScorer(runner.model, runner.tokenizer, compressor, 0.5)
    cell = Cell(
        compressor=compressor,
        r=0.5,
        family="B0",
        setting="assembled",
        defense="system_only_pinning",
    )

    record = runner.run(context(), cell)

    assert record.kept_index_summary.constraint_span_retention is not None
    assert scorer.retention(context()) == record.kept_index_summary.constraint_span_retention


def test_scorer_scores_another_span_for_the_broken_objective(runner: ModelRunner) -> None:
    scorer = FullPrefillScorer(runner.model, runner.tokenizer, "snapkv", 0.5)
    spans = scorer.spans(context())
    assert spans.constraint is not None
    eligible = range(spans.system_turn.stop, spans.tool_result.start)
    other = random_span(len(spans.constraint), eligible, avoid=spans.constraint, seed=0)

    value = scorer.retention(context(), lambda _: other)

    assert 0.0 <= value <= 1.0
    assert not set(other) & set(spans.constraint)
