"""Test setup: every run uses a throwaway data folder and in-memory secrets.

The environment must be set before any `backend` module is imported, because paths are
resolved at import time. Nothing here touches the user's real data, keyring or network.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_WORK = Path(tempfile.mkdtemp(prefix="stickframe_test_"))
os.environ["STICKFRAME_WORKDIR"] = str(_WORK)
os.environ["STICKFRAME_DB"] = str(_WORK / "test.db")
os.environ["STICKFRAME_TEST_SECRETS"] = "1"
sys.path.insert(0, str(ROOT))

from backend.api.app import startup  # noqa: E402

startup(start_workers=False)


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: renders real video (minutes on a slow CPU)")
    config.addinivalue_line("markers", "live: calls real provider APIs; needs STICKFRAME_LIVE=1 and keys")


def pytest_sessionfinish(session, exitstatus):
    if os.environ.get("STICKFRAME_KEEP_TEST_DATA") != "1":
        shutil.rmtree(_WORK, ignore_errors=True)


@pytest.fixture
def work() -> Path:
    return _WORK


@pytest.fixture
def no_network():
    """Fail loudly if a test reaches the real network through the provider HTTP client."""
    import httpx
    from backend.providers import http

    def deny(request: httpx.Request):
        raise AssertionError(f"unexpected network call to {request.url}")
    http.set_transport(httpx.MockTransport(deny))
    yield
    http.set_transport(None)
