"""Weekly off-site backup of the agency's memory (the two SQLite databases, gzipped, ~1 MB) to Google Drive.

Drive storage is not wasted: there is exactly one backup file, updated in place every week (Drive keeps old
revisions only for 30 days). No media is ever uploaded: YouTube is the video archive.
The token has the drive.file scope, so it can only see files this app created.
"""
from __future__ import annotations

import io
import json
import sqlite3
import tarfile
import time
from pathlib import Path

import httpx

from . import db, vault

NAME = "stickframe-agency-backup.tar.gz"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"


def _token() -> str:
    o = vault.drive_oauth()
    if not o:
        raise RuntimeError("DRIVE_OAUTH not configured")
    r = httpx.post(o["token_uri"], data={"client_id": o["client_id"], "client_secret": o["client_secret"],
                                         "refresh_token": o["refresh_token"], "grant_type": "refresh_token"}, timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"Drive token refresh failed ({r.status_code})")
    return r.json()["access_token"]


def _snapshot(paths: list[Path]) -> bytes:
    """Consistent copies through SQLite's backup API (safe while the server is writing), tarred and gzipped."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", compresslevel=9) as tar:
        for p in paths:
            if not p.exists():
                continue
            src = sqlite3.connect(str(p))
            mem = sqlite3.connect(":memory:")
            src.backup(mem)
            src.close()
            data = b"\n".join(line.encode("utf-8") for line in mem.iterdump())
            mem.close()
            info = tarfile.TarInfo(p.stem + ".sql")
            info.size, info.mtime = len(data), int(time.time())
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _related(meta: dict, blob: bytes) -> tuple[bytes, str]:
    boundary = f"sfb{int(time.time() * 1000)}"
    body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta)}\r\n"
            f"--{boundary}\r\nContent-Type: application/gzip\r\n\r\n").encode() + blob + f"\r\n--{boundary}--".encode()
    return body, f"multipart/related; boundary={boundary}"


def run(paths: list[Path]) -> dict:
    blob = _snapshot(paths)
    tok = _token()
    fid = db.kv_get("drive_backup_id")
    r = None
    if fid:
        body, ctype = _related({}, blob)
        r = httpx.patch(f"{UPLOAD}/{fid}", params={"uploadType": "multipart"}, content=body,
                        headers={"Authorization": f"Bearer {tok}", "Content-Type": ctype}, timeout=120)
        if r.status_code == 404:  # deleted by the owner: start a new one
            r = None
    if r is None:
        body, ctype = _related({"name": NAME, "mimeType": "application/gzip"}, blob)
        r = httpx.post(UPLOAD, params={"uploadType": "multipart"}, content=body,
                       headers={"Authorization": f"Bearer {tok}", "Content-Type": ctype}, timeout=120)
    if r.status_code >= 300:
        raise RuntimeError(f"Drive upload failed ({r.status_code})")
    db.kv_set("drive_backup_id", r.json()["id"])
    return {"bytes": len(blob), "file": NAME}


def weekly(paths: list[Path]) -> None:
    week = time.strftime("%G-W%V")
    if db.kv_get("backup_week") == week:
        return
    try:
        out = run(paths)
        db.kv_set("backup_week", week)
        db.log("backup", f"Drive backup updated ({out['bytes'] / 1e3:.0f} KB)")
    except Exception as e:  # never block the channel on a backup
        db.log("backup", f"skipped: {str(e)[:200]}")
