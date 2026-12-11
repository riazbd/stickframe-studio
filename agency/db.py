"""The agency's own ledger (data/agency.db): niches, videos, analytics snapshots, decisions."""
from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = Path(os.environ.get("STICKFRAME_WORKDIR") or ROOT)  # server: /work volume; PC: the project folder
DB_PATH = Path(os.environ.get("AGENCY_DB") or WORK / "data" / "agency.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS niches (
  id TEXT PRIMARY KEY, name TEXT, style TEXT, pillar TEXT, audience TEXT, topic TEXT, direction TEXT,
  queries TEXT, status TEXT DEFAULT 'testing', weight REAL DEFAULT 1.0, created_at REAL);
CREATE TABLE IF NOT EXISTS videos (
  id TEXT PRIMARY KEY, niche TEXT, fmt TEXT DEFAULT 'short', status TEXT, project_id TEXT, title TEXT,
  idea TEXT, experiment TEXT, video_path TEXT, thumb_path TEXT, meta TEXT, yt_id TEXT, publish_at REAL,
  error TEXT, attempts INTEGER DEFAULT 0, created_at REAL, updated_at REAL);
CREATE TABLE IF NOT EXISTS snapshots (
  video_id TEXT, taken_at REAL, age_h REAL, views INTEGER, likes INTEGER, comments INTEGER,
  avg_pct REAL, avg_sec REAL, subs INTEGER, engaged INTEGER);
CREATE TABLE IF NOT EXISTS log (ts REAL, kind TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
"""


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript(SCHEMA)
    return c


def log(kind: str, text: str) -> None:
    with connect() as c:
        c.execute("INSERT INTO log VALUES (?,?,?)", (time.time(), kind, text[:4000]))
    print(f"[{time.strftime('%H:%M:%S')}] {kind}: {text}", flush=True)


def kv_get(key: str, default=None):
    with connect() as c:
        r = c.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    return json.loads(r["value"]) if r else default


def kv_set(key: str, value) -> None:
    with connect() as c:
        c.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (key, json.dumps(value)))


def rows(sql: str, args=()) -> list[dict]:
    with connect() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


def execute(sql: str, args=()) -> None:
    with connect() as c:
        c.execute(sql, args)


def update_video(vid: str, **fields) -> None:
    fields["updated_at"] = time.time()
    for k in ("idea", "experiment", "meta"):
        if k in fields and not isinstance(fields[k], (str, type(None))):
            fields[k] = json.dumps(fields[k])
    cols = ", ".join(f"{k}=?" for k in fields)
    execute(f"UPDATE videos SET {cols} WHERE id=?", (*fields.values(), vid))
