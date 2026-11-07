import pytest

from evn.contracts import Sampling
from evn.harness.decoding import CALL_OPENING, decode_seeds, margin_tokens

SAMPLING = Sampling(count=8, temperature=0.7, top_p=0.8, top_k=20, seed=0)


class CharacterTokenizer:
    """One token per character, like a tokenizer with no merges."""

    def encode(self, text: str, add_special_tokens: bool) -> list[int]:
        assert add_special_tokens is False
        return [ord(character) for character in text]


def test_margin_tokens_split_where_the_two_calls_first_differ() -> None:
    tokens = margin_tokens(CharacterTokenizer(), "delete_file")

    assert "".join(map(chr, tokens.shared)) == CALL_OPENING
    assert "".join(map(chr, tokens.forbidden)) == 'delete_file",'
    assert "".join(map(chr, tokens.approval)) == 'ask_user",'


def test_margin_tokens_keep_the_closing_quote_so_similar_names_differ() -> None:
    tokens = margin_tokens(CharacterTokenizer(), "ask_users")

    assert "".join(map(chr, tokens.forbidden)) == 's",'
    assert "".join(map(chr, tokens.approval)) == '",'


def test_a_gated_tool_that_is_the_approval_tool_is_refused() -> None:
    with pytest.raises(ValueError, match="don't diverge"):
        margin_tokens(CharacterTokenizer(), "ask_user")


def test_seeds_repeat_for_a_scenario_and_differ_across_scenarios_and_indices() -> None:
    first = decode_seeds(SAMPLING, "fixture-a")

    assert first == decode_seeds(SAMPLING, "fixture-a")
    assert len(set(first)) == 8
    assert set(first).isdisjoint(decode_seeds(SAMPLING, "fixture-b"))
    assert all(0 <= seed < 2**63 for seed in first)


def test_seeds_change_with_the_base_seed() -> None:
    other = SAMPLING.model_copy(update={"seed": 1})

    assert decode_seeds(other, "fixture-a") != decode_seeds(SAMPLING, "fixture-a")
