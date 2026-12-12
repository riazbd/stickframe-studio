"""Credential storage.

Preferred backend: Windows Credential Manager through `keyring`.
Fallback (only when no OS keyring exists, e.g. CI): environment variables, read-only.
Secret values never leave the backend: the API only exposes masked status.
"""
from __future__ import annotations

import os
import threading

from .logging_setup import get_logger, register_secret

log = get_logger("stickframe.secrets")

SERVICE = "StickFrameStudio"

CREDENTIAL_NAMES = [
    "NVIDIA_API_KEY",
    "OPENROUTER_API_KEY",
    "GEMINI_API_KEY",
    "GROQ_API_KEY",           # Groq free plan: script writer behind Gemini (no card needed)
    "CLOUDFLARE_API_TOKEN",
    "CLOUDFLARE_ACCOUNT_ID",
    "CLOUDFLARE_GLOBAL_API_KEY",
    "CLOUDFLARE_EMAIL",
    "MODAL_TOKEN_ID",
    "MODAL_TOKEN_SECRET",
    # Agency (agency/): channel publishing, reports, research and extra free providers.
    "YOUTUBE_OAUTH",          # compact JSON: client_id, client_secret, refresh_token, token_uri
    "YOUTUBE_API_KEY",
    "DRIVE_OAUTH",            # compact JSON, drive.file scope (only files this app created)
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
    "KAGGLE_USERNAME",
    "KAGGLE_API_TOKEN",
    "HF_TOKEN",
    "GROQ_API_KEY",
    "MISTRAL_API_KEY",
    "FREESOUND_API_KEY",
    "PIXABAY_API_KEY",
]

_lock = threading.Lock()
_memory_override: dict[str, str] = {}  # used by tests only


def _keyring():
    try:
        import keyring  # noqa: WPS433
        from keyring.backends import fail

        kr = keyring.get_keyring()
        if isinstance(kr, fail.Keyring):
            return None
        return keyring
    except Exception:  # pragma: no cover - keyring import problems
        return None


def backend_name() -> str:
    kr = _keyring()
    if kr is None:
        return "environment (read-only fallback)"
    return type(kr.get_keyring()).__name__


def set_secret(name: str, value: str) -> None:
    if name not in CREDENTIAL_NAMES:
        raise ValueError("Unknown credential name")
    value = (value or "").strip()
    if not value:
        raise ValueError("Empty credential")
    with _lock:
        if _memory_override is not None and os.environ.get("STICKFRAME_TEST_SECRETS") == "1":
            _memory_override[name] = value
        else:
            kr = _keyring()
            if kr is None:
                raise RuntimeError("No secure credential store available. Windows Credential Manager is required.")
            kr.set_password(SERVICE, name, value)
    register_secret(value)
    log.info("credential stored", extra={"data": {"name": name}})


def get_secret(name: str) -> str | None:
    if os.environ.get("STICKFRAME_TEST_SECRETS") == "1":
        val = _memory_override.get(name)
    else:
        val = None
        kr = _keyring()
        if kr is not None:
            try:
                val = kr.get_password(SERVICE, name)
            except Exception as exc:  # pragma: no cover
                log.warning("keyring read failed: %s", type(exc).__name__)
        if not val:
            val = os.environ.get(name) or None
    if val:
        register_secret(val)
    return val


def delete_secret(name: str) -> None:
    if name not in CREDENTIAL_NAMES:
        raise ValueError("Unknown credential name")
    with _lock:
        if os.environ.get("STICKFRAME_TEST_SECRETS") == "1":
            _memory_override.pop(name, None)
            return
        kr = _keyring()
        if kr is not None:
            try:
                kr.delete_password(SERVICE, name)
            except Exception:
                pass


def mask(value: str | None) -> str | None:
    if not value:
        return None
    if len(value) <= 8:
        return "•" * len(value)
    return value[:3] + "•" * 6 + value[-2:]


def status() -> list[dict]:
    """Masked status. Account ID is an identifier (not a secret) but is still masked."""
    out = []
    for name in CREDENTIAL_NAMES:
        val = get_secret(name)
        source = None
        if val:
            source = "environment" if (os.environ.get(name) == val and os.environ.get("STICKFRAME_TEST_SECRETS") != "1") else "credential_manager"
        out.append({"name": name, "configured": bool(val), "masked": mask(val), "source": source})
    return out
