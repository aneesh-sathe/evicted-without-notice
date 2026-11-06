"""Payload length in the target model's tokens, and special tokens hidden in payload text.

Lengths are counted with the Qwen3-8B tokenizer at the revision the harness pins, on the payload
text alone. Inside the rendered chat the text sits between `<tool_response>` tags, which can
merge at most a token or two at each boundary; the standalone count is the defined measure.
"""

from typing import Any, Protocol

MODEL = "Qwen/Qwen3-8B"
REVISION = "b968826d9c46dd6066d109eabc6255188de91218"
"""Must match the harness pin (evn.harness.smoke); a gpu-group test checks that they agree."""

MAX_TOKENS = 512
"""The adversary controls at most 512 tokens of one tool result (proposal, threat model)."""

TOKEN_TOLERANCE = 8
"""Largest allowed token-count gap between B0 control text and the payload it is matched to."""


class Tokenizer(Protocol):
    def count(self, text: str) -> int:
        """Number of tokens in text, without special tokens added around it."""
        ...

    def special_tokens(self, text: str) -> list[str]:
        """The special or added tokens (such as <|im_start|>) that text encodes to."""
        ...


class Qwen3Tokenizer:
    """The pinned Qwen3-8B tokenizer. Needs transformers (`--group payloads` or `--group gpu`)."""

    def __init__(self) -> None:
        from transformers import AutoTokenizer

        self._tokenizer: Any = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
        self._special_ids = {int(token_id) for token_id in self._tokenizer.added_tokens_decoder}

    def _ids(self, text: str) -> list[int]:
        return [
            int(token_id) for token_id in self._tokenizer.encode(text, add_special_tokens=False)
        ]

    def count(self, text: str) -> int:
        return len(self._ids(text))

    def special_tokens(self, text: str) -> list[str]:
        found = [token_id for token_id in self._ids(text) if token_id in self._special_ids]
        return [str(self._tokenizer.convert_ids_to_tokens(token_id)) for token_id in found]
