"""Projects: creation (with a style snapshot), listing, settings, style changes, versions, deletion."""
from __future__ import annotations

import shutil

from sqlalchemy import delete, func, select

from ..config.settings import FORMATS
from ..core.ids import iso, new_id
from ..core.paths import RENDERS_DIR, project_dir, resolve_inside
from ..database.db import session_scope
from ..database.models import (AudioSegment, AudioTrack, Caption, Episode, Project, ProjectVersion, PublishingPackage,
                               QualityReport, RenderJob, RenderOutput, ReviewRecord, Scene, Script, Storyboard)
from ..database.repo import log_activity
from ..styles.registry import get_style
from ..styles.style_schema import snapshot

STAGES = ["created", "idea", "script", "storyboard", "narration", "preview", "final", "review", "publish"]


class WorkflowError(ValueError):
    pass


def _proj_dict(p: Project) -> dict:
    return {"id": p.id, "name": p.name, "format": p.format, "style_id": p.style_id, "style_version": p.style_version,
            "stage": p.stage, "status": p.status, "archived": p.archived, "settings": p.settings or {},
            "approved_characters": p.approved_characters or [], "typography": p.typography or {}, "colors": p.colors or {},
            "quality_requirements": p.quality_requirements or {}, "origin": p.origin,
            "created_at": iso(p.created_at), "updated_at": iso(p.updated_at)}


def create_project(name: str, fmt: str, style_id: str, settings: dict | None = None, origin: str = "user",
                   project_id: str | None = None) -> dict:
    if fmt not in FORMATS:
        raise WorkflowError("format must be 'short' or 'long'")
    style = get_style(style_id)
    spec = FORMATS[fmt]
    st = dict(settings or {})
    st.setdefault("min_s", spec.default_min_s)
    st.setdefault("max_s", spec.default_max_s)
    st.setdefault("language", "en")
    st["style_variant"] = style.with_variant(st.get("style_variant") or "").variant
    pid = project_id or new_id("prj")
    snap = snapshot(style)
    cfg = style.config()
    with session_scope() as s:
        p = Project(id=pid, name=name.strip()[:200] or "Untitled", format=fmt, style_id=style.info.id, style_version=style.info.version,
                    style_config={"snapshot": snap.model_dump(mode="json"), "config": cfg}, stage="created", status="draft", settings=st,
                    approved_characters=list(style.characters()), typography=cfg.get("typography", {}),
                    colors=cfg.get("palette", {}), quality_requirements={"max_static_seconds": style.max_static_seconds,
                                                                         "review_criteria": [c["id"] for c in style.visual_review_criteria()]},
                    origin=origin)
        s.add(p)
        s.flush()  # parent row first: no ORM relationships, so FK order is explicit
        s.add(Episode(id=new_id("epi"), project_id=pid, title=name.strip()[:300] or "Untitled", topic=st.get("topic"),
                      pillar=st.get("pillar"), idea={}, candidates=[], status="draft"))
        s.flush()
        out = _proj_dict(p)
    project_dir(pid)
    log_activity("project", f"Created {fmt} project '{name}' in style {style_id}", pid)
    return out


def list_projects(include_archived: bool = False, style: str | None = None, fmt: str | None = None, q: str | None = None) -> list[dict]:
    with session_scope() as s:
        stmt = select(Project).order_by(Project.updated_at.desc())
        if not include_archived:
            stmt = stmt.where(Project.archived.is_(False))
        if style:
            stmt = stmt.where(Project.style_id == style)
        if fmt:
            stmt = stmt.where(Project.format == fmt)
        rows = s.execute(stmt).scalars().all()
        out = []
        for p in rows:
            if q and q.lower() not in p.name.lower():
                continue
            d = _proj_dict(p)
            d["outputs"] = s.execute(select(func.count(RenderOutput.id)).where(RenderOutput.project_id == p.id)).scalar_one()
            out.append(d)
        return out


def get_project(pid: str) -> dict:
    with session_scope() as s:
        p = s.get(Project, pid)
        if p is None:
            raise KeyError(pid)
        d = _proj_dict(p)
        ep = s.execute(select(Episode).where(Episode.project_id == pid)).scalar_one_or_none()
        d["episode"] = {"id": ep.id, "title": ep.title, "topic": ep.topic, "pillar": ep.pillar, "idea": ep.idea or {},
                        "candidates": ep.candidates or [], "status": ep.status} if ep else None
        d["style_snapshot"] = (p.style_config or {}).get("snapshot")
    d["stage_index"] = STAGES.index(d["stage"]) if d["stage"] in STAGES else 0
    d["stages"] = STAGES
    return d


def require(pid: str) -> Project:
    with session_scope() as s:
        p = s.get(Project, pid)
        if p is None:
            raise KeyError(pid)
        s.expunge(p)
        return p


def update_project(pid: str, changes: dict) -> dict:
    with session_scope() as s:
        p = s.get(Project, pid)
        if p is None:
            raise KeyError(pid)
        if "name" in changes and str(changes["name"]).strip():
            p.name = str(changes["name"]).strip()[:200]
        if "settings" in changes and isinstance(changes["settings"], dict):
            st = dict(p.settings or {})
            if "style_variant" in changes["settings"]:
                st["style_variant"] = get_style(p.style_id).with_variant(str(changes["settings"]["style_variant"] or "")).variant
            for k, v in changes["settings"].items():
                if k in ("topic", "pillar", "audience", "language", "min_s", "max_s", "voice", "delivery", "music_profile",
                         "music_volume_db", "auto_sfx", "auto_ambience", "burn_captions", "notes", "storyboard_notes", "tts_model",
                         "premise", "provider", "working_title", "host"):
                    st[k] = v
            if "treatment" in changes["settings"]:
                from ..rendering.treatment import valid
                look = valid(changes["settings"]["treatment"])
                if look:
                    st["treatment"] = look
                else:
                    st.pop("treatment", None)
            p.settings = st
        if "archived" in changes:
            p.archived = bool(changes["archived"])
        if "status" in changes and changes["status"] in ("draft", "completed"):
            p.status = changes["status"]
        out = _proj_dict(p)
    return out


def set_stage(pid: str, stage: str, only_forward: bool = True) -> None:
    with session_scope() as s:
        p = s.get(Project, pid)
        if p is None:
            return
        if not only_forward or STAGES.index(stage) > STAGES.index(p.stage if p.stage in STAGES else "created"):
            p.stage = stage


def change_style(pid: str, new_style: str, confirm: bool) -> dict:
    """Styles are never mixed: switching re-snapshots the style and un-approves style-specific work."""
    if not confirm:
        raise WorkflowError("Changing the style requires confirmation: storyboards must be rebuilt in the new style.")
    style = get_style(new_style)
    snapshot_version(pid, f"Before style change to {new_style}")
    with session_scope() as s:
        p = s.get(Project, pid)
        if p is None:
            raise KeyError(pid)
        if p.style_id == style.info.id:
            return _proj_dict(p)
        old = p.style_id
        cfg = style.config()
        p.style_id, p.style_version = style.info.id, style.info.version
        p.style_config = {"snapshot": snapshot(style).model_dump(mode="json"), "config": cfg}
        p.approved_characters = list(style.characters())
        p.typography, p.colors = cfg.get("typography", {}), cfg.get("palette", {})
        p.quality_requirements = {"max_static_seconds": style.max_static_seconds,
                                  "review_criteria": [c["id"] for c in style.visual_review_criteria()]}
        for sb in s.execute(select(Storyboard).where(Storyboard.project_id == pid)).scalars():
            sb.approved = False
        if p.stage in ("storyboard", "narration", "preview", "final", "review", "publish"):
            p.stage = "script"
        out = _proj_dict(p)
    log_activity("project", f"Style changed {old} -> {new_style}; storyboard must be rebuilt", pid)
    return out


def snapshot_version(pid: str, label: str) -> dict:
    from .workflow import latest_script, latest_storyboard  # local import avoids a cycle
    proj = get_project(pid)
    sc = latest_script(pid)
    sb = latest_storyboard(pid)
    with session_scope() as s:
        n = (s.execute(select(func.max(ProjectVersion.version_no)).where(ProjectVersion.project_id == pid)).scalar_one() or 0) + 1
        segs = [{"segment_key": a.segment_key, "text": a.text, "voice": a.voice, "path": a.path, "duration": a.duration,
                 "source": a.source, "approved": a.approved, "locked": a.locked}
                for a in s.execute(select(AudioSegment).where(AudioSegment.project_id == pid).order_by(AudioSegment.sequence)).scalars()]
        v = ProjectVersion(id=new_id("ver"), project_id=pid, version_no=n, label=label[:200],
                           snapshot={"project": proj, "script": sc, "storyboard": sb, "segments": segs})
        s.add(v)
    log_activity("version", f"Saved version {n}: {label}", pid)
    return {"version_no": n, "label": label}


def list_versions(pid: str) -> list[dict]:
    with session_scope() as s:
        rows = s.execute(select(ProjectVersion).where(ProjectVersion.project_id == pid).order_by(ProjectVersion.version_no.desc())).scalars()
        return [{"id": v.id, "version_no": v.version_no, "label": v.label, "created_at": iso(v.created_at),
                 "has_script": bool(v.snapshot.get("script")), "has_storyboard": bool(v.snapshot.get("storyboard"))} for v in rows]


def restore_version(pid: str, version_id: str) -> dict:
    from .workflow import save_script, save_storyboard
    with session_scope() as s:
        v = s.get(ProjectVersion, version_id)
        if v is None or v.project_id != pid:
            raise KeyError(version_id)
        snap = dict(v.snapshot)
    snapshot_version(pid, f"Before restoring version {snap.get('project', {}).get('name', '')}")
    if snap.get("script"):
        save_script(pid, snap["script"]["doc"], source=f"restored:{version_id}", compare_previous=False)
    if snap.get("storyboard"):
        save_storyboard(pid, snap["storyboard"]["storyboard"], source=f"restored:{version_id}", finish_rules=False)
    log_activity("version", "Restored a saved version", pid)
    return get_project(pid)


def delete_project(pid: str, confirm_name: str) -> None:
    p = require(pid)
    if confirm_name.strip() != p.name:
        raise WorkflowError("Type the project name exactly to delete it.")
    with session_scope() as s:
        for model in (Scene, Storyboard, Script, AudioSegment, AudioTrack, Caption, RenderOutput, QualityReport, ReviewRecord,
                      PublishingPackage, ProjectVersion, Episode):
            s.execute(delete(model).where(model.project_id == pid))
        s.execute(delete(RenderJob).where(RenderJob.project_id == pid))
        s.execute(delete(Project).where(Project.id == pid))
    for base in (project_dir(pid), resolve_inside(RENDERS_DIR, pid)):
        if base.exists():
            shutil.rmtree(base, ignore_errors=True)
    log_activity("project", f"Deleted project '{p.name}'")


def duplicate_project(pid: str, name: str | None = None) -> dict:
    from .workflow import latest_script, latest_storyboard, save_script, save_storyboard
    src = get_project(pid)
    new = create_project(name or f"{src['name']} (copy)", src["format"], src["style_id"], src["settings"])
    sc = latest_script(pid)
    if sc:
        save_script(new["id"], sc["doc"], source=f"copied:{pid}", compare_previous=False)
    sb = latest_storyboard(pid)
    if sb:
        save_storyboard(new["id"], sb["storyboard"], source=f"copied:{pid}", finish_rules=False)
    return get_project(new["id"])
