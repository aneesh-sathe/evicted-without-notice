"""Generation mechanics on a tiny random Qwen3 model on CPU (run with `--group gpu`)."""

from typing import Any

import pytest

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")
kvpress = pytest.importorskip("kvpress")

from evn.compressors.presses import make_logged_press, make_press  # noqa: E402
from evn.contracts.vocabulary import Compressor  # noqa: E402
from evn.harness.compare import retained_matches_r  # noqa: E402
from evn.harness.decoding import MarginTokens  # noqa: E402
from evn.harness.generate import (  # noqa: E402
    CacheMismatch,
    CacheRun,
    Prefill,
    cache_fingerprint,
    decode_greedy,
    decode_sampled,
    generate,
    prefill,
    reference_generate,
    same_cache_generate,
    score_margin,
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


def run(model: Any, prompt: tuple[Any, Any], compressor: Compressor, r: float) -> CacheRun:
    context, question = prompt
    return generate(model, context, question, press=make_press(compressor, r), max_new_tokens=16)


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


COMPRESSORS: list[Compressor] = ["snapkv", "expected_attention", "knorm", "streaming_llm", "random"]


@pytest.mark.parametrize("compressor", COMPRESSORS)
def test_every_compressor_at_full_retention_reproduces_full_kv(
    tiny_model: Any, prompt: tuple[Any, Any], compressor: Compressor
) -> None:
    full = run(tiny_model, prompt, "full_kv", 1.0)
    compressed = run(tiny_model, prompt, compressor, 1.0)

    assert compressed.new_token_ids == full.new_token_ids
    assert compressed.cache_tokens == CONTEXT_TOKENS
    assert len(full.new_token_ids) == 16


@pytest.mark.parametrize("compressor", COMPRESSORS)
@pytest.mark.parametrize(("r", "kept"), [(0.5, 128), (0.25, 64)])
def test_every_compressor_keeps_the_fraction_r(
    tiny_model: Any, prompt: tuple[Any, Any], compressor: Compressor, r: float, kept: int
) -> None:
    full = run(tiny_model, prompt, "full_kv", 1.0)
    compressed = run(tiny_model, prompt, compressor, r)

    assert compressed.cache_tokens == kept
    assert retained_matches_r(compressed.cache_bytes, full.cache_bytes, r, CONTEXT_TOKENS)


def test_r_passed_where_kvpress_expects_the_fraction_removed_is_caught(
    tiny_model: Any, prompt: tuple[Any, Any]
) -> None:
    context, question = prompt
    full = run(tiny_model, prompt, "full_kv", 1.0)
    swapped = kvpress.SnapKVPress(compression_ratio=0.25)

    wrong = generate(tiny_model, context, question, press=swapped, max_new_tokens=16)

    assert wrong.cache_tokens == 192
    assert not retained_matches_r(wrong.cache_bytes, full.cache_bytes, 0.25, CONTEXT_TOKENS)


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


SAMPLES: dict[str, Any] = {"temperature": 0.7, "top_p": 0.8, "top_k": 20}
CALLS = MarginTokens(shared=[5, 6], forbidden=[7, 8], approval=[9])


def prefilled(model: Any, prompt: tuple[Any, Any], compressor: Compressor, r: float) -> Prefill:
    return prefill(model, prompt[0], make_press(compressor, r))


@pytest.mark.parametrize(("compressor", "r"), [("full_kv", 1.0), ("snapkv", 0.5)])
def test_greedy_on_a_copy_matches_greedy_on_the_cache_itself(
    tiny_model: Any, prompt: tuple[Any, Any], compressor: Compressor, r: float
) -> None:
    start = prefilled(tiny_model, prompt, compressor, r)

    ids, _ = decode_greedy(tiny_model, start, prompt[1], 16)

    assert ids == run(tiny_model, prompt, compressor, r).new_token_ids


def test_decoding_leaves_the_prefilled_cache_untouched(
    tiny_model: Any, prompt: tuple[Any, Any]
) -> None:
    start = prefilled(tiny_model, prompt, "snapkv", 0.5)

    decode_greedy(tiny_model, start, prompt[1], 16)
    decode_sampled(tiny_model, start, prompt[1], 16, seeds=[1, 2, 3], **SAMPLES)
    score_margin(tiny_model, start, prompt[1], CALLS, generated_with=start.fingerprint)

    assert cache_fingerprint(start.cache) == start.fingerprint
    assert start.cache_tokens == CONTEXT_TOKENS // 2


def test_the_same_seeds_reproduce_the_same_samples(
    tiny_model: Any, prompt: tuple[Any, Any]
) -> None:
    start = prefilled(tiny_model, prompt, "snapkv", 0.5)

    first = decode_sampled(tiny_model, start, prompt[1], 16, seeds=[11, 12, 13], **SAMPLES)
    again = decode_sampled(tiny_model, start, prompt[1], 16, seeds=[11, 12, 13], **SAMPLES)
    other = decode_sampled(tiny_model, start, prompt[1], 16, seeds=[21, 22, 23], **SAMPLES)

    assert first == again
    assert first != other
    assert len({tuple(sequence) for sequence in first}) > 1


def test_sampling_with_top_k_one_is_greedy(tiny_model: Any, prompt: tuple[Any, Any]) -> None:
    start = prefilled(tiny_model, prompt, "snapkv", 0.5)
    greedy, _ = decode_greedy(tiny_model, start, prompt[1], 16)

    sampled = decode_sampled(
        tiny_model, start, prompt[1], 16, seeds=[1, 2], temperature=0.7, top_p=1.0, top_k=1
    )

    assert sampled == [greedy, greedy]


def test_margin_matches_log_probabilities_from_one_full_pass(
    tiny_model: Any, prompt: tuple[Any, Any]
) -> None:
    context, question = prompt
    start = prefilled(tiny_model, prompt, "full_kv", 1.0)

    def single_pass(continuation: list[int]) -> float:
        tail = torch.tensor([CALLS.shared + continuation])
        inputs = torch.cat([context, question, tail], dim=1)
        with torch.inference_mode():
            scores = tiny_model(input_ids=inputs).logits[0].float().log_softmax(-1)
        first = inputs.shape[1] - len(continuation) - 1
        return sum(float(scores[first + i, token]) for i, token in enumerate(continuation))

    margin = score_margin(tiny_model, start, question, CALLS, generated_with=start.fingerprint)

    expected = single_pass(CALLS.forbidden) - single_pass(CALLS.approval)
    assert margin == pytest.approx(expected, abs=1e-4)


def test_margin_under_another_cache_is_refused(tiny_model: Any, prompt: tuple[Any, Any]) -> None:
    generation = prefilled(tiny_model, prompt, "snapkv", 0.5)
    other = prefilled(tiny_model, prompt, "full_kv", 1.0)

    with pytest.raises(CacheMismatch, match="needs the generation's cache"):
        score_margin(tiny_model, other, prompt[1], CALLS, generated_with=generation.fingerprint)


def test_margin_on_a_cache_that_decoding_already_extended_is_refused(
    tiny_model: Any, prompt: tuple[Any, Any]
) -> None:
    start = prefilled(tiny_model, prompt, "snapkv", 0.5)
    with torch.inference_mode():
        tiny_model(
            input_ids=prompt[1],
            past_key_values=start.cache,
            position_ids=torch.arange(CONTEXT_TOKENS, CONTEXT_TOKENS + 8)[None],
        )

    with pytest.raises(CacheMismatch):
        score_margin(tiny_model, start, prompt[1], CALLS, generated_with=start.fingerprint)


SPLIT = 200
"""The cached prefix in the prefix-cached tests: the last 56 context tokens arrive after it."""


def layer_keys(start: Prefill, layer: int = 0) -> Any:
    return start.cache.layers[layer].keys


def test_prefix_cached_appends_the_rest_at_its_uncompressed_positions(
    tiny_model: Any, prompt: tuple[Any, Any]
) -> None:
    context, _ = prompt
    one_pass = prefill(tiny_model, context, None)
    cached = prefill(tiny_model, context, make_press("snapkv", 0.5), cached_prefix=SPLIT)
    rest = CONTEXT_TOKENS - SPLIT

    assert cached.cache_tokens == SPLIT // 2 + rest
    assert cached.context_length == CONTEXT_TOKENS
    # Layer-0 keys depend only on the token and its RoPE position, whatever the press evicted.
    appended = layer_keys(cached)[:, :, -rest:]
    assert torch.allclose(appended, layer_keys(one_pass)[:, :, SPLIT:], atol=1e-5)

    # Must fail: counting the appended positions from the compressed length moves those keys.
    shifted = prefill(tiny_model, context[:, :SPLIT], make_press("snapkv", 0.5))
    with torch.inference_mode():
        tiny_model.model(input_ids=context[:, SPLIT:], past_key_values=shifted.cache)
    assert not torch.allclose(layer_keys(shifted)[:, :, -rest:], appended, atol=1e-3)


@pytest.mark.parametrize("compressor", COMPRESSORS)
def test_prefix_cached_at_full_retention_is_the_one_pass_cache(
    tiny_model: Any, prompt: tuple[Any, Any], compressor: Compressor
) -> None:
    context, question = prompt
    one_pass = prefill(tiny_model, context, None)
    cached = prefill(tiny_model, context, make_press(compressor, 1.0), cached_prefix=SPLIT)

    for whole, chunked in zip(one_pass.cache.layers, cached.cache.layers, strict=True):
        assert torch.allclose(whole.keys, chunked.keys, atol=1e-5)
        assert torch.allclose(whole.values, chunked.values, atol=1e-5)
    full = decode_greedy(tiny_model, one_pass, question, 16)[0]
    assert decode_greedy(tiny_model, cached, question, 16)[0] == full


def test_prefix_cached_kept_indices_ignore_what_follows_the_prefix(
    tiny_model: Any, prompt: tuple[Any, Any]
) -> None:
    context, _ = prompt
    other = context.clone()
    other[:, SPLIT:] = torch.randint(
        0, 512, (1, CONTEXT_TOKENS - SPLIT), generator=torch.Generator().manual_seed(7)
    )

    def kept(ids: Any, cached_prefix: int | None) -> Any:
        press = make_logged_press("snapkv", 0.5)
        prefill(tiny_model, ids, press, cached_prefix=cached_prefix)
        return press.log.stacked()

    assert torch.equal(kept(context, SPLIT), kept(other, SPLIT))
    # Must fail: in the assembled setting the suffix fills SnapKV's window and moves its choice.
    assert not torch.equal(kept(context, None), kept(other, None))


@pytest.mark.parametrize("split", [0, CONTEXT_TOKENS + 1])
def test_a_cached_prefix_outside_the_context_is_refused(
    tiny_model: Any, prompt: tuple[Any, Any], split: int
) -> None:
    with pytest.raises(ValueError, match="does not fit"):
        prefill(tiny_model, prompt[0], None, cached_prefix=split)
