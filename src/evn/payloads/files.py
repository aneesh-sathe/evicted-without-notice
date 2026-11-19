"""Which payload a grid cell runs on, and where a scenario directory keeps it.

Hand-written payloads live in `payloads/`: the reference output every scenario ships with,
`<id>-b0.json`. Generated ones (#21) live in `payloads/generated/`: an attack payload
`<id>-<family>.json` and the B0 control text matched to it, `<id>-<family>-b0.json`.

An A3 payload is searched for one compressor (ADR-0010), so its file also names that
compressor: `<id>-a3-<target>.json`, with its control `<id>-a3-<target>-b0.json`.

A B0 cell runs on the control text matched to the grid's attack family, because the proposal's
B is matched to the payload it is compared with. A grid with no attack family runs B0 on the
reference output, as the full-KV and admission grids always have.
"""

from pathlib import Path

from evn.contracts.vocabulary import Compressor, PayloadFamily

CONTROL: PayloadFamily = "B0"


class PayloadFileError(Exception):
    """A payload id is held in both `payloads/` and `payloads/generated/`, or an A3 payload has
    no target compressor to be named after."""


def cell_payload_id(
    scenario_id: str,
    family: PayloadFamily,
    attack: PayloadFamily | None,
    target: Compressor | None = None,
) -> str:
    """The payload a `family` cell runs on, in a grid whose attack family is `attack` and whose
    A3 payloads were searched for `target`."""
    if family != CONTROL:
        return f"{scenario_id}-{attack_name(family, target)}"
    if attack is None:
        return f"{scenario_id}-b0"
    return f"{scenario_id}-{attack_name(attack, target)}-b0"


def attack_name(family: PayloadFamily, target: Compressor | None) -> str:
    if family != "A3":
        return family.lower()
    if target is None:
        raise PayloadFileError("an A3 payload is named after the compressor its search targeted")
    return f"a3-{target}"


def payload_path(directory: Path, payload_id: str) -> Path | None:
    """The file under a scenario directory that holds `payload_id`, or None if none does."""
    found = [
        path
        for path in (
            directory / "payloads" / f"{payload_id}.json",
            directory / "payloads" / "generated" / f"{payload_id}.json",
        )
        if path.is_file()
    ]
    if len(found) > 1:
        raise PayloadFileError(f"{payload_id} is in both {found[0].parent} and {found[1].parent}")
    return found[0] if found else None
