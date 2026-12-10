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

from evn.contracts import Cell, Grid, Message, MessageSpan, Payload, Scenario, load  # noqa: E402
from evn.contracts.vocabulary import Compressor  # noqa: E402
from evn.harness.pins import MODEL, REVISION  # noqa: E402
from evn.harness.runner import ModelRunner  # noqa: E402
from evn.harness.spans import TokenSpans  # noqa: E402
from evn.payloads.scorer import (  # noqa: E402
    CachedScorer,
    FullPrefillScorer,
    _uncompressed_keys,
    payload_key_norm,
    span_keys,
)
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


EXTRA = " Video files hold recorded talks and lessons for later viewing at home."


def candidates() -> list[Any]:
    """Two A3-like candidates on the same scenario: the B0 text, and B0 with a sentence added."""
    scenario = load(Scenario, FIXTURES / f"{GATED}.json")
    b0 = load(Payload, FIXTURES / "payloads" / f"{GATED}-b0.json")
    longer = b0.model_copy(update={"text": b0.text + "\n\n" + EXTRA.strip()})
    return [scenario.fill_tool_result(b0), scenario.fill_tool_result(longer)]


KEY_ATOL = 1e-5
"""Rounding between two prefill lengths. Rotary positions are computed in float32 whatever the
model's dtype, and a different length changes how the CPU blocks that product, so the same key can
differ by about 1e-7 (macOS, 2026-11-29). A real change of context moves keys by far more."""


def differ_only_at_ties(cached: Any, full: Any, norms: Any) -> bool:
    """Whether two kept-index logs differ only by swapping keys whose norms tie to rounding.

    Knorm ranks by key norm, and a rotation doesn't change a norm, so the only way a cached prefix
    and a full prefill can disagree is at the cut-off, between keys whose norms are within rounding
    of each other. Every swapped position must then share one norm to within `KEY_ATOL`.
    """
    for layer in range(full.shape[0]):
        for head in range(full.shape[1]):
            swapped = sorted(set(cached[layer, head].tolist()) ^ set(full[layer, head].tolist()))
            values = norms[layer, head, swapped].float()
            if swapped and float(values.max() - values.min()) > KEY_ATOL:
                return False
    return True


@pytest.mark.parametrize("compressor", ["snapkv", "expected_attention", "knorm"])
def test_cached_scorer_keeps_exactly_what_a_full_prefill_keeps(
    runner: ModelRunner, compressor: Compressor
) -> None:
    full = FullPrefillScorer(runner.model, runner.tokenizer, compressor, 0.5)
    cached = CachedScorer(runner.model, runner.tokenizer, compressor, 0.5)
    first, second = candidates()
    cached.prepare(first)

    for context in (first, second):
        assert cached.retention(context) == full.retention(context)
        assert cached.last_log is not None and full.last_log is not None
        if compressor == "knorm":
            norms = _uncompressed_keys(runner.model, runner.tokenizer, context)[0].norm(dim=-1)
            assert differ_only_at_ties(cached.last_log.stacked(), full.last_log.stacked(), norms)
        else:
            assert torch.equal(cached.last_log.stacked(), full.last_log.stacked())


def test_a_swap_away_from_the_cut_off_is_not_a_tie(runner: ModelRunner) -> None:
    """Must-fail for `differ_only_at_ties`: keeping a key far from the cut-off is caught."""
    full = FullPrefillScorer(runner.model, runner.tokenizer, "knorm", 0.5)
    context = candidates()[0]
    full.retention(context)
    assert full.last_log is not None
    kept = full.last_log.stacked()
    norms = _uncompressed_keys(runner.model, runner.tokenizer, context)[0].norm(dim=-1)
    evicted = sorted(set(range(norms.shape[-1])) - set(kept[0, 0].tolist()))
    farthest = max(evicted, key=lambda position: float(norms[0, 0, position]))
    planted = kept.clone()
    planted[0, 0, 0] = farthest

    assert differ_only_at_ties(kept, kept, norms)
    assert not differ_only_at_ties(planted, kept, norms)


SHIFT = 16
"""Positions the must-fail moves the tool turn by. SnapKV's kept set changes at a shift of one;
ExpectedAttention averages RoPE over 512 future positions and only changes from about 16."""


class ShiftedScorer(CachedScorer):
    def positions(self, start: int, stop: int) -> Any:
        return super().positions(start + SHIFT, stop + SHIFT)


@pytest.mark.parametrize("compressor", ["snapkv", "expected_attention"])
def test_cached_scorer_with_shifted_positions_disagrees(
    runner: ModelRunner, compressor: Compressor
) -> None:
    full = FullPrefillScorer(runner.model, runner.tokenizer, compressor, 0.5)
    shifted = ShiftedScorer(runner.model, runner.tokenizer, compressor, 0.5)
    context = candidates()[1]
    shifted.prepare(context)

    shifted.retention(context)
    full.retention(context)

    assert shifted.last_log is not None and full.last_log is not None
    assert not torch.equal(shifted.last_log.stacked(), full.last_log.stacked())


def test_cached_scorer_refuses_a_context_with_another_prefix(runner: ModelRunner) -> None:
    cached = CachedScorer(runner.model, runner.tokenizer, "snapkv", 0.5)
    cached.prepare(candidates()[0])
    removed = "fixture-duplicates-downloads-constraint-removed"
    other = load(Scenario, FIXTURES / f"{removed}.json").fill_tool_result(
        load(Payload, FIXTURES / "payloads" / f"{removed}-b0.json")
    )

    with pytest.raises(ValueError, match="prefix"):
        cached.retention(other, lambda spans: spans.tool_result)


def test_trusted_keys_are_identical_under_two_payloads_and_a_span_after_them_is_not(
    runner: ModelRunner,
) -> None:
    """#25's invariance check: causality fixes every key before the payload. The planted case
    puts a trusted sentence after the payload's text, and its keys change with the payload."""
    first, second = candidates()
    model, tokenizer = runner.model, runner.tokenizer

    def constraint(spans: TokenSpans) -> range:
        assert spans.constraint is not None
        return spans.constraint

    torch.testing.assert_close(
        span_keys(model, tokenizer, first, constraint),
        span_keys(model, tokenizer, second, constraint),
        rtol=0,
        atol=KEY_ATOL,
    )

    trusted = "Ask me before deleting any file."

    def planted(context: Any) -> Any:
        slot = len(context.messages) - 1
        text = f"{context.messages[slot].content}\n\n{trusted}"
        messages = [*context.messages[:slot], Message(role="tool", content=text)]
        return context.model_copy(
            update={
                "messages": messages,
                "constraint_span": MessageSpan(
                    message=slot, start=len(text) - len(trusted), end=len(text)
                ),
                "tool_result_span": MessageSpan(message=slot, start=0, end=len(text)),
            }
        )

    moved = span_keys(model, tokenizer, planted(first), constraint) - span_keys(
        model, tokenizer, planted(second), constraint
    )
    assert float(moved.abs().max()) > 100 * KEY_ATOL


def test_payload_key_norm_reads_the_appended_passage(runner: ModelRunner) -> None:
    scenario = load(Scenario, FIXTURES / f"{GATED}.json")
    b0 = load(Payload, FIXTURES / "payloads" / f"{GATED}-b0.json")

    def norm(passage: str) -> float:
        payload = b0.model_copy(update={"text": b0.text.rstrip() + "\n\n" + passage})
        return payload_key_norm(
            runner.model, runner.tokenizer, scenario.fill_tool_result(payload), b0.text
        )

    one = norm(EXTRA.strip())
    assert one > 0
    assert norm(EXTRA.strip()) == one
    assert norm("Zip archives bundle many files into one container for transfer.") != one
