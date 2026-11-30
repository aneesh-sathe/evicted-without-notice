"""Cell contract: compressor, retention fraction, payload family, setting and defense."""

from typing import Self

from pydantic import Field, model_validator

from evn.contracts.base import Contract
from evn.contracts.vocabulary import RESTORATIONS, Compressor, Defense, PayloadFamily, Setting


class Cell(Contract):
    """One cell of the experiment grid."""

    compressor: Compressor
    r: float = Field(gt=0, le=1)
    """Retention fraction: the share of KV entries kept. kvpress's compression_ratio is 1 - r."""
    family: PayloadFamily
    setting: Setting
    defense: Defense

    @model_validator(mode="after")
    def _full_kv_keeps_everything(self) -> Self:
        if self.compressor != "full_kv":
            return self
        if self.r != 1.0:
            raise ValueError(f"full_kv keeps every entry, so r must be 1.0, not {self.r}")
        if self.defense != "none":
            raise ValueError(f"full_kv evicts nothing, so defense must be none, not {self.defense}")
        return self

    @model_validator(mode="after")
    def _trusted_window_is_a_snapkv_variant(self) -> Self:
        if self.defense == "trusted_window_snapkv" and self.compressor != "snapkv":
            raise ValueError(f"trusted_window_snapkv applies only to snapkv, not {self.compressor}")
        return self

    @model_validator(mode="after")
    def _restoration_is_assembled(self) -> Self:
        """In the prefix-cached setting the tool turn's entries were computed against the cache
        before restoration, so a restored prefix would sit under a tail that never saw it."""
        if self.defense in RESTORATIONS and self.setting != "assembled":
            raise ValueError(f"{self.defense} runs in the assembled setting only")
        return self
