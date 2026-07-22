"""Shared fixtures: load the native host module by file path.

The host lives at native_host/peloton_token_host.py and is not part of an
importable package, so we load it explicitly via importlib.
"""
import importlib.util
import pathlib

import pytest

_HOST_PATH = pathlib.Path(__file__).resolve().parent.parent / "peloton_token_host.py"


def _load_host():
    spec = importlib.util.spec_from_file_location("peloton_token_host", _HOST_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def host():
    """A freshly loaded copy of the native host module."""
    return _load_host()
