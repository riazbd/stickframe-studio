"""Secrets for the agency. Values live only in Windows Credential Manager (backend.core.secrets); never printed."""
from __future__ import annotations

import json
from pathlib import Path

from backend.core import secrets


def get(name: str) -> str | None:
    return secrets.get_secret(name)


def drive_oauth() -> dict | None:
    raw = get("DRIVE_OAUTH")
    return json.loads(raw) if raw else None


def youtube_oauth() -> dict | None:
    raw = get("YOUTUBE_OAUTH")
    return json.loads(raw) if raw else None


def _dotenv(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


IMPORT_NAMES = ["YOUTUBE_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "KAGGLE_USERNAME", "KAGGLE_API_TOKEN",
                "HF_TOKEN", "GROQ_API_KEY", "MISTRAL_API_KEY", "FREESOUND_API_KEY", "PIXABAY_API_KEY"]


def import_from_studio(studio: Path) -> list[str]:
    """Copy the retired studio project's credentials into the keyring. Returns the names stored (never values)."""
    env = _dotenv(studio / ".env")
    stored = []
    for name in IMPORT_NAMES:
        if env.get(name):
            secrets.set_secret(name, env[name])
            stored.append(name)
    yt = studio / "secrets" / "youtube" / "why-here.json"
    if yt.exists():
        d = json.loads(yt.read_text(encoding="utf-8"))
        compact = {k: d[k] for k in ("client_id", "client_secret", "refresh_token") if d.get(k)}
        compact["token_uri"] = d.get("token_uri") or "https://oauth2.googleapis.com/token"
        secrets.set_secret("YOUTUBE_OAUTH", json.dumps(compact, separators=(",", ":")))
        stored.append("YOUTUBE_OAUTH")
    dr = studio / "secrets" / "drive" / "owner.json"
    if dr.exists():
        d = json.loads(dr.read_text(encoding="utf-8"))
        compact = {k: d[k] for k in ("client_id", "client_secret", "refresh_token") if d.get(k)}
        compact["token_uri"] = d.get("token_uri") or "https://oauth2.googleapis.com/token"
        secrets.set_secret("DRIVE_OAUTH", json.dumps(compact, separators=(",", ":")))
        stored.append("DRIVE_OAUTH")
    return stored
