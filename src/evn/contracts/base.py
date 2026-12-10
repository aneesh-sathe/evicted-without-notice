"""The contract base model, plus canonical JSON load and save."""

import json
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

Id = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9._-]*$")]
"""Identifier for scenarios, templates, payloads and manifests: lowercase, safe as a filename."""


class Contract(BaseModel):
    """Base for every shared record: unknown fields and coercions are errors; values are frozen."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class ContractError(ValueError):
    """A record broke the shared contract; the message names every failing field."""


def to_json(record: Contract) -> str:
    """Canonical form: every field in declaration order, two-space indent, UTF-8, final newline.

    Saving a loaded record reproduces a canonical file byte for byte, so split and payload
    hashes stay stable across load and save.
    """
    return json.dumps(record.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n"


def save(record: Contract, path: Path) -> None:
    path.write_text(to_json(record), encoding="utf-8")


def load[C: Contract](contract: type[C], path: Path) -> C:
    """Read and validate one record from a JSON file."""
    try:
        return contract.model_validate_json(path.read_bytes())
    except ValidationError as error:
        raise ContractError(f"{path}:\n{describe(error)}") from error


def describe(error: ValidationError) -> str:
    """One line per failing field, without pydantic's input dumps."""
    lines = []
    for detail in error.errors(include_url=False):
        location = ".".join(str(part) for part in detail["loc"])
        cause = detail.get("ctx", {}).get("error")
        message = str(cause) if detail["type"] == "value_error" and cause else detail["msg"]
        lines.append(f"{location}: {message}" if location else message)
    return "\n".join(lines)
