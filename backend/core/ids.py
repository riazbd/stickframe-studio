"""Stable identifiers and hashing helpers."""
from __future__ import annotations

import hashlib
import json
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path


def new_id(prefix: str) -> str:
    """Sortable, URL-safe id: prefix + time + randomness (lowercase only)."""
    return f"{prefix}_{int(time.time() * 1000):x}{secrets.token_hex(4)}"


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat(timespec="seconds") + "Z" if dt else None


def sha256_file(path: Path | str, chunk: int = 1 << 20) -> str:
    """Streamed hash: never loads a large media file in memory."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def sha256_json(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
