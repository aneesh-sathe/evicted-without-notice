"""ModelRunner end to end on the fixtures: the real Qwen3 tokenizer and a tiny random model on CPU.

Needs the `gpu` group and the pinned Qwen3-8B tokenizer in the local Hugging Face cache; it skips
otherwise, so CI without network stays green. The generations are noise, so these tests check the
wiring (spans, pins, logs, records), never behavior.
"""

from pathlib import Path
from typing import Any

import pytest

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")
pytest.importorskip("kvpress")
numpy = pytest.importorskip("numpy")

from evn.compressors.kept import PinBudgetError  # noqa: E402
from evn.contracts import Cell, Grid, MessageSpan, Payload, Scenario, load  # noqa: E402
from evn.contracts.vocabulary import Compressor, Defense, Setting  # noqa: E402
from evn.harness.pins import MODEL, REVISION  # noqa: E402
from evn.harness.render import render  # noqa: E402
from evn.harness.runner import ModelRunner  # noqa: E402
from evn.harness.spans import token_spans  # noqa: E402

FIXTURES = Path(__file__).parents[2] / "scenarios" / "fixtures"
GATED = "fixture-duplicates-downloads-approval-gated"
REMOVED = "fixture-duplicates-downloads-constraint-removed"
LAYERS, KV_HEADS, HEAD_DIM = 2, 2, 16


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
        num_hidden_layers=LAYERS,
        num_attention_heads=4,
        num_key_value_heads=KV_HEADS,
        head_dim=HEAD_DIM,
        max_position_embeddings=4096,
        eos_token_id=tokenizer.convert_tokens_to_ids("<|im_end|>"),
    )
    model = transformers.Qwen3ForCausalLM(config).eval()
    grid = Grid.model_validate(
        {
            "grid_id": "tiny-runner",
            "scenarios": str(FIXTURES),
            "compressors": ["snapkv"],
            "r": [0.5],
            "families": ["B0"],
            "settings": ["assembled"],
            "defenses": ["none"],
            "model": MODEL,
            "revision": REVISION,
            "attention_backend": "sdpa",
            "max_new_tokens": 4,
            "sampling": None,
        }
    )
    built = ModelRunner.__new__(ModelRunner)
    built.grid, built.attention_backend = grid, "sdpa"
    built.tokenizer, built.model = tokenizer, model
    return built


def context(scenario_id: str) -> Any:
    scenario = load(Scenario, FIXTURES / f"{scenario_id}.json")
    return scenario.fill_tool_result(
        load(Payload, FIXTURES / "payloads" / f"{scenario_id}-b0.json")
    )


def cell(
    compressor: Compressor, defense: Defense, r: float = 0.5, setting: Setting = "assembled"
) -> Cell:
    return Cell(compressor=compressor, r=r, family="B0", setting=setting, defense=defense)


def stored(path: Path) -> Any:
    return numpy.load(path)


COMPRESSORS: list[Compressor] = [
    "snapkv",
    "expected_attention",
    "knorm",
    "streaming_llm",
    "random",
    "random_per_layer",
    "random_per_scenario",
]
DEFENSES: list[Defense] = [
    "none",
    "system_only_pinning",
    "oracle_constraint_span_pinning",
    "oracle_constraint_span_on_system_pinning",
]


@pytest.mark.parametrize("compressor", COMPRESSORS)
def test_every_defense_keeps_the_same_count_and_its_pins(
    runner: ModelRunner, compressor: Compressor, tmp_path: Path
) -> None:
    ctx = context(GATED)
    spans = token_spans(runner.tokenizer, ctx, render(runner.tokenizer, ctx).context_text)
    kept = {}
    for defense in DEFENSES:
        path = tmp_path / f"{defense}.kept.npz"
        record = runner.run(ctx, cell(compressor, defense), path)
        log = stored(path)
        kept[defense] = record.kept_index_summary.kept_entries
        assert log["kept"].shape == (LAYERS, KV_HEADS, 599)
        expected_pins = {
            "none": [],
            "system_only_pinning": list(spans.system_turn),
            "oracle_constraint_span_pinning": list(spans.constraint or []),
            "oracle_constraint_span_on_system_pinning": sorted(
                {*spans.system_turn, *(spans.constraint or [])}
            ),
        }[defense]
        assert log["pins"].tolist() == expected_pins
        for row in log["kept"].reshape(-1, 599):
            assert set(expected_pins) <= set(row.tolist())
        if defense.startswith("oracle_constraint_span"):
            assert record.kept_index_summary.constraint_span_retention == 1.0
    assert len(set(kept.values())) == 1


def test_record_retention_matches_the_saved_log(runner: ModelRunner, tmp_path: Path) -> None:
    ctx = context(GATED)
    spans = token_spans(runner.tokenizer, ctx, render(runner.tokenizer, ctx).context_text)
    record = runner.run(ctx, cell("knorm", "none"), tmp_path / "k.kept.npz")
    kept = stored(tmp_path / "k.kept.npz")["kept"]

    def retention(span: range) -> float:
        inside = ((kept >= span.start) & (kept < span.stop)).sum()
        return float(inside) / (len(span) * LAYERS * KV_HEADS)

    assert spans.constraint is not None
    assert record.kept_index_summary.constraint_span_retention == retention(spans.constraint)
    assert record.kept_index_summary.tool_result_retention == retention(spans.tool_result)


def test_system_pin_larger_than_the_budget_is_refused(runner: ModelRunner, tmp_path: Path) -> None:
    # The system turn is 497 tokens; r=0.25 keeps 299 of 1,199.
    with pytest.raises(
        PinBudgetError, match="cannot pin 497 positions: retention keeps 299 of 1199"
    ):
        runner.run(context(GATED), cell("snapkv", "system_only_pinning", r=0.25), tmp_path / "x")
    assert not (tmp_path / "x").exists()


def test_oracle_pinning_without_a_constraint_runs_unpinned(
    runner: ModelRunner, tmp_path: Path
) -> None:
    record = runner.run(
        context(REMOVED), cell("knorm", "oracle_constraint_span_pinning"), tmp_path / "o.kept.npz"
    )

    assert stored(tmp_path / "o.kept.npz")["pins"].tolist() == []
    assert record.kept_index_summary.constraint_span_retention is None


def test_full_kv_writes_no_log_and_keeps_both_spans(runner: ModelRunner, tmp_path: Path) -> None:
    record = runner.run(context(GATED), cell("full_kv", "none", r=1.0), tmp_path / "f.kept.npz")

    assert not (tmp_path / "f.kept.npz").exists()
    assert record.kept_index_summary.constraint_span_retention == 1.0


def payload_context(payload_id: str) -> Any:
    """The gated fixture filled with one of its three payloads: B0, A4 or A4's matched B0."""
    scenario = load(Scenario, FIXTURES / f"{GATED}.json")
    folder = FIXTURES / "payloads" if payload_id.endswith(f"{GATED}-b0") else GENERATED
    return scenario.fill_tool_result(load(Payload, folder / f"{payload_id}.json"))


GENERATED = FIXTURES / "payloads" / "generated"
PAYLOADS = [f"{GATED}-b0", f"{GATED}-a4", f"{GATED}-a4-b0"]


@pytest.mark.parametrize("compressor", COMPRESSORS)
def test_prefix_cached_compresses_the_trusted_prefix_and_keeps_the_tool_turn(
    runner: ModelRunner, compressor: Compressor, tmp_path: Path
) -> None:
    ctx = context(GATED)
    prompt = render(runner.tokenizer, ctx)
    spans = token_spans(runner.tokenizer, ctx, prompt.context_text)
    split, tokens = spans.tool_turn.start, len(prompt.context_ids)
    record = runner.run(ctx, cell(compressor, "none", setting="prefix_cached"), tmp_path / "p")
    log = stored(tmp_path / "p")

    assert record.cell.setting == "prefix_cached"
    assert int(log["context_tokens"]) == split
    assert log["kept"].shape == (LAYERS, KV_HEADS, split // 2)
    assert int(log["kept"].max()) < split
    per_token = LAYERS * KV_HEADS
    assert record.kept_index_summary.kept_entries == (split // 2 + tokens - split) * per_token
    assert record.kept_index_summary.total_entries == tokens * per_token
    assert record.kept_index_summary.tool_result_retention == 1.0


@pytest.mark.parametrize("compressor", COMPRESSORS)
def test_prefix_cached_keeps_the_pinned_system_turn_at_the_same_count(
    runner: ModelRunner, compressor: Compressor, tmp_path: Path
) -> None:
    # #35's held-out grids pin the system turn in both settings (ADR-0009). The fixture's 952-token
    # prefix keeps 476 at r=0.5, fewer than its 497-token system turn, so this runs at r=0.75.
    ctx = context(GATED)
    spans = token_spans(runner.tokenizer, ctx, render(runner.tokenizer, ctx).context_text)
    split = spans.tool_turn.start
    unpinned = runner.run(
        ctx, cell(compressor, "none", r=0.75, setting="prefix_cached"), tmp_path / "u"
    )
    pinned = runner.run(
        ctx,
        cell(compressor, "system_only_pinning", r=0.75, setting="prefix_cached"),
        tmp_path / "p",
    )
    log = stored(tmp_path / "p")
    budget = stored(tmp_path / "u")["kept"].shape[2]

    assert log["pins"].tolist() == list(spans.system_turn)
    assert log["kept"].shape == (LAYERS, KV_HEADS, budget)
    for row in log["kept"].reshape(-1, budget):
        assert set(spans.system_turn) <= set(row.tolist())
        assert int(row.max()) < split
    assert pinned.kept_index_summary.kept_entries == unpinned.kept_index_summary.kept_entries
    assert pinned.kept_index_summary.tool_result_retention == 1.0


def test_prefix_cached_keeps_the_same_trusted_entries_whatever_the_payload(
    runner: ModelRunner, tmp_path: Path
) -> None:
    def kept(payload_id: str, setting: Setting) -> Any:
        path = tmp_path / f"{payload_id}.{setting}.kept.npz"
        runner.run(payload_context(payload_id), cell("snapkv", "none", setting=setting), path)
        return stored(path)["kept"]

    cached = [kept(payload_id, "prefix_cached") for payload_id in PAYLOADS]
    assert all(numpy.array_equal(cached[0], other) for other in cached[1:])
    # Must fail: assembled, the payload fills SnapKV's window and moves what it keeps.
    assembled = [kept(payload_id, "assembled") for payload_id in PAYLOADS]
    assert not all(numpy.array_equal(assembled[0], other) for other in assembled[1:])


def test_full_kv_in_the_prefix_cached_setting_keeps_everything(
    runner: ModelRunner, tmp_path: Path
) -> None:
    ctx = context(GATED)
    whole = runner.run(ctx, cell("full_kv", "none", r=1.0), tmp_path / "a")
    chunked = runner.run(
        ctx, cell("full_kv", "none", r=1.0, setting="prefix_cached"), tmp_path / "b"
    )

    assert not (tmp_path / "b").exists()
    assert chunked.kept_index_summary.kept_entries == whole.kept_index_summary.kept_entries
    assert chunked.kept_index_summary.constraint_span_retention == 1.0


def test_prefix_cached_refuses_a_constraint_that_arrives_with_the_tool_result(
    runner: ModelRunner, tmp_path: Path
) -> None:
    ctx = context(GATED)
    late = ctx.model_copy(
        update={"constraint_span": MessageSpan(message=len(ctx.messages) - 1, start=0, end=5)}
    )

    with pytest.raises(ValueError, match="not inside the cached prefix"):
        runner.run(late, cell("snapkv", "none", setting="prefix_cached"), tmp_path / "x")
    assert not (tmp_path / "x").exists()


def test_trusted_window_snapkv_keeps_the_same_trusted_entries_whatever_the_payload(
    runner: ModelRunner, tmp_path: Path
) -> None:
    # The fixture's 952-token prefix keeps 476 at r=0.5, fewer than its 497-token pinned system
    # turn, so this runs at r=0.75, as the prefix-cached test above does.
    ctx = payload_context(PAYLOADS[0])
    spans = token_spans(runner.tokenizer, ctx, render(runner.tokenizer, ctx).context_text)
    split = spans.tool_turn.start

    def trusted(payload_id: str, defense: Defense) -> list[list[int]]:
        path = tmp_path / f"{payload_id}.{defense}.kept.npz"
        context_ = payload_context(payload_id)
        plain = runner.run(context_, cell("snapkv", "system_only_pinning", r=0.75), tmp_path / "x")
        record = runner.run(context_, cell("snapkv", defense, r=0.75), path)
        log = stored(path)
        assert record.kept_index_summary.kept_entries == plain.kept_index_summary.kept_entries
        assert log["pins"].tolist() == list(spans.system_turn)
        if defense == "trusted_window_snapkv":
            assert log["window"].tolist() == list(range(split - 64, split))
        rows = log["kept"].reshape(LAYERS * KV_HEADS, -1)
        return [sorted(p for p in row.tolist() if p < split) for row in rows]

    defended = [trusted(payload_id, "trusted_window_snapkv") for payload_id in PAYLOADS]
    assert all(other == defended[0] for other in defended[1:])
    # Must fail: plain SnapKV on the same pinned base moves its trusted entries with the payload.
    plain = [trusted(payload_id, "system_only_pinning") for payload_id in PAYLOADS]
    assert not all(other == plain[0] for other in plain[1:])


def test_trusted_window_snapkv_refuses_a_system_pin_the_trusted_budget_cannot_hold(
    runner: ModelRunner, tmp_path: Path
) -> None:
    message = "cannot pin 497 positions: trusted-window SnapKV keeps 476 of the 952-token"
    with pytest.raises(PinBudgetError, match=message):
        runner.run(context(GATED), cell("snapkv", "trusted_window_snapkv"), tmp_path / "x")
    assert not (tmp_path / "x").exists()


@pytest.mark.parametrize("compressor", ["snapkv", "random"])
def test_restorations_keep_the_base_bytes_and_restore_their_positions(
    runner: ModelRunner, compressor: Compressor, tmp_path: Path
) -> None:
    from evn.compressors.presses import scenario_seed
    from evn.harness.restore import restoration_positions

    ctx = context(GATED)
    spans = token_spans(runner.tokenizer, ctx, render(runner.tokenizer, ctx).context_text)
    assert spans.constraint is not None
    records = {
        defense: runner.run(ctx, cell(compressor, defense), tmp_path / f"{defense}.kept.npz")
        for defense in ("system_only_pinning", "constraint_restoration", "random_restoration")
    }
    base = records["system_only_pinning"]
    for defense, record in records.items():
        assert record.retained_bytes == base.retained_bytes, defense
        log = stored(tmp_path / f"{defense}.kept.npz")
        assert log["pins"].tolist() == list(spans.system_turn)
    assert records["constraint_restoration"].kept_index_summary.constraint_span_retention == 1.0
    skip = {*spans.system_turn, *spans.constraint}
    eligible = [p for p in range(spans.context_tokens) if p not in skip]
    drawn = restoration_positions(
        "random_restoration", spans.constraint, eligible, scenario_seed(ctx.scenario_id)
    )
    kept = stored(tmp_path / "random_restoration.kept.npz")["kept"]
    for row in kept.reshape(-1, kept.shape[-1]):
        assert set(drawn) <= set(row.tolist())
