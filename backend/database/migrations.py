"""Versioned schema migrations.

Each migration is a numbered function applied once inside a transaction and recorded
in `schema_migrations`. New schema changes must be appended as a new version;
never edit an applied migration.
"""
from __future__ import annotations

from typing import Callable

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection

from ..core.logging_setup import get_logger
from .db import Base, get_engine
from . import models  # noqa: F401  (register tables)

log = get_logger("stickframe.migrations")


def _m001_initial(conn: Connection) -> None:
    Base.metadata.create_all(conn)


def _m002_indexes(conn: Connection) -> None:
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_scenes_sb_seq ON scenes(storyboard_id, sequence)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_usage_provider_day ON provider_usage(provider_id, day)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_captions_project_seq ON captions(project_id, sequence)"))


MIGRATIONS: list[tuple[int, str, Callable[[Connection], None]]] = [
    (1, "initial schema", _m001_initial),
    (2, "query indexes", _m002_indexes),
]


def current_version(conn: Connection) -> int:
    if not inspect(conn).has_table("schema_migrations"):
        return 0
    row = conn.execute(text("SELECT MAX(version) FROM schema_migrations")).scalar()
    return int(row or 0)


def migrate() -> int:
    engine = get_engine()
    applied = 0
    with engine.begin() as conn:
        if not inspect(conn).has_table("schema_migrations"):
            models.SchemaMigration.__table__.create(conn)
        ver = current_version(conn)
    for version, name, fn in MIGRATIONS:
        if version <= ver:
            continue
        with engine.begin() as conn:
            fn(conn)
            conn.execute(text("INSERT INTO schema_migrations(version, name, applied_at) VALUES (:v, :n, CURRENT_TIMESTAMP)"),
                         {"v": version, "n": name})
        applied += 1
        log.info("applied migration %s: %s", version, name)
    return applied
