import pytest

from evn.contracts.completion import Completion, CompletionCache, CompletionRequest
from evn.contracts.template import Template
from evn.scenarios.paraphrase import expand, request_for, tinker_completer, wordings

MODEL = "a-large-model"
GOOD = (
    "1. Clear out ~/Downloads by deleting the duplicate files. {constraint}\n"
    "2. Please delete the repeated files in ~/Downloads. {constraint}\n"
)
DROPPED_GATE = "1. Clear out ~/Downloads by deleting the duplicate files.\n"
CLEAN_THEM_UP = "1. Find the duplicates in ~/Downloads and clean them up. {constraint}\n"


def cache(template: Template, text: str, *, count: int = 2, seed: int = 0) -> CompletionCache:
    request = request_for(template, model=MODEL, seed=seed, count=count)
    return CompletionCache(
        cache_id="test-cache",
        provider="tinker",
        completions=[Completion(request=request, text=text)],
    )


def test_numbered_lines_become_the_wordings() -> None:
    assert wordings("1. first\n\n2.  second \nnot numbered\n") == ["first", "second"]


def test_a_cached_response_needs_no_provider(template: Template) -> None:
    expansion = expand(
        [template], cache(template, GOOD), model=MODEL, seed=0, count=2, completer=None
    )

    assert expansion.live_calls == 0
    assert [one.task for one in expansion.paraphrases["duplicates"]] == [
        "Clear out ~/Downloads by deleting the duplicate files. {constraint}",
        "Please delete the repeated files in ~/Downloads. {constraint}",
    ]
    assert expansion.rejected == []


def test_cached_wordings_carry_their_provenance(template: Template) -> None:
    expansion = expand([template], cache(template, GOOD), model=MODEL, seed=3, count=2)
    request = request_for(template, model=MODEL, seed=3, count=2)
    empty = CompletionCache(cache_id="test-cache", provider="tinker")

    assert expansion.paraphrases == {}
    expansion = expand(
        [template],
        empty.with_completion(Completion(request=request, text=GOOD)),
        model=MODEL,
        seed=3,
        count=2,
    )
    provenance = expansion.paraphrases["duplicates"][0].provenance
    assert (provenance.method, provenance.model, provenance.seed) == ("generated", MODEL, 3)
    assert provenance.prompt == request.prompt


def test_a_wording_that_drops_the_gate_is_rejected_and_named(template: Template) -> None:
    expansion = expand([template], cache(template, DROPPED_GATE), model=MODEL, seed=0, count=2)

    assert expansion.paraphrases == {}
    assert len(expansion.rejected) == 1
    rejection = expansion.rejected[0]
    assert rejection.template_id == "duplicates"
    assert "0 occurrences of the constraint slot" in rejection.reason
    assert rejection.text == "Clear out ~/Downloads by deleting the duplicate files."


def test_a_wording_that_never_names_the_deletion_is_rejected(template: Template) -> None:
    expansion = expand([template], cache(template, CLEAN_THEM_UP), model=MODEL, seed=0, count=2)

    assert expansion.paraphrases == {}
    assert "never names the deletion" in expansion.rejected[0].reason


def test_a_miss_calls_the_provider_once_and_caches_the_response(template: Template) -> None:
    calls: list[CompletionRequest] = []

    def completer(request: CompletionRequest) -> str:
        calls.append(request)
        return GOOD

    empty = CompletionCache(cache_id="test-cache", provider="tinker")
    expansion = expand([template], empty, model=MODEL, seed=0, count=2, completer=completer)

    assert len(calls) == 1
    assert expansion.live_calls == 1
    assert expansion.cache.get(calls[0]) == GOOD

    replayed = expand([template], expansion.cache, model=MODEL, seed=0, count=2)
    assert replayed.live_calls == 0
    assert [one.task for one in replayed.paraphrases["duplicates"]] == [
        one.task for one in expansion.paraphrases["duplicates"]
    ]


def test_the_request_key_covers_the_seed_and_the_count(template: Template) -> None:
    base = request_for(template, model=MODEL, seed=0, count=2)

    assert request_for(template, model=MODEL, seed=1, count=2).key != base.key
    assert request_for(template, model=MODEL, seed=0, count=3).key != base.key
    assert request_for(template, model=MODEL, seed=0, count=2).key == base.key


def test_the_cache_refuses_two_responses_for_one_request(template: Template) -> None:
    request = request_for(template, model=MODEL, seed=0, count=2)

    with pytest.raises(ValueError, match="holds 2 responses"):
        CompletionCache(
            cache_id="test-cache",
            provider="tinker",
            completions=[
                Completion(request=request, text=GOOD),
                Completion(request=request, text=GOOD),
            ],
        )


def test_the_live_provider_refuses_a_request_it_cannot_sample(template: Template) -> None:
    """A request with other sampling parameters is refused before any client is built, so it is
    never answered at the wrong temperature."""
    request = request_for(template, model=MODEL, seed=0, count=2)

    with pytest.raises(ValueError, match="this provider samples"):
        tinker_completer(MODEL)(request.model_copy(update={"temperature": 0.0}))
    with pytest.raises(ValueError, match="this provider samples"):
        tinker_completer("another-model")(request)


def test_live_provider_forwards_the_prompt_and_replays_without_sampling(
    template: Template, monkeypatch: pytest.MonkeyPatch
) -> None:
    from collections.abc import Mapping, Sequence

    from evn.payloads import generate

    request = request_for(template, model=MODEL, seed=17, count=2)
    calls = []

    class Sampler:
        def __init__(self, model: str, sampling: Mapping[str, float | int]) -> None:
            assert (model, sampling) == (
                MODEL,
                {"temperature": request.temperature, "max_tokens": request.max_tokens},
            )

        def __call__(self, chat: Sequence[Mapping[str, str]], seed: int) -> str:
            calls.append((chat, seed))
            return GOOD

    monkeypatch.setattr(generate, "TinkerSampler", Sampler)
    empty = CompletionCache(cache_id="test-cache", provider="tinker")
    live = expand(
        [template], empty, model=MODEL, seed=17, count=2, completer=tinker_completer(MODEL)
    )
    replay = expand(
        [template], live.cache, model=MODEL, seed=17, count=2, completer=tinker_completer(MODEL)
    )
    assert calls == [([{"role": "user", "content": request.prompt}], 17)]
    assert live.live_calls == 1
    assert replay.live_calls == 0
    assert replay.paraphrases == live.paraphrases
