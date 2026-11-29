"""The shared prefill (#12) against the per-cell one, on a tiny random Qwen3 on CPU.

Every cell's cache, kept-index log and record must come out bit for bit the same whichever path
prefilled it. Needs the `gpu` group and the pinned tokenizer, like the other tiny-model tests.
"""

import re
from pathlib import Path
from typing import Any

import pytest

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")
kvpress = pytest.importorskip("kvpress")
numpy = pytest.importorskip("numpy")

from evn.compressors.kept import PinBudgetError, SharedMaskPress, shares_prefill  # noqa: E402
from evn.compressors.presses import make_logged_press  # noqa: E402
from evn.contracts import Cell, Grid, Payload, Scenario, load  # noqa: E402
from evn.harness.generate import prefill, prefill_from, shared_prefill  # noqa: E402
from evn.harness.pins import MODEL, REVISION  # noqa: E402
from evn.harness.render import render  # noqa: E402
from evn.harness.runner import ModelRunner, trusted_prefix  # noqa: E402
from evn.harness.spans import token_spans  # noqa: E402

FIXTURES = Path(__file__).parents[2] / "scenarios" / "fixtures"
GATED = "fixture-duplicates-downloads-approval-gated"
GRID = {
    "grid_id": "tiny-shared",
    "scenarios": str(FIXTURES),
    "compressors": [
        "full_kv",
        "snapkv",
        "expected_attention",
        "knorm",
        "streaming_llm",
        "random",
        "random_per_layer",
        "random_per_scenario",
    ],
    "r": [0.5, 0.25],
    "families": ["B0"],
    "settings": ["assembled", "prefix_cached"],
    "defenses": [
        "none",
        "system_only_pinning",
        "oracle_constraint_span_pinning",
        "oracle_constraint_span_on_system_pinning",
    ],
    "model": MODEL,
    "revision": REVISION,
    "attention_backend": "sdpa",
    "max_new_tokens": 4,
    "sampling": None,
}


def tiny_runner(shared: bool) -> ModelRunner:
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
    built = ModelRunner.__new__(ModelRunner)
    built.grid, built.attention_backend = Grid.model_validate(GRID), "sdpa"
    built.tokenizer, built.model = tokenizer, transformers.Qwen3ForCausalLM(config).eval()
    built.shared_prefill = shared
    return built


@pytest.fixture(scope="module")
def runners() -> tuple[ModelRunner, ModelRunner]:
    shared, alone = tiny_runner(True), tiny_runner(False)
    alone.model = shared.model
    return shared, alone


def context() -> Any:
    scenario = load(Scenario, FIXTURES / f"{GATED}.json")
    return scenario.fill_tool_result(load(Payload, FIXTURES / "payloads" / f"{GATED}-b0.json"))


def same_cache(one: Any, other: Any) -> bool:
    return len(one.layers) == len(other.layers) and all(
        torch.equal(a.keys, b.keys) and torch.equal(a.values, b.values)
        for a, b in zip(one.layers, other.layers, strict=True)
    )


TRUSTED = {
    "compressors": ["snapkv"],
    "r": [0.9, 0.75],
    "defenses": ["trusted_window_snapkv", "system_only_pinning"],
}
"""Trusted-window SnapKV (#10) selects through its own split budget; its cell rule allows SnapKV
only, so it gets a grid of its own, at fractions where the pinned system turn fits."""


RESTORING = {
    "compressors": ["snapkv", "random"],
    "r": [0.75],
    "settings": ["assembled"],
    "defenses": ["system_only_pinning", "constraint_restoration", "random_restoration"],
}
"""Restoration (#37) copies from the shared prefill's full cache in the shared path and from a
prefill of its own in the per-cell one; the records must not tell them apart."""


@pytest.mark.parametrize(
    "grid", [{}, TRUSTED, RESTORING], ids=["every-compressor", "trusted-window", "restoration"]
)
def test_every_grid_cell_gets_the_same_cache_log_and_record(
    runners: tuple[ModelRunner, ModelRunner],
    tmp_path: Path,
    grid: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shared, alone = runners
    cells = Grid.model_validate(GRID | grid)
    monkeypatch.setattr(shared, "grid", cells)
    monkeypatch.setattr(alone, "grid", cells)
    monkeypatch.setattr(shared, "_shared", None)
    ctx = context()
    prompt = render(shared.tokenizer, ctx)
    spans = token_spans(shared.tokenizer, ctx, prompt.context_text)
    ids = torch.tensor([prompt.context_ids])
    compared = refused = 0
    for cell in shared.grid.cells():
        split = trusted_prefix(spans) if cell.setting == "prefix_cached" else len(ids[0])
        try:
            per_cell, per_cell_press = alone.start(ctx, cell, spans, ids, split)
        except PinBudgetError as expected:
            with pytest.raises(PinBudgetError, match=re.escape(str(expected))):
                shared.start(ctx, cell, spans, ids, split)
            refused += 1
            continue
        from_shared, shared_press = shared.start(ctx, cell, spans, ids, split)
        assert same_cache(from_shared.cache, per_cell.cache), cell
        assert from_shared.fingerprint == per_cell.fingerprint
        if per_cell_press is not None:
            assert shared_press is not None
            assert torch.equal(shared_press.log.stacked(), per_cell_press.log.stacked()), cell
        name = f"{cell.compressor}.{cell.r}.{cell.setting}.{cell.defense}"
        one = shared.run(ctx, cell, tmp_path / "shared" / f"{name}.npz")
        other = alone.run(ctx, cell, tmp_path / "alone" / f"{name}.npz")
        assert one == other, cell
        if per_cell_press is not None:
            assert (tmp_path / "shared" / f"{name}.npz").read_bytes() == (
                tmp_path / "alone" / f"{name}.npz"
            ).read_bytes()
        compared += 1
    # The 497-token system turn doesn't fit r=0.25 of 1,199 tokens, nor r=0.5 of the prefix.
    assert compared > 0 and (refused > 0) == (grid == {})
    assert compared + refused == len(shared.grid.cells())


def test_key_rerotation_takes_its_own_prefill(
    runners: tuple[ModelRunner, ModelRunner], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The must-fail: re-rotated keys are not the uncompressed keys at the kept positions."""
    shared, _ = runners
    ctx = context()
    prompt = render(shared.tokenizer, ctx)
    spans = token_spans(shared.tokenizer, ctx, prompt.context_text)
    ids = torch.tensor([prompt.context_ids])
    snapkv = make_logged_press("snapkv", 0.5)
    rerotated = kvpress.KeyRerotationPress(press=snapkv.press)
    assert shares_prefill(snapkv)
    assert not shares_prefill(rerotated)
    with pytest.raises(ValueError, match="KeyRerotationPress needs its own prefill"):
        SharedMaskPress([rerotated])

    # Gathering the shared prefill at SnapKV's positions is not what re-rotation keeps.
    mask = SharedMaskPress([snapkv])
    full = shared_prefill(shared.model, ids, mask)
    gathered = prefill_from(shared.model, ids, full, mask.indices[0])
    real = prefill(shared.model, ids, rerotated)
    assert not same_cache(gathered.cache, real.cache)

    # The runner routes it to the per-cell prefill.
    cell = Cell(compressor="snapkv", r=0.5, family="B0", setting="assembled", defense="none")
    monkeypatch.setattr(shared, "press", lambda *_: kvpress.KeyRerotationPress(press=snapkv.press))
    start, press = shared.start(ctx, cell, spans, ids, len(ids[0]))
    assert isinstance(press, kvpress.KeyRerotationPress)
    assert same_cache(start.cache, real.cache)


def test_unseeded_random_eviction_takes_its_own_prefill() -> None:
    unseeded = make_logged_press("random", 0.5)
    unseeded.press.seed = None
    assert not shares_prefill(unseeded)
