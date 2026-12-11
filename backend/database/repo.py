"""Small shared repository helpers: settings and activity."""
from __future__ import annotations

import copy
from typing import Any

from sqlalchemy import select

from ..config.settings import DEFAULT_SETTINGS
from .db import session_scope
from .models import Activity, Setting


def get_setting(key: str, default: Any = None) -> Any:
    with session_scope() as s:
        row = s.get(Setting, key)
        if row is not None:
            return copy.deepcopy(row.value)
    if key in DEFAULT_SETTINGS:
        return copy.deepcopy(DEFAULT_SETTINGS[key])
    return default


def set_setting(key: str, value: Any) -> None:
    with session_scope() as s:
        row = s.get(Setting, key)
        if row is None:
            s.add(Setting(key=key, value=value))
        else:
            row.value = value


def all_settings() -> dict:
    out = copy.deepcopy(DEFAULT_SETTINGS)
    with session_scope() as s:
        for row in s.scalars(select(Setting)):
            out[row.key] = copy.deepcopy(row.value)
    return out


def log_activity(kind: str, message: str, project_id: str | None = None) -> None:
    with session_scope() as s:
        s.add(Activity(kind=kind, message=message[:2000], project_id=project_id))


def recent_activity(limit: int = 30) -> list[dict]:
    with session_scope() as s:
        rows = s.scalars(select(Activity).order_by(Activity.id.desc()).limit(limit)).all()
        return [{"id": r.id, "kind": r.kind, "message": r.message, "project_id": r.project_id,
                 "created_at": r.created_at.isoformat() + "Z"} for r in rows]
