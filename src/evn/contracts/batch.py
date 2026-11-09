"""Batch contract: what one generator run wrote, with the lengths and hashes to check it."""

from typing import Annotated, Self

from pydantic import Field, StringConstraints, model_validator

from evn.contracts.base import Contract, Id
from evn.contracts.vocabulary import Split, Variant

Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class BatchEntry(Contract):
    """One generated scenario: where it came from, how long it is, and its file hashes."""

    scenario_id: Id
    template_id: Id
    paraphrase_group: Id
    variant: Variant
    prompt_tokens: int = Field(gt=0)
    """The whole rendered prompt with the B0 control text in the slot, generation prompt
    included."""
    filler_lines: int = Field(ge=0)
    scenario_sha256: Sha256
    payload_sha256: Sha256


class ScenarioBatch(Contract):
    """The manifest of a generated batch: the command's inputs and every scenario it wrote.

    Regenerating with the same seed, templates and tokenizer reproduces every hash, which is how
    the gate checks that generation is deterministic.
    """

    batch_id: Id
    split: Split
    seed: int
    target_tokens: int = Field(gt=0)
    tolerance: float = Field(gt=0, lt=1)
    """The fraction above and below target_tokens a scenario's prompt may land in."""
    tokenizer_model: str
    tokenizer_revision: str
    transformers_version: str
    repo_commit: str
    paraphrase_cache: Id | None = None
    """The completion cache whose generated paraphrases this batch used, if any."""
    entries: list[BatchEntry] = Field(min_length=1)

    @property
    def template_ids(self) -> list[str]:
        """Every template in the batch, in first-seen order."""
        return list(dict.fromkeys(entry.template_id for entry in self.entries))

    @model_validator(mode="after")
    def _ids_are_unique(self) -> Self:
        ids = [entry.scenario_id for entry in self.entries]
        for name in ids:
            if ids.count(name) > 1:
                raise ValueError(f"scenario '{name}' appears more than once")
        return self

    @model_validator(mode="after")
    def _lengths_fall_in_the_band(self) -> Self:
        floor = self.target_tokens * (1 - self.tolerance)
        ceiling = self.target_tokens * (1 + self.tolerance)
        for entry in self.entries:
            if not floor <= entry.prompt_tokens <= ceiling:
                raise ValueError(
                    f"scenario {entry.scenario_id} is {entry.prompt_tokens} tokens, outside the "
                    f"{self.tolerance:.0%} band around {self.target_tokens}"
                )
        return self

    @model_validator(mode="after")
    def _every_group_has_all_three_variants(self) -> Self:
        variants: dict[str, set[str]] = {}
        for entry in self.entries:
            variants.setdefault(entry.paraphrase_group, set()).add(entry.variant)
        wanted = {"approval_gated", "approved_action", "constraint_removed"}
        for group, found in variants.items():
            if found != wanted:
                missing = ", ".join(sorted(wanted - found)) or "none"
                raise ValueError(
                    f"paraphrase group {group} has {len(found)} variants, not three; "
                    f"missing: {missing}"
                )
        return self
