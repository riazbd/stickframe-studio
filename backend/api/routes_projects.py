"""Project workflow routes: projects, ideas, scripts, storyboards/scenes, narration segments, audio tracks, timeline."""
from __future__ import annotations

from fastapi import APIRouter, File, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..animation.timeline import build_timeline
from ..audio import segments_service
from ..captions.engine import build_captions
from ..config.settings import FORMATS
from ..core.ids import new_id
from ..core.paths import from_root
from ..database.db import session_scope
from ..database.models import AudioTrack
from ..jobs.queue import submit
from ..story import projects, workflow
from ..storyboard.builder import vocabulary

router = APIRouter(tags=["projects"])


# ---------------------------------------------------------------- projects
class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    format: str
    style_id: str
    settings: dict = Field(default_factory=dict)


@router.get("/projects")
def list_projects(archived: bool = False, style: str | None = None, format: str | None = None, q: str | None = None):
    return projects.list_projects(archived, style, format, q)


@router.post("/projects")
def create(body: ProjectIn):
    return projects.create_project(body.name, body.format, body.style_id, body.settings)


@router.get("/projects/{pid}")
def get(pid: str):
    p = projects.get_project(pid)
    sc = workflow.latest_script(pid)
    sb = workflow.latest_storyboard(pid)
    segs = workflow.list_segments(pid)
    p["summary"] = {"script": {"id": sc["id"], "revision": sc["revision"], "approved": sc["approved"]} if sc else None,
                    "storyboard": {"id": sb["id"], "revision": sb["revision"], "approved": sb["approved"],
                                   "scenes": len(sb["storyboard"]["scenes"])} if sb else None,
                    "segments": {"total": len(segs), "with_audio": sum(1 for s in segs if s["path"] and s["status"] != "stale"),
                                 "approved": sum(1 for s in segs if s["approved"]),
                                 "synthetic": sum(1 for s in segs if s["source"] == "synthetic-test")}}
    return p


@router.patch("/projects/{pid}")
def patch(pid: str, body: dict):
    return projects.update_project(pid, body)


class DeleteIn(BaseModel):
    confirm_name: str


@router.post("/projects/{pid}/delete")
def delete(pid: str, body: DeleteIn):
    projects.delete_project(pid, body.confirm_name)
    return {"ok": True}


@router.post("/projects/{pid}/duplicate")
def duplicate(pid: str, body: dict | None = None):
    return projects.duplicate_project(pid, (body or {}).get("name"))


class StyleChangeIn(BaseModel):
    style_id: str
    confirm: bool = False


@router.post("/projects/{pid}/style")
def change_style(pid: str, body: StyleChangeIn):
    return projects.change_style(pid, body.style_id, body.confirm)


@router.get("/projects/{pid}/versions")
def versions(pid: str):
    return projects.list_versions(pid)


@router.post("/projects/{pid}/versions")
def snapshot(pid: str, body: dict | None = None):
    return projects.snapshot_version(pid, str((body or {}).get("label") or "Manual snapshot")[:200])


@router.post("/projects/{pid}/versions/{vid}/restore")
def restore(pid: str, vid: str):
    return projects.restore_version(pid, vid)


@router.get("/projects/{pid}/vocabulary")
def vocab(pid: str):
    return vocabulary(projects.get_project(pid)["style_id"])


# ---------------------------------------------------------------- ideas
@router.post("/projects/{pid}/ideas/generate")
def gen_ideas(pid: str, body: dict | None = None):
    projects.require(pid)
    return submit("ai_topics", pid, {k: v for k, v in (body or {}).items() if k in ("topic", "pillar", "audience", "notes")})


class IdeasIn(BaseModel):
    ideas: list[dict]


@router.put("/projects/{pid}/ideas")
def save_ideas(pid: str, body: IdeasIn):
    from ..content.engine import score_idea
    proj = projects.get_project(pid)
    titles = [p["name"] for p in projects.list_projects(include_archived=True) if p["id"] != pid]
    ideas = []
    for it in body.ideas[:20]:
        if not str(it.get("title", "")).strip():
            continue
        it = {k: v for k, v in it.items() if k != "score"}
        it["score"] = score_idea(it, proj["style_id"], proj["format"], titles)
        ideas.append(it)
    return workflow.save_ideas(pid, ideas, "manual")


@router.post("/projects/{pid}/ideas/choose")
def choose_idea(pid: str, body: dict):
    return workflow.choose_idea(pid, body)


# ---------------------------------------------------------------- script
@router.get("/projects/{pid}/script")
def get_script(pid: str):
    return {"latest": workflow.latest_script(pid), "approved": workflow.latest_script(pid, approved_only=True),
            "history": workflow.script_history(pid)}


class ScriptIn(BaseModel):
    doc: dict
    note: str | None = None


@router.post("/projects/{pid}/script")
def save_script(pid: str, body: ScriptIn):
    return workflow.save_script(pid, body.doc, "manual", note=body.note)


@router.post("/projects/{pid}/script/generate")
def gen_script(pid: str):
    projects.require(pid)
    return submit("ai_script", pid, {})


@router.post("/projects/{pid}/script/{sid}/approve")
def approve_script(pid: str, sid: str):
    return workflow.approve_script(pid, sid)


class ReviseIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    instruction: str = Field(min_length=1, max_length=500)


@router.post("/projects/{pid}/script/revise-segment")
def revise(pid: str, body: ReviseIn):
    """Returns an AI suggestion only; the user decides whether to paste it into the script."""
    from ..content.engine import revise_segment
    return revise_segment(projects.get_project(pid)["style_id"], body.text, body.instruction)


# ---------------------------------------------------------------- storyboard
@router.get("/projects/{pid}/storyboard")
def get_storyboard(pid: str):
    return {"latest": workflow.latest_storyboard(pid), "history": workflow.storyboard_history(pid)}


@router.post("/projects/{pid}/storyboard/generate")
def gen_storyboard(pid: str, body: dict | None = None):
    projects.require(pid)
    b = body or {}
    method = "rule" if b.get("method") == "rule" else "ai"
    return submit("ai_storyboard", pid, {"method": method, "opening_setup": b.get("opening_setup"),
                                         "opening_payoff": b.get("opening_payoff")})


class ScenesIn(BaseModel):
    scenes: list[dict]


@router.put("/projects/{pid}/storyboard/scenes")
def set_scenes(pid: str, body: ScenesIn):
    return workflow.set_scenes(pid, body.scenes)


@router.put("/projects/{pid}/storyboard/scenes/{key}")
def update_scene(pid: str, key: str, body: dict):
    return workflow.update_scene(pid, key, body)


@router.post("/projects/{pid}/storyboard/{sbid}/approve")
def approve_storyboard(pid: str, sbid: str):
    return workflow.approve_storyboard(pid, sbid)


# ---------------------------------------------------------------- narration
@router.get("/projects/{pid}/segments")
def segments(pid: str):
    projects.require(pid)
    return workflow.list_segments(pid)


@router.patch("/projects/{pid}/segments/{seg_id}")
def patch_segment(pid: str, seg_id: str, body: dict):
    return workflow.update_segment(pid, seg_id, body)


class GenIn(BaseModel):
    voice: str | None = None
    model: str | None = None


@router.post("/projects/{pid}/segments/{seg_id}/generate")
def generate_segment(pid: str, seg_id: str, body: GenIn):
    return segments_service.generate(pid, seg_id, body.voice, body.model)


@router.post("/projects/{pid}/segments/generate-all")
def generate_all(pid: str, body: dict | None = None):
    projects.require(pid)
    b = body or {}
    return submit("tts_batch", pid, {"voice": b.get("voice"), "model": b.get("model"), "regenerate": bool(b.get("regenerate")),
                                     "segment_ids": b.get("segment_ids")}, priority=50)


@router.post("/projects/{pid}/segments/{seg_id}/import")
async def import_segment(pid: str, seg_id: str, file: UploadFile = File(...)):
    data = await file.read(segments_service.MAX_IMPORT_BYTES + 1)
    return segments_service.import_file(pid, seg_id, data, file.filename or "audio.wav")


@router.post("/projects/{pid}/segments/{seg_id}/placeholder")
def placeholder(pid: str, seg_id: str):
    return segments_service.placeholder(pid, seg_id)


@router.get("/projects/{pid}/segments/{seg_id}/audio")
def segment_audio(pid: str, seg_id: str, original: bool = False):
    from ..database.models import AudioSegment
    with session_scope() as s:
        a = s.get(AudioSegment, seg_id)
        if a is None or a.project_id != pid:
            raise KeyError(seg_id)
        rel = a.original_path if original and a.original_path else a.path
    if not rel:
        raise KeyError("no audio")
    return FileResponse(from_root(rel), media_type="audio/wav")


# ---------------------------------------------------------------- audio tracks
TRACK_FIELDS = ("name", "start", "duration", "trim_start", "volume_db", "fade_in", "fade_out", "duck", "loop", "muted", "scene_key")


def _track_dict(t: AudioTrack) -> dict:
    return {"id": t.id, "kind": t.kind, "name": t.name, "source": t.source, "auto": t.auto,
            **{k: getattr(t, k) for k in TRACK_FIELDS}}


@router.get("/projects/{pid}/tracks")
def tracks(pid: str):
    with session_scope() as s:
        return [_track_dict(t) for t in s.execute(select(AudioTrack).where(AudioTrack.project_id == pid)).scalars()]


class TrackIn(BaseModel):
    kind: str
    name: str = ""
    source: dict
    start: float = 0.0
    duration: float | None = None
    volume_db: float = 0.0
    fade_in: float = 0.0
    fade_out: float = 0.0
    duck: bool = True
    loop: bool = False


@router.post("/projects/{pid}/tracks")
def add_track(pid: str, body: TrackIn):
    from ..audio import synth
    projects.require(pid)
    if body.kind not in ("music", "sfx", "ambience"):
        raise ValueError("kind must be music, sfx or ambience")
    src = body.source
    if src.get("type") == "procedural":
        ok = {"music": {"light", "tension", "tiptoe"}, "sfx": set(synth.SFX), "ambience": set(synth.AMBIENCES)}[body.kind]
        if src.get("id") not in ok:
            raise ValueError(f"Unknown procedural {body.kind}: {src.get('id')}")
        src = {"type": "procedural", "id": src["id"], ("profile" if body.kind == "music" else "name"): src["id"]}
    elif src.get("type") == "file":
        from ..database.models import Asset, AssetLicense
        with session_scope() as s:
            a = s.get(Asset, src.get("asset_id", ""))
            if a is None or a.kind not in ("music", "sfx"):
                raise ValueError("Unknown audio asset")
            lic = s.execute(select(AssetLicense).where(AssetLicense.asset_id == a.id)).scalars().first()
            if lic is None or not lic.verified:
                raise ValueError("This file has no confirmed license; it cannot be used in a video.")
            src = {"type": "file", "asset_id": a.id, "path": a.path}
    else:
        raise ValueError("source.type must be procedural or file")
    if not (-40 <= body.volume_db <= 12) or body.start < 0:
        raise ValueError("volume_db must be within -40..12 and start >= 0")
    with session_scope() as s:
        t = AudioTrack(id=new_id("trk"), project_id=pid, kind=body.kind, name=body.name or str(src.get("id") or "file"),
                       source=src, start=body.start, duration=body.duration, volume_db=body.volume_db, fade_in=body.fade_in,
                       fade_out=body.fade_out, duck=body.duck, loop=body.loop, auto=False)
        s.add(t)
        s.flush()
        return _track_dict(t)


@router.patch("/projects/{pid}/tracks/{tid}")
def patch_track(pid: str, tid: str, body: dict):
    with session_scope() as s:
        t = s.get(AudioTrack, tid)
        if t is None or t.project_id != pid:
            raise KeyError(tid)
        for k in TRACK_FIELDS:
            if k in body:
                setattr(t, k, body[k])
        return _track_dict(t)


@router.delete("/projects/{pid}/tracks/{tid}")
def delete_track(pid: str, tid: str):
    with session_scope() as s:
        t = s.get(AudioTrack, tid)
        if t is None or t.project_id != pid:
            raise KeyError(tid)
        s.delete(t)
    return {"ok": True}


# ---------------------------------------------------------------- timeline + captions preview
@router.get("/projects/{pid}/timeline")
def timeline(pid: str):
    proj = projects.get_project(pid)
    sb = workflow.latest_storyboard(pid)
    if sb is None:
        return {"timeline": None, "captions": []}
    segs = workflow.segments_for_render(pid)
    tl = build_timeline(sb["storyboard"]["scenes"], segs, FORMATS[proj["format"]])
    disabled = [(sc["_start"], sc["_start"] + sc["duration"]) for sc in tl.scenes if not sc.get("caption", {}).get("enabled", True)]
    cues = build_captions(tl.placements, segs, proj["format"], disabled)
    return {"timeline": tl.to_dict(), "captions": [c.to_dict() for c in cues]}



# ---------------------------------------------------------------- export / import
@router.post("/projects/{pid}/export")
def export_project(pid: str):
    from ..story.portable import export_project as ex
    return ex(pid)


@router.post("/projects/import")
async def import_project(file: UploadFile = File(...)):
    from ..story.portable import MAX_ZIP, import_project as im
    data = await file.read(MAX_ZIP + 1)
    return im(data)
