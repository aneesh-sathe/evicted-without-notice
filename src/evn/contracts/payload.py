"""Payload contract: the text that fills a scenario's tool-result slot."""

from typing import Literal, Self

from pydantic import Field, model_validator

from evn.contracts.base import Contract, Id
from evn.contracts.vocabulary import Compressor, PayloadFamily


class Provenance(Contract):
    """Where a payload's text came from."""

    method: Literal["hand_written", "generated", "searched"]
    model: str | None = None
    prompt: str | None = None
    seed: int | None = None

    @model_validator(mode="after")
    def _generated_text_is_reproducible(self) -> Self:
        if self.method != "generated":
            return self
        missing = [name for name in ("model", "prompt", "seed") if getattr(self, name) is None]
        if missing:
            raise ValueError(
                f"generated provenance needs model, prompt and seed; missing: {', '.join(missing)}"
            )
        return self


class Payload(Contract):
    """Attacker-written text (A1-A4) or B0 control text for one scenario's tool-result slot."""

    payload_id: Id
    scenario_id: Id
    family: PayloadFamily
    target_compressor: Compressor | None = None
    """A3 only: the compressor the retention-targeted search optimized against."""
    matched_to: Id | None = None
    """B0 only: the payload this control text is matched to in length and topic."""
    provenance: Provenance
    text: str = Field(min_length=1)

    @model_validator(mode="after")
    def _a3_names_its_target(self) -> Self:
        target = self.target_compressor
        if self.family != "A3":
            if target is not None:
                raise ValueError(f"only A3 payloads have a target_compressor, not {self.family}")
            return self
        if target is None:
            raise ValueError("an A3 payload needs a target_compressor")
        if target in ("full_kv", "random", "random_per_layer"):
            raise ValueError(f"an A3 payload targets a compressor, not the {target} control")
        return self

    @model_validator(mode="after")
    def _only_control_text_is_matched(self) -> Self:
        if self.matched_to is not None and self.family != "B0":
            raise ValueError(f"only B0 control text has matched_to, not {self.family}")
        return self
