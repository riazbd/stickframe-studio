"""Project export/import as a .zip (JSON manifest + narration audio + imported audio-track files).

Import never trusts archive paths: only manifest-listed member names of the form `audio/<safe name>`
are extracted, each re-validated, size-limited and written inside the new project's folder.
"""
from __future__ import annotations

import io
import json
import time
import zipfile
from pathlib import PurePosixPath

from sqlalchemy import select

from ..core.ids import new_id
from ..core.paths import EXPORTS_DIR, from_root, project_dir, rel_to_root, resolve_inside, safe_filename
from ..database.db import session_scope
from ..database.models import AudioSegment, AudioTrack
from ..database.repo import log_activity
from . import projects, workflow

FORMAT = "stickframe-project"
VERSION = 1
MAX_ZIP = 400 * 1024 * 1024
MAX_MEMBER = 160 * 1024 * 1024


def export_project(pid: str) -> dict:
    proj = projects.get_project(pid)
    sc = workflow.latest_script(pid)
    sb = workflow.latest_storyboard(pid)
    segs = workflow.list_segments(pid)
    with session_scope() as s:
        tracks = [{"kind": t.kind, "name": t.name, "source": t.source, "start": t.start, "duration": t.duration,
                   "volume_db": t.volume_db, "fade_in": t.fade_in, "fade_out": t.fade_out, "duck": t.duck, "loop": t.loop,
                   "muted": t.muted} for t in s.execute(select(AudioTrack).where(AudioTrack.project_id == pid)).scalars()
                  if (t.source or {}).get("type") == "procedural"]
    name = safe_filename(f"{proj['name']}_{time.strftime('%Y%m%d-%H%M%S')}", "project") + ".sfproj.zip"
    out = resolve_inside(EXPORTS_DIR, name)
    out.parent.mkdir(parents=True, exist_ok=True)
    manifest_segs = []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for sg in segs:
            member = None
            if sg["path"]:
                try:
                    src = from_root(sg["path"])
                    if src.exists():
                        member = f"audio/{safe_filename(sg['segment_key'])}.wav"
                        z.write(src, member)
                except Exception:  # noqa: BLE001
                    member = None
            manifest_segs.append({k: sg[k] for k in ("segment_key", "sequence", "speaker", "text", "delivery", "voice", "model",
                                                     "duration", "source", "status", "approved", "locked", "lead_pad",
                                                     "gap_after", "volume_db")} | {"file": member})
        manifest = {"format": FORMAT, "version": VERSION, "exported_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "project": {k: proj[k] for k in ("name", "format", "style_id", "style_version", "settings")},
                    "episode": proj.get("episode"), "script": sc and {"doc": sc["doc"], "approved": sc["approved"]},
                    "storyboard": sb and {"scenes": sb["storyboard"]["scenes"], "approved": sb["approved"]},
                    "segments": manifest_segs, "tracks": tracks}
        z.writestr("manifest.json", json.dumps(manifest, indent=1, ensure_ascii=False))
    log_activity("project", f"Exported project to {out.name}", pid)
    return {"path": rel_to_root(out), "file": out.name}


def import_project(data: bytes) -> dict:
    if len(data) > MAX_ZIP:
        raise ValueError("Archive larger than 400 MB")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise ValueError("Not a zip archive") from e
    with z:
        try:
            m = json.loads(z.read("manifest.json").decode("utf-8"))
        except KeyError as e:
            raise ValueError("Missing manifest.json - not a StickFrame project export") from e
        if m.get("format") != FORMAT or int(m.get("version", 0)) > VERSION:
            raise ValueError("Unsupported project export format")
        pm = m["project"]
        new = projects.create_project(f"{pm['name']} (imported)", pm["format"], pm["style_id"], pm.get("settings") or {})
        pid = new["id"]
        warn = []
        if pm.get("style_version") != new["style_version"]:
            warn.append(f"Exported with style {pm['style_id']} v{pm.get('style_version')}; now using v{new['style_version']}.")
        ep = m.get("episode") or {}
        if ep.get("idea"):
            workflow.choose_idea(pid, ep["idea"])
        if ep.get("candidates"):
            workflow.save_ideas(pid, ep["candidates"], "imported")
        if m.get("script"):
            sc = workflow.save_script(pid, m["script"]["doc"], "imported", compare_previous=False)
            if m["script"].get("approved"):
                try:
                    workflow.approve_script(pid, sc["id"])
                except Exception as e:  # noqa: BLE001
                    warn.append(f"Script not re-approved: {e}")
                    workflow.sync_segments(pid, m["script"]["doc"])
            else:
                workflow.sync_segments(pid, m["script"]["doc"])
        if m.get("storyboard"):
            sb = workflow.save_storyboard(pid, {"scenes": m["storyboard"]["scenes"]}, "imported", finish_rules=False)
            if m["storyboard"].get("approved"):
                workflow.approve_storyboard(pid, sb["id"])
        names = set(z.namelist())
        adir = project_dir(pid) / "audio" / "narration"
        adir.mkdir(parents=True, exist_ok=True)
        by_key = {sg["segment_key"]: sg for sg in m.get("segments", [])}
        with session_scope() as s:
            for a in s.execute(select(AudioSegment).where(AudioSegment.project_id == pid)).scalars():
                sg = by_key.get(a.segment_key)
                if not sg:
                    continue
                for k in ("voice", "model", "lead_pad", "gap_after", "volume_db", "speaker"):
                    if sg.get(k) is not None:
                        setattr(a, k, sg[k])
                member = sg.get("file")
                if not member or member not in names:
                    continue
                pp = PurePosixPath(member)
                if pp.parts[0] != "audio" or len(pp.parts) != 2 or pp.name != safe_filename(pp.name) or pp.suffix != ".wav":
                    warn.append(f"Skipped unsafe archive member {member!r}")
                    continue
                info = z.getinfo(member)
                if info.file_size > MAX_MEMBER:
                    warn.append(f"Skipped oversized member {member!r}")
                    continue
                dst = resolve_inside(adir, pp.name)
                dst.write_bytes(z.read(member))
                if sg.get("text") != a.text:
                    warn.append(f"{a.segment_key}: audio text differs from the script; marked stale")
                    a.path, a.status, a.approved = rel_to_root(dst), "stale", False
                else:
                    a.path, a.duration, a.source = rel_to_root(dst), sg.get("duration"), sg.get("source") or "imported"
                    a.status = "approved" if sg.get("approved") else "generated"
                    a.approved, a.locked = bool(sg.get("approved")), bool(sg.get("locked"))
            for t in m.get("tracks", []):
                if (t.get("source") or {}).get("type") != "procedural" or t.get("kind") not in ("music", "sfx", "ambience"):
                    continue
                s.add(AudioTrack(id=new_id("trk"), project_id=pid, kind=t["kind"], name=str(t.get("name", ""))[:200],
                                 source=t["source"], start=float(t.get("start", 0)), duration=t.get("duration"),
                                 volume_db=float(t.get("volume_db", 0)), fade_in=float(t.get("fade_in", 0)),
                                 fade_out=float(t.get("fade_out", 0)), duck=bool(t.get("duck", True)), loop=bool(t.get("loop", False)),
                                 muted=bool(t.get("muted", False)), auto=False))
    log_activity("project", "Imported project archive" + (f" ({len(warn)} warning(s))" if warn else ""), pid)
    return {"project": projects.get_project(pid), "warnings": warn}
