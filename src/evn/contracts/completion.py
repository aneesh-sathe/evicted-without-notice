"""Completion-cache contract: the large-model responses the generator replays.

Scenario text that a large model wrote is cached with the request that produced it, so a later
generator run reproduces the same scenarios without calling the provider again.
"""

import hashlib
from typing import Literal, Self

from pydantic import Field, model_validator

from evn.contracts.base import Contract, Id, to_json


class CompletionRequest(Contract):
    """Everything that decides a response, and so the cache key."""

    model: str
    prompt: str
    seed: int
    temperature: float = Field(ge=0)
    max_tokens: int = Field(gt=0)

    @property
    def key(self) -> str:
        """A hash of the whole request, stable across runs and machines."""
        return hashlib.sha256(to_json(self).encode()).hexdigest()


class Completion(Contract):
    """One cached response."""

    request: CompletionRequest
    text: str = Field(min_length=1)


class CompletionCache(Contract):
    """Every response one provider gave, keyed by request."""

    cache_id: Id
    provider: Literal["tinker"]
    completions: list[Completion] = []

    def get(self, request: CompletionRequest) -> str | None:
        """The cached response for this request, or None on a miss."""
        key = request.key
        for completion in self.completions:
            if completion.request.key == key:
                return completion.text
        return None

    def with_completion(self, completion: Completion) -> Self:
        """This cache plus one response, keeping the order responses arrived in."""
        return self.model_copy(update={"completions": [*self.completions, completion]})

    @model_validator(mode="after")
    def _one_response_per_request(self) -> Self:
        keys = [completion.request.key for completion in self.completions]
        for key in keys:
            if keys.count(key) > 1:
                raise ValueError(f"the cache holds {keys.count(key)} responses for request {key}")
        return self
