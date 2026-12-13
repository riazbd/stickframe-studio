"""Disk hygiene. YouTube is the archive: once a video is uploaded its local media is deleted.

What is kept forever: the two SQLite databases (scripts stay there so StickFrame's originality check still works).
What is deleted:
- renders/<project> and projects/<project>/{audio,review,storyboard,captions,publish,assets,paintings} of uploaded
  videos, on the first tick after the upload (the owner, 2026-12-13: nothing is kept on the server after YouTube)
- intermediate render files (_segments, stems, mix wav) as soon as a video is ready
- failed and rejected productions after 1 day (found by the log when the row lost its project id), preview cache
  after 7 days, temp files after 1 day
- logs are capped at 2 MB (the newest half is kept)
A hard budget (AGENCY_DISK_BUDGET_MB, default 8000) stops production and alerts when the work folder grows past it.
Every path is resolved inside the project root before deletion.
"""
from __future__ import annotations

import os
import re
import shutil
import time
from pathlib import Path

from backend.core.paths import resolve_inside

from . import db

ROOT = Path(__file__).resolve().parents[1]
WORK = Path(os.environ.get("STICKFRAME_WORKDIR", ROOT)).resolve()
# 2026-12-13: painted Shorts with kept rejects reached 3,111 MB and production stopped without a word, while the
# server's disk had 334 GB free. 8 GB is still a small share of it.
BUDGET_MB = int(os.environ.get("AGENCY_DISK_BUDGET_MB", "8000"))
SHEETS = WORK / "data" / "sheets"   # 3x4 frame grid per video (~100 KB), last SHEETS_KEEP only
SHEETS_KEEP = 30
DAY = 86400
PROJECT_MEDIA = ("audio", "review", "storyboard", "captions", "publish", "assets", "paintings")
GONE_AFTER = DAY  # failed and rejected media, kept a day so their frames can be checked


def _rm(base: Path, *parts: str) -> int:
    """Delete a file or folder that lies strictly inside WORK; returns bytes freed. Anything else is refused."""
    try:
        p = resolve_inside(base, *parts) if parts else base.resolve()
        if p == WORK:
            return 0
        resolve_inside(WORK, *p.relative_to(WORK).parts)
    except Exception:  # PathSecurityError, or not under WORK at all
        return 0
    if not p.exists():
        return 0
    size = size_of(p)
    if p.is_dir():
        shutil.rmtree(p, ignore_errors=True)
    else:
        try:
            p.unlink()
        except OSError:
            return 0
    return size


def size_of(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    total = 0
    for root, _, files in os.walk(p):
        for f in files:
            try:
                total += (Path(root) / f).stat().st_size
            except OSError:
                pass
    return total


def _safe_pid(pid: str | None) -> str | None:
    return pid if pid and pid.replace("_", "").isalnum() and pid.startswith("prj_") else None


def slim_render(project_id: str, keep: Path) -> int:
    """Right after a final render: keep only final.mp4 (+ small json/captions) of the render that is used."""
    pid = _safe_pid(project_id)
    base = WORK / "renders" / pid if pid else None
    if not base or not base.exists():
        return 0
    keep_dir = keep.resolve().parent
    freed = _rm(base, "_segments")
    for job in base.iterdir():
        if not job.is_dir():
            continue
        if job.resolve() != keep_dir:
            freed += _rm(base, job.name)  # earlier render attempts
            continue
        freed += _rm(job, "stems")
        for f in list(job.glob("*.wav")):
            freed += _rm(job, f.name)
    return freed


def purge_project(project_id: str) -> int:
    pid = _safe_pid(project_id)
    if not pid:
        return 0
    freed = _rm(WORK / "renders", pid)
    for sub in PROJECT_MEDIA:
        freed += _rm(WORK / "projects", pid, sub)
    return freed


def _trim_log(p: Path, cap: int = 2 * 1024 * 1024) -> int:
    try:
        if p.stat().st_size <= cap:
            return 0
        data = p.read_bytes()
        keep = data[-cap // 2:]
        p.write_bytes(keep)
        return len(data) - len(keep)
    except OSError:
        return 0


def _old_files(folder: Path, max_age_s: float) -> int:
    if not folder.exists():
        return 0
    freed, now = 0, time.time()
    for f in folder.rglob("*"):
        try:
            if f.is_file() and now - f.stat().st_mtime > max_age_s:
                freed += _rm(f)
        except OSError:
            pass
    return freed


def sheet_path(video_id: str) -> Path:
    if not re.fullmatch(r"v\d{6,14}", video_id or ""):
        raise ValueError("bad video id")
    SHEETS.mkdir(parents=True, exist_ok=True)
    return resolve_inside(SHEETS, f"{video_id}.jpg")


def _trim_sheets() -> int:
    if not SHEETS.exists():
        return 0
    old = sorted(SHEETS.glob("v*.jpg"), key=lambda f: f.stat().st_mtime)[:-SHEETS_KEEP]
    return sum(_rm(SHEETS, f.name) for f in old)


def sweep() -> dict:
    """Run every tick. Cheap when there is nothing to do."""
    freed = 0
    # uploaded: every time, not only while video_path is set, so media a later step wrote (paintings) goes too
    for v in db.rows("SELECT id, project_id, video_path, thumb_path FROM videos "
                     "WHERE status IN ('scheduled','published','removed') AND project_id IS NOT NULL"):
        freed += purge_project(v["project_id"])
        if v["video_path"] or v["thumb_path"]:
            db.update_video(v["id"], video_path=None, thumb_path=None)
    old = time.time() - GONE_AFTER
    for v in db.rows("SELECT id, project_id FROM videos WHERE status IN ('failed','rejected') AND project_id IS NOT NULL "
                     "AND updated_at < ?", (old,)):
        freed += purge_project(v["project_id"])
        db.update_video(v["id"], project_id=None)
    freed += _sweep_unlinked(old)
    freed += _old_files(WORK / "data" / "cache" / "previews", 7 * DAY)
    freed += _old_files(WORK / "data" / "tmp", DAY)
    freed += _old_files(WORK / "exports", 7 * DAY)
    freed += _trim_sheets()
    for log in (WORK / "logs").glob("*.log"):
        freed += _trim_log(log)
    used = usage_mb()
    if freed:
        db.log("storage", f"freed {freed / 1e6:.1f} MB; work folder now {used:.0f} MB")
    return {"freed_mb": round(freed / 1e6, 1), "used_mb": round(used), "budget_mb": BUDGET_MB}


def _sweep_unlinked(old: float) -> int:
    """Failed videos cut off before their row got a project id still logged "<vid>: project prj_...": find them by
    that line. Only a project this agency's own log ties to a failed or rejected video is touched."""
    gone = {r["id"] for r in db.rows("SELECT id FROM videos WHERE status IN ('failed','rejected') AND project_id IS NULL "
                                     "AND updated_at < ?", (old,))}
    freed = 0
    for r in db.rows("SELECT text FROM log WHERE kind='produce' AND text LIKE '%: project prj_%' AND ts > ?",
                     (time.time() - 14 * DAY,)):
        m = re.match(r"(v\d{6,14}): project (prj_[A-Za-z0-9]+)\b", r["text"] or "")
        if m and m.group(1) in gone:
            freed += purge_project(m.group(2))
    return freed


def usage_mb() -> float:
    total = 0
    for name in ("renders", "projects", "data", "exports", "logs"):
        p = WORK / name
        if p.exists():
            total += size_of(p)
    return total / 1e6


def over_budget() -> bool:
    return usage_mb() > BUDGET_MB
