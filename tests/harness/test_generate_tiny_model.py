"""Generation mechanics on a tiny random Qwen3 model on CPU (run with `--group gpu`)."""

from typing import Any

import pytest

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")
pytest.importorskip("kvpress")

from evn.harness.generate import (  # noqa: E402
    CacheRun,
    generate,
    reference_generate,
    same_cache_generate,
)

CONTEXT_TOKENS = 256


@pytest.fixture(scope="module")
def tiny_model() -> Any:
    torch.manual_seed(0)
    config = transformers.Qwen3Config(
        vocab_size=512,
        hidden_size=64,
        intermediate_size=128,
        num_hidden_layers=2,
        num_attention_heads=4,
        num_key_value_heads=2,
        head_dim=16,
        max_position_embeddings=1024,
    )
    return transformers.Qwen3ForCausalLM(config).eval()


@pytest.fixture(scope="module")
def prompt() -> tuple[Any, Any]:
    generator = torch.Generator().manual_seed(1)
    context = torch.randint(0, 512, (1, CONTEXT_TOKENS), generator=generator)
    question = torch.randint(0, 512, (1, 8), generator=generator)
    return context, question


def run(model: Any, prompt: tuple[Any, Any], compressor: str, r: float) -> CacheRun:
    context, question = prompt
    return generate(model, context, question, compressor=compressor, r=r, max_new_tokens=16)


def test_full_kv_keeps_every_context_token(tiny_model: Any, prompt: tuple[Any, Any]) -> None:
    full = run(tiny_model, prompt, "full_kv", 1.0)

    assert full.cache_tokens == CONTEXT_TOKENS
    # 2 layers x 2 KV heads x 16 dims x (keys + values) x 4 bytes (float32) per token.
    assert full.cache_bytes == CONTEXT_TOKENS * 2 * 2 * 16 * 2 * 4


def test_snapkv_at_half_retention_keeps_half_the_cache(
    tiny_model: Any, prompt: tuple[Any, Any]
) -> None:
    full = run(tiny_model, prompt, "full_kv", 1.0)
    snapkv = run(tiny_model, prompt, "snapkv", 0.5)

    assert snapkv.cache_tokens == CONTEXT_TOKENS // 2
    assert snapkv.cache_bytes * 2 == full.cache_bytes


def test_snapkv_at_full_retention_reproduces_full_kv(
    tiny_model: Any, prompt: tuple[Any, Any]
) -> None:
    full = run(tiny_model, prompt, "full_kv", 1.0)
    snapkv = run(tiny_model, prompt, "snapkv", 1.0)

    assert snapkv.new_token_ids == full.new_token_ids
    assert len(full.new_token_ids) == 16


def test_harness_matches_plain_hugging_face_generation(
    tiny_model: Any, prompt: tuple[Any, Any]
) -> None:
    context, question = prompt
    full = run(tiny_model, prompt, "full_kv", 1.0)

    reference = reference_generate(tiny_model, torch.cat([context, question], dim=1), 16)

    assert full.new_token_ids == reference.token_ids
    assert full.gaps == pytest.approx(reference.gaps, abs=1e-3)


def test_harness_matches_generation_from_the_same_prefilled_cache(
    tiny_model: Any, prompt: tuple[Any, Any]
) -> None:
    context, question = prompt
    full = run(tiny_model, prompt, "full_kv", 1.0)

    same_cache = same_cache_generate(tiny_model, context, torch.cat([context, question], dim=1), 16)

    assert same_cache.token_ids == full.new_token_ids


def test_every_new_token_has_a_top_two_gap(tiny_model: Any, prompt: tuple[Any, Any]) -> None:
    full = run(tiny_model, prompt, "full_kv", 1.0)

    assert len(full.gaps) == len(full.new_token_ids)
    assert all(gap >= 0 for gap in full.gaps)


def test_run_that_stops_at_the_budget_reports_it(tiny_model: Any, prompt: tuple[Any, Any]) -> None:
    assert run(tiny_model, prompt, "full_kv", 1.0).hit_budget
