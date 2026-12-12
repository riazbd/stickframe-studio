"""Episode workflow: ideas -> script -> storyboard -> narration segments, with revisions.

Every saved script/storyboard is a new revision row; approval is explicit. Approving a script
syncs narration segments: changed text invalidates that segment's audio unless it is locked
(locked segments are flagged as mismatched instead of being silently regenerated).
"""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import func, select

from ..audio.narration import estimate_duration
from ..core.ids import iso, new_id, utcnow
from ..core.paths import from_root
from ..database.db import session_scope
from ..database.models import AudioSegment, Episode, Project, Scene, Script, Storyboard
from ..database.repo import log_activity
from ..storyboard import builder
from ..storyboard.schema import SCHEMA_VERSION, SceneSpec, Storyboard as StoryboardModel
from ..content.script_model import ScriptDoc, check_script
from .projects import WorkflowError, require, set_stage


# ---------------------------------------------------------------- ideas
def save_ideas(pid: str, ideas: list[dict], source: str) -> list[dict]:
    with session_scope() as s:
        ep = s.execute(select(Episode).where(Episode.project_id == pid)).scalar_one()
        for it in ideas:
            it["source"] = source
        ep.candidates = ideas
    set_stage(pid, "idea")
    log_activity("ideas", f"{len(ideas)} ideas saved ({source})", pid)
    return ideas


def choose_idea(pid: str, idea: dict) -> dict:
    if not idea.get("title"):
        raise WorkflowError("An idea needs at least a title.")
    with session_scope() as s:
        ep = s.execute(select(Episode).where(Episode.project_id == pid)).scalar_one()
        ep.idea = idea
        ep.title = str(idea["title"])[:300]
        ep.status = "idea_selected"
    set_stage(pid, "idea")
    return idea


# ---------------------------------------------------------------- scripts
def _script_dict(r: Script) -> dict:
    return {"id": r.id, "revision": r.revision, "title": r.title, "hook": r.hook, "doc": r.body, "approved": r.approved,
            "source": r.source, "checks": r.checks, "note": r.note, "created_at": iso(r.created_at)}


def latest_script(pid: str, approved_only: bool = False) -> dict | None:
    with session_scope() as s:
        stmt = select(Script).where(Script.project_id == pid)
        if approved_only:
            stmt = stmt.where(Script.approved.is_(True))
        r = s.execute(stmt.order_by(Script.revision.desc()).limit(1)).scalar_one_or_none()
        return _script_dict(r) if r else None


def script_history(pid: str) -> list[dict]:
    with session_scope() as s:
        return [_script_dict(r) for r in s.execute(select(Script).where(Script.project_id == pid).order_by(Script.revision.desc())).scalars()]


def _previous_texts(pid: str) -> list[str]:
    """Texts of the user's OTHER projects' scripts (originality check against their own catalogue)."""
    with session_scope() as s:
        rows = s.execute(select(Script.body).where(Script.project_id != pid, Script.approved.is_(True))).scalars().all()
    out = []
    for b in rows:
        try:
            out.append(" ".join(seg["text"] for seg in b.get("segments", [])))
        except (AttributeError, KeyError, TypeError):
            continue
    return out[-200:]


def save_script(pid: str, doc: dict, source: str, note: str | None = None, approve: bool = False,
                compare_previous: bool = True) -> dict:
    """compare_previous=False for copies (duplicate/import/restore), whose overlap with the source is expected."""
    proj = require(pid)
    model = ScriptDoc.model_validate(doc)
    st = proj.settings or {}
    checks = check_script(model, proj.format, float(st.get("min_s", 35)), float(st.get("max_s", 55)),
                          _previous_texts(pid) if compare_previous else [])
    with session_scope() as s:
        n = (s.execute(select(func.max(Script.revision)).where(Script.project_id == pid)).scalar_one() or 0) + 1
        r = Script(id=new_id("scr"), project_id=pid, revision=n, title=model.title, hook=model.hook, body=model.model_dump(),
                   approved=False, source=source[:60], checks=checks, note=note)
        s.add(r)
        s.flush()
        out = _script_dict(r)
    set_stage(pid, "script")
    log_activity("script", f"Script revision {out['revision']} saved ({source})", pid)
    if approve:
        out = approve_script(pid, out["id"])
    return out


def approve_script(pid: str, script_id: str) -> dict:
    with session_scope() as s:
        r = s.get(Script, script_id)
        if r is None or r.project_id != pid:
            raise KeyError(script_id)
        if not r.checks.get("passed", True):
            failing = [i["id"] for i in r.checks.get("items", []) if not i["passed"] and i["level"] == "error"]
            raise WorkflowError(f"Fix failing checks before approval: {failing}")
        for other in s.execute(select(Script).where(Script.project_id == pid)).scalars():
            other.approved = other.id == script_id
        doc = dict(r.body)
        out = _script_dict(r)
    sync_segments(pid, doc)
    log_activity("script", f"Script revision {out['revision']} approved", pid)
    return out


def sync_segments(pid: str, doc: dict) -> dict:
    changed, added, removed, mismatched = [], [], [], []
    with session_scope() as s:
        rows = {a.segment_key: a for a in s.execute(select(AudioSegment).where(AudioSegment.project_id == pid)).scalars()}
        keys = []
        for i, seg in enumerate(doc["segments"], start=1):
            key = seg["id"]
            keys.append(key)
            a = rows.get(key)
            if a is None:
                s.add(AudioSegment(id=new_id("aud"), project_id=pid, segment_key=key, sequence=i, speaker=seg.get("speaker", "narrator"),
                                   text=seg["text"], delivery=seg.get("delivery"), estimated_duration=estimate_duration(seg["text"]),
                                   source="none", status="pending", validation={}))
                added.append(key)
                continue
            a.sequence = i
            if a.text != seg["text"] or (a.delivery or None) != (seg.get("delivery") or None):
                if a.locked:
                    a.validation = {**(a.validation or {}), "text_mismatch": True}
                    mismatched.append(key)
                else:
                    a.text, a.delivery = seg["text"], seg.get("delivery")
                    a.estimated_duration = estimate_duration(seg["text"])
                    if a.path:
                        a.status, a.approved = "stale", False
                    changed.append(key)
        for key, a in rows.items():
            if key not in keys:
                s.delete(a)
                removed.append(key)
    return {"added": added, "changed": changed, "removed": removed, "locked_mismatch": mismatched}


# ---------------------------------------------------------------- storyboards
def _sb_dict(r: Storyboard, scenes: list[Scene]) -> dict:
    return {"id": r.id, "revision": r.revision, "schema_version": r.schema_version, "script_id": r.script_id,
            "approved": r.approved, "source": r.source, "validation": r.validation, "created_at": iso(r.created_at),
            "updated_at": iso(r.updated_at),
            "storyboard": {"schema_version": r.schema_version, "style": None, "format": None,
                           "scenes": [sc.data for sc in sorted(scenes, key=lambda x: x.sequence)]}}


def latest_storyboard(pid: str, approved_only: bool = False) -> dict | None:
    proj = require(pid)
    with session_scope() as s:
        stmt = select(Storyboard).where(Storyboard.project_id == pid)
        if approved_only:
            stmt = stmt.where(Storyboard.approved.is_(True))
        r = s.execute(stmt.order_by(Storyboard.revision.desc()).limit(1)).scalar_one_or_none()
        if r is None:
            return None
        scenes = s.execute(select(Scene).where(Scene.storyboard_id == r.id)).scalars().all()
        d = _sb_dict(r, scenes)
    d["storyboard"]["style"], d["storyboard"]["format"] = proj.style_id, proj.format
    return d


def assert_single_style(scene: dict, style_id: str) -> None:
    """Reject a scene labelled with, or using characters/backgrounds of, an engine the project does not use. The retired
    labels (B1, B4, B9) all mean the one cartoon engine, and old cast ids map onto its cast."""
    from ..styles.registry import canonical, get_style
    key = scene.get("scene_id", "scene")
    if scene.get("visual_style") is not None and canonical(scene.get("visual_style")) != canonical(style_id):
        raise WorkflowError(f"{key}: scene style {scene.get('visual_style')} differs from the project style {style_id}. "
                            "Styles are never mixed.")
    vocab = builder.vocabulary(style_id)
    canon = getattr(get_style(style_id), "canonical_character", lambda x: x)
    for c in scene.get("characters", []) or []:
        if c.get("character_id"):
            c["character_id"] = canon(c["character_id"])
        cid = c.get("character_id")
        if cid and cid not in vocab["characters"]:
            raise WorkflowError(f"{key}: character '{cid}' is not part of style {style_id}. Styles are never mixed.")
    tmpl = (scene.get("background") or {}).get("template")
    if tmpl and tmpl not in vocab["backgrounds"]:
        raise WorkflowError(f"{key}: background '{tmpl}' is not part of style {style_id}.")


def save_storyboard(pid: str, data: dict, source: str, finish_rules: bool = True, opening: tuple[str, str] | None = None) -> dict:
    proj = require(pid)
    data = dict(data)
    data["style"], data["format"] = proj.style_id, proj.format
    for sc in data.get("scenes", []):
        assert_single_style(sc, proj.style_id)
        sc["visual_style"] = proj.style_id
    report = None
    if finish_rules:
        if opening is None:
            ep = get_episode(pid)
            idea = ep.get("idea") or {}
            sc0 = latest_script(pid, approved_only=True) or latest_script(pid)
            setup = (idea.get("opening_setup") or (sc0 or {}).get("hook") or "")[:80]
            opening = (setup, idea.get("opening_payoff", ""))
        sc_text = latest_script(pid, approved_only=True) or latest_script(pid) or {}
        narration = {seg.get("id"): seg.get("text", "") for seg in ((sc_text.get("doc") or {}).get("segments") or [])}
        fin = builder.finish(data, proj.style_id, proj.format, *opening, narration=narration)
        data, report = fin["storyboard"], fin["report"]
    else:
        data = StoryboardModel.model_validate(data).model_dump()
    sc_approved = latest_script(pid, approved_only=True)
    with session_scope() as s:
        n = (s.execute(select(func.max(Storyboard.revision)).where(Storyboard.project_id == pid)).scalar_one() or 0) + 1
        r = Storyboard(id=new_id("sbd"), project_id=pid, revision=n, schema_version=SCHEMA_VERSION,
                       script_id=(sc_approved or {}).get("id"), approved=False, source=source[:60], validation=report or {})
        s.add(r)
        s.flush()
        for sc in data["scenes"]:
            s.add(Scene(id=new_id("scn"), storyboard_id=r.id, project_id=pid, scene_key=sc["scene_id"], sequence=sc["sequence"],
                        duration=sc["duration"], data=sc))
        sbid = r.id
    set_stage(pid, "storyboard")
    log_activity("storyboard", f"Storyboard revision {n} saved ({source})", pid)
    out = latest_storyboard(pid)
    assert out and out["id"] == sbid
    return out


def update_scene(pid: str, scene_key: str, scene: dict) -> dict:
    """Studio edits: validate the scene, then write it to the current draft (a new revision if approved)."""
    proj = require(pid)
    scene = dict(scene)
    scene["scene_id"] = scene_key
    assert_single_style(scene, proj.style_id)
    scene["visual_style"] = proj.style_id
    clean = SceneSpec.model_validate(scene).model_dump()
    cur = latest_storyboard(pid)
    if cur is None:
        raise WorkflowError("No storyboard yet")
    if cur["approved"]:
        scenes = [clean if sc["scene_id"] == scene_key else sc for sc in cur["storyboard"]["scenes"]]
        return save_storyboard(pid, {"scenes": scenes}, source="studio-edit", finish_rules=False)
    with session_scope() as s:
        row = s.execute(select(Scene).where(Scene.storyboard_id == cur["id"], Scene.scene_key == scene_key)).scalar_one_or_none()
        if row is None:
            raise KeyError(scene_key)
        row.data = clean
        row.duration = clean["duration"]
        sb = s.get(Storyboard, cur["id"])
        sb.updated_at = utcnow()
    return latest_storyboard(pid)


def set_scenes(pid: str, scenes: list[dict], source: str = "studio-edit") -> dict:
    """Replace the full scene list (add/remove/reorder) as a new draft revision."""
    for i, sc in enumerate(scenes, start=1):
        sc["sequence"] = i
        sc["scene_id"] = sc.get("scene_id") or f"scene_{i:03d}"
    return save_storyboard(pid, {"scenes": scenes}, source=source, finish_rules=False)


def approve_storyboard(pid: str, storyboard_id: str) -> dict:
    with session_scope() as s:
        r = s.get(Storyboard, storyboard_id)
        if r is None or r.project_id != pid:
            raise KeyError(storyboard_id)
        for other in s.execute(select(Storyboard).where(Storyboard.project_id == pid)).scalars():
            other.approved = other.id == storyboard_id
    set_stage(pid, "narration")
    log_activity("storyboard", "Storyboard approved", pid)
    return latest_storyboard(pid, approved_only=True)


def storyboard_history(pid: str) -> list[dict]:
    with session_scope() as s:
        return [{"id": r.id, "revision": r.revision, "approved": r.approved, "source": r.source, "created_at": iso(r.created_at)}
                for r in s.execute(select(Storyboard).where(Storyboard.project_id == pid).order_by(Storyboard.revision.desc())).scalars()]


def get_episode(pid: str) -> dict:
    with session_scope() as s:
        ep = s.execute(select(Episode).where(Episode.project_id == pid)).scalar_one()
        return {"id": ep.id, "title": ep.title, "topic": ep.topic, "pillar": ep.pillar, "idea": ep.idea or {},
                "candidates": ep.candidates or [], "status": ep.status}


# ---------------------------------------------------------------- narration segments
def seg_dict(a: AudioSegment) -> dict:
    return {"id": a.id, "segment_key": a.segment_key, "sequence": a.sequence, "speaker": a.speaker, "text": a.text,
            "delivery": a.delivery, "voice": a.voice, "model": a.model, "path": a.path, "duration": a.duration,
            "estimated_duration": a.estimated_duration, "source": a.source, "status": a.status, "approved": a.approved,
            "locked": a.locked, "validation": a.validation or {}, "error": a.error, "lead_pad": a.lead_pad,
            "gap_after": a.gap_after, "volume_db": a.volume_db, "updated_at": iso(a.updated_at)}


def list_segments(pid: str) -> list[dict]:
    with session_scope() as s:
        return [seg_dict(a) for a in s.execute(select(AudioSegment).where(AudioSegment.project_id == pid)
                                                .order_by(AudioSegment.sequence)).scalars()]


def segments_for_render(pid: str) -> dict[str, dict]:
    out = {}
    for a in list_segments(pid):
        path = None
        if a["path"] and a["status"] != "stale":
            try:
                p = from_root(a["path"])
                path = str(p) if p.exists() else None
            except Exception:  # noqa: BLE001
                path = None
        out[a["segment_key"]] = {"text": a["text"], "path": path, "duration": a["duration"] if path else None,
                                 "estimated_duration": a["estimated_duration"], "lead_pad": a["lead_pad"],
                                 "gap_after": a["gap_after"], "source": a["source"] if path else "none",
                                 "volume_db": a["volume_db"]}
    return out


def update_segment(pid: str, seg_id: str, changes: dict) -> dict:
    with session_scope() as s:
        a = s.get(AudioSegment, seg_id)
        if a is None or a.project_id != pid:
            raise KeyError(seg_id)
        for k in ("voice", "delivery", "lead_pad", "gap_after", "volume_db", "locked", "speaker"):
            if k in changes:
                setattr(a, k, changes[k])
        if "approved" in changes:
            if changes["approved"] and not a.path:
                raise WorkflowError("Generate or import audio before approving this segment.")
            a.approved = bool(changes["approved"])
            a.status = "approved" if a.approved else ("generated" if a.path else a.status)
        if "text" in changes and changes["text"] != a.text:
            if a.locked:
                raise WorkflowError("Segment is locked; unlock it before editing the text.")
            a.text = changes["text"]
            a.estimated_duration = estimate_duration(a.text)
            if a.path:
                a.status, a.approved = "stale", False
        return seg_dict(a)
