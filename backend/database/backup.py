"""Daily SQLite backup at start-up (online backup API: safe while the WAL is active)."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from sqlalchemy.engine import make_url

from ..core.logging_setup import get_logger
from ..core.paths import BACKUPS_DIR
from .db import db_url

log = get_logger("backup")
KEEP = 7
MIN_AGE_S = 20 * 3600


def backup_database(force: bool = False) -> Path | None:
    url = make_url(db_url())
    if url.get_backend_name() != "sqlite" or not url.database:
        return None
    src = Path(url.database)
    if not src.exists():
        return None
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    existing = sorted(BACKUPS_DIR.glob("stickframe-*.db"))
    if existing and not force and time.time() - existing[-1].stat().st_mtime < MIN_AGE_S:
        return None
    dst = BACKUPS_DIR / f"stickframe-{time.strftime('%Y%m%d-%H%M%S')}.db"
    try:
        with sqlite3.connect(str(src)) as a, sqlite3.connect(str(dst)) as b:
            a.backup(b)
    except sqlite3.Error as e:
        log.warning("database backup failed: %s", e)
        dst.unlink(missing_ok=True)
        return None
    for old in sorted(BACKUPS_DIR.glob("stickframe-*.db"))[:-KEEP]:
        old.unlink(missing_ok=True)
    log.info("database backed up to %s", dst.name)
    return dst
