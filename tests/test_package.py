import importlib

import pytest


@pytest.mark.parametrize(
    "module",
    ["evn", "evn.harness", "evn.compressors", "evn.scenarios", "evn.grader", "evn.analysis"],
)
def test_module_imports(module):
    importlib.import_module(module)
