"""Talks to the owner's Modal account. Credentials come from StickFrame's keyring (MODAL_TOKEN_ID/MODAL_TOKEN_SECRET)
or, if those are not stored, from this PC's Modal login (~/.modal.toml). They are never logged or returned.

The painter app is deployed once per APP_VERSION with the Modal CLI and then called by name.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from ..core import secrets
from ..core.logging_setup import get_logger
from . import modal_app

log = get_logger("stickframe.painter")
_lock = threading.Lock()
_deployed: set[str] = set()


class PainterUnavailable(Exception):
    pass


def _token_pair() -> tuple[str, str] | None:
    tid, tsec = secrets.get_secret("MODAL_TOKEN_ID"), secrets.get_secret("MODAL_TOKEN_SECRET")
    return (tid, tsec) if tid and tsec else None


def configured() -> bool:
    if _token_pair():
        return True
    if os.environ.get("STICKFRAME_TEST_SECRETS") == "1":
        return False  # tests never fall through to this PC's real Modal login
    try:
        import modal
        return bool(modal.config.config.get("token_id"))
    except Exception:  # noqa: BLE001 - modal missing or config unreadable
        return False


def credential_source() -> str:
    if _token_pair():
        return "keyring"
    return "pc-login" if configured() else "none"


def client():
    try:
        import modal
    except ImportError as e:
        raise PainterUnavailable("The Modal SDK is not installed (pip install -r requirements.txt).") from e
    pair = _token_pair()
    if pair is None and os.environ.get("STICKFRAME_TEST_SECRETS") == "1":
        raise PainterUnavailable("Modal is not used in tests.")
    try:
        return modal.Client.from_credentials(*pair) if pair else modal.Client.from_env()
    except Exception as e:  # noqa: BLE001
        raise PainterUnavailable(f"Modal login failed: {type(e).__name__}") from e


def workspace_metered_usd(cl=None) -> float | None:
    """This billing cycle's metered cost for the whole workspace, or None if it cannot be read."""
    try:
        import modal
        s = modal.Workspace.from_context(client=cl or client()).billing.summary()
        return float(s.metered_cost)
    except Exception as e:  # noqa: BLE001
        log.warning("Modal billing summary unavailable: %s", type(e).__name__)
        return None


def _deploy() -> None:
    env = dict(os.environ)
    pair = _token_pair()
    if pair:
        env["MODAL_TOKEN_ID"], env["MODAL_TOKEN_SECRET"] = pair
    env["PYTHONIOENCODING"] = "utf-8"
    here = Path(modal_app.__file__).resolve()
    log.info("Deploying %s to Modal (first use of this painter version)", modal_app.APP_NAME)
    r = subprocess.run([sys.executable, "-m", "modal", "deploy", here.name], cwd=str(here.parent), env=env,
                       capture_output=True, text=True, timeout=1800)
    if r.returncode != 0:
        tail = (r.stderr or r.stdout or "")[-400:]
        raise PainterUnavailable(f"Deploying the painter to Modal failed: {tail}")


MODELS = {"h3": "PainterH3", "qwen": "Painter"}   # model choice -> class in modal_app (best first)


def ensure_deployed(cl, cls: str = "Painter") -> None:
    import modal
    with _lock:
        if (modal_app.APP_NAME, cls) in _deployed:
            return
        try:
            modal.Cls.from_name(modal_app.APP_NAME, cls, client=cl).hydrate()
        except modal.exception.NotFoundError:
            _deploy()
            modal.Cls.from_name(modal_app.APP_NAME, cls, client=cl).hydrate()
        _deployed.add((modal_app.APP_NAME, cls))


def paint(jobs: list[dict], cl=None, model: str = "qwen") -> dict:
    """Run one batch remotely. Returns the worker's dict plus wall_s (what the batch actually took)."""
    import modal
    cl = cl or client()
    cls = MODELS[model]
    ensure_deployed(cl, cls)
    t0 = time.time()
    try:
        obj = modal.Cls.from_name(modal_app.APP_NAME, cls, client=cl)()
        res = obj.paint.remote(jobs)
    except Exception as e:  # noqa: BLE001
        raise PainterUnavailable(f"Modal painting failed: {type(e).__name__}: {str(e)[:200]}") from e
    res["wall_s"] = round(time.time() - t0, 1)
    return res
