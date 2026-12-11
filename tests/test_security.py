"""Path confinement, secret handling and the local-API guard."""
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.core import secrets
from backend.core.logging_setup import redact, register_secret
from backend.core.paths import PathSecurityError, assert_allowed, from_root, resolve_inside, safe_filename

H = {"X-StickFrame": "1"}


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(start_workers=False)) as c:
        yield c


def test_resolve_inside_blocks_traversal(work):
    with pytest.raises(PathSecurityError):
        resolve_inside(work, "..", "outside.txt")
    with pytest.raises(PathSecurityError):
        resolve_inside(work, str(Path(work.anchor) / "outside.txt"))  # absolute on any OS
    assert resolve_inside(work, "a", "b.txt").parent.name == "a"


def test_from_root_and_assert_allowed(work):
    with pytest.raises(PathSecurityError):
        assert_allowed(from_root("../../Windows/win.ini"))
    with pytest.raises(PathSecurityError):
        assert_allowed(work / "data" / "test.db")  # the database is not a servable file


def test_safe_filename():
    assert "/" not in safe_filename("../../evil/name.wav") and "\\" not in safe_filename("..\\x.wav")


def test_secret_masking_and_redaction(caplog):
    secrets.set_secret("NVIDIA_API_KEY", "nvapi-SECRETVALUE123456")
    st = {s["name"]: s for s in secrets.status()}["NVIDIA_API_KEY"]
    assert st["configured"] and "SECRETVALUE" not in st["masked"]
    register_secret("nvapi-SECRETVALUE123456")
    assert "SECRETVALUE" not in redact("Authorization: Bearer nvapi-SECRETVALUE123456")
    with caplog.at_level(logging.INFO):
        logging.getLogger("stickframe.test").info("key is nvapi-SECRETVALUE123456")
    secrets.delete_secret("NVIDIA_API_KEY")


def test_api_requires_header_and_local_host(client):
    assert client.post("/api/projects", json={}).status_code == 403
    assert client.get("/api/health", headers={"host": "attacker.example"}).status_code == 403
    assert client.get("/api/health").status_code == 200


def test_secret_api_never_returns_values(client):
    r = client.post("/api/secrets", json={"name": "OPENROUTER_API_KEY", "value": "sk-or-v1-abcdefghijklmnop"}, headers=H)
    assert r.status_code == 200 and "abcdefghijklmnop" not in r.text
    assert "abcdefghijklmnop" not in client.get("/api/secrets").text
    assert "abcdefghijklmnop" not in client.get("/api/providers").text
    client.delete("/api/secrets/OPENROUTER_API_KEY", headers=H)


def test_free_only_mode_cannot_be_disabled(client):
    r = client.put("/api/settings", json={"free_only_mode": False}, headers=H)
    assert r.status_code == 400
    assert client.get("/api/health").json()["free_only_mode"] is True


def test_limits_are_capped(client):
    r = client.put("/api/settings", json={"openrouter_limits": {"requests_per_day": 999999}}, headers=H)
    assert r.status_code == 400


def test_files_endpoint_confined(client):
    for p in ("../../Windows/win.ini", "data/test.db", "C:/Windows/win.ini"):
        assert client.get("/api/files", params={"path": p}).status_code in (403, 404)
