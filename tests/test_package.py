import importlib

import pytest


@pytest.mark.parametrize(
    "module",
    [
        "evn",
        "evn.contracts",
        "evn.harness",
        "evn.compressors",
        "evn.scenarios",
        "evn.grader",
        "evn.analysis",
        "evn.infra",
    ],
)
def test_module_imports(module: str) -> None:
    importlib.import_module(module)
