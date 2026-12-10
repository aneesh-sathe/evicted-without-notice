"""Registration contract: the held-out inputs a pre-registration cites, by path and hash."""

from typing import Annotated

from pydantic import StringConstraints

from evn.contracts.base import Contract
from evn.contracts.batch import Sha256


class Registration(Contract):
    """Every file the registered grids read, with its SHA-256, and the analysis commit (#35).

    `evn-grid register` writes it before the pre-registration is filed, and `evn-grid run` and
    `rerun` with `--registration` refuse a grid whose own file, or any file under its scenario
    directory, is changed, missing or unregistered.
    """

    analysis_commit: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
    files: dict[str, Sha256]
    """POSIX paths as the command line and the grid's `scenarios` name them, relative to the
    repo root: each registered grid file, and every file under its scenario directory."""
