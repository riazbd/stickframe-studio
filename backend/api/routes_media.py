"""Media routes: render jobs, outputs and files, Animation Studio frames, asset library, review,
publishing package and analytics."""
from __future__ import annotations

import dataclasses
import io
import threading
from collections import OrderedDict

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, Response
from PIL import Image
from pydantic import BaseModel
from sqlalchemy import select

from ..analytics import service as analytics
from ..assets import library
from ..config.settings import FORMATS
from ..core.ids import iso
from ..core.paths import CACHE_DIR, assert_allowed, from_root, project_dir, rel_to_root
from ..database.db import session_scope
from ..database.models import Character, Pose, QualityReport, RenderOutput
from ..jobs import queue
from ..review import service as review
from ..story import projects, workflow
from ..styles.registry import get_style, style_for

router = APIRouter(tags=["media"])

MEDIA_TYPES = {".mp4": "video/mp4", ".wav": "audio/wav", ".png": "image/png", ".jpg": "image/jpeg", ".srt": "text/plain",
               ".vtt": "text/vtt", ".md": "text/markdown", ".json": "application/json", ".txt": "text/plain"}


# ---------------------------------------------------------------- jobs
class RenderIn(BaseModel):
    mode: str  # preview / opening / final / scene
    scene_id: str | None = None
    priority: int = 100


@router.post("/projects/{pid}/render")
def render(pid: str, body: RenderIn):
    projects.require(pid)
    if body.mode not in ("preview", "opening", "final", "scene", "film"):
        raise ValueError("mode must be preview, opening, final, scene or film")
    if body.mode == "scene" and not body.scene_id:
        raise ValueError("scene_id is required for a scene preview")
    if body.mode in ("final", "film"):
        segs = workflow.list_segments(pid)
        missing = [s["segment_key"] for s in segs if not s["path"] or s["status"] == "stale"]
        if missing:
            raise ValueError(f"Final render needs narration for every segment. Missing: {missing[:8]}")
    params = {"scene_id": body.scene_id} if body.scene_id else {}
    if body.mode == "final":
        from ..film.job import engine
        if engine() == "film":   # the retired puppet renderer makes a final only when the owner switches back to it
            return queue.submit("render_film", pid, {}, priority=max(1, min(1000, body.priority)))
    return queue.submit(f"render_{body.mode}", pid, params, priority=max(1, min(1000, body.priority)))


@router.get("/jobs")
def jobs(project_id: str | None = None, state: str | None = None, limit: int = 200):
    return queue.list_jobs(project_id, [s for s in (state or "").split(",") if s] or None, min(limit, 500))


@router.get("/jobs/{jid}")
def job(jid: str):
    return queue.get_job(jid)


class JobActionIn(BaseModel):
    priority: int | None = None


@router.post("/jobs/{jid}/{act}")
def job_action(jid: str, act: str, body: JobActionIn | None = None):
    return queue.action(jid, act, (body or JobActionIn()).priority)


# ---------------------------------------------------------------- outputs + files
def _out_dict(o: RenderOutput, qc: QualityReport | None) -> dict:
    return {"id": o.id, "job_id": o.job_id, "project_id": o.project_id, "kind": o.kind, "path": o.path, "sha256": o.sha256,
            "meta": o.meta or {}, "created_at": iso(o.created_at),
            "qc": {"id": qc.id, "passed": qc.technical_passed, "technical": qc.technical, "report_path": qc.report_path,
                   "style_checks": qc.style_checks} if qc else None}


@router.get("/projects/{pid}/outputs")
def outputs(pid: str):
    with session_scope() as s:
        outs = s.execute(select(RenderOutput).where(RenderOutput.project_id == pid).order_by(RenderOutput.created_at.desc())).scalars().all()
        res = []
        for o in outs:
            qc = s.execute(select(QualityReport).where(QualityReport.render_output_id == o.id)).scalars().first()
            res.append(_out_dict(o, qc))
        return res


@router.get("/files")
def files(path: str, download: bool = False):
    """Serves a file by its stored (root-relative) path, confined to the allowed data folders."""
    p = assert_allowed(from_root(path))
    if not p.is_file():
        raise KeyError(path)
    mt = MEDIA_TYPES.get(p.suffix.lower(), "application/octet-stream")
    return FileResponse(p, media_type=mt, filename=p.name if download else None)


@router.get("/waveform")
def waveform(path: str, n: int = 600):
    """Peak envelope of an audio file (for the Audio Studio waveform), cached next to the data folder."""
    import json
    import numpy as np
    from ..audio.audio_io import load_any
    from ..core.ids import sha256_text
    src = assert_allowed(from_root(path))
    if not src.is_file():
        raise KeyError(path)
    n = max(50, min(4000, int(n)))
    st = src.stat()
    cache = CACHE_DIR / "waveforms" / f"{sha256_text(f'{src}|{st.st_size}|{st.st_mtime}|{n}')[:24]}.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    x = load_any(src)
    mono = np.abs(x if x.ndim == 1 else x.mean(axis=1))
    sr = 48000
    dur = len(mono) / sr
    if len(mono) == 0:
        peaks = [0.0] * n
    else:
        edges = np.linspace(0, len(mono), n + 1).astype(int)
        peaks = [float(mono[a:b].max()) if b > a else 0.0 for a, b in zip(edges[:-1], edges[1:])]
    out = {"duration": dur, "peaks": [round(p, 4) for p in peaks]}
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out), encoding="utf-8")
    return out


# ---------------------------------------------------------------- Animation Studio
_renderers: OrderedDict[tuple, object] = OrderedDict()
_rlock = threading.Lock()


def _scene_renderer(pid: str, scene_id: str, width: int, captions: bool):
    from ..animation.timeline import build_timeline
    from ..captions.engine import CaptionDrawer, build_captions
    from ..rendering.compositor import SceneRenderer
    proj = projects.get_project(pid)
    sb = workflow.latest_storyboard(pid)
    if sb is None:
        raise KeyError("storyboard")
    segs = workflow.segments_for_render(pid)
    spec = FORMATS[proj["format"]]
    tl = build_timeline(sb["storyboard"]["scenes"], segs, spec)
    sc = next((s for s in tl.scenes if s["scene_id"] == scene_id), None)
    if sc is None:
        raise KeyError(scene_id)
    from ..painting.service import attach
    sc = attach(pid, [sc], proj["style_id"], proj["format"])[0]
    key = (pid, sb["id"], sb["updated_at"], scene_id, width, captions, sc["duration"], sc["_start"],
           (sc["background"].get("painting") or {}).get("id"), str((sc["background"].get("painting") or {}).get("floor")))
    with _rlock:
        if key in _renderers:
            _renderers.move_to_end(key)
            return _renderers[key], sc
    style = style_for(proj)
    drawer = None
    if captions:
        cues = build_captions(tl.placements, segs, proj["format"])
        drawer = CaptionDrawer(cues, style, proj["format"], spec.width, spec.height)
    r = SceneRenderer(sc, style, proj["format"], out_w=width, fps=spec.fps, scene_start=sc["_start"], caption_drawer=drawer,
                      preview=True)
    with _rlock:
        _renderers[key] = r
        while len(_renderers) > 6:
            _renderers.popitem(last=False)
    return r, sc


@router.get("/projects/{pid}/studio/frame")
def studio_frame(pid: str, scene_id: str, t: float = 0.0, w: int = 540, captions: bool = True):
    w = max(160, min(1920, int(w))) // 2 * 2
    r, sc = _scene_renderer(pid, scene_id, w, captions)
    t = max(0.0, min(float(t), sc["duration"] - 1e-3))
    img = r.render(t, int(round((sc["_start"] + t) * r.fps)))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/projects/{pid}/studio/state")
def studio_state(pid: str, scene_id: str, t: float = 0.0):
    r, sc = _scene_renderer(pid, scene_id, 320, False)
    t = max(0.0, min(float(t), sc["duration"] - 1e-3))
    st = r.state(t, int(round(t * r.fps)))
    d = dataclasses.asdict(st)
    return {"scene_id": scene_id, "t": t, "duration": sc["duration"], "start": sc["_start"], "state": d,
            "motion": r.rt.local_motion_profile(0.5) if hasattr(r, "rt") else None}


@router.get("/projects/{pid}/studio/sheet")
def studio_sheet(pid: str, scene_id: str, n: int = 8):
    from ..quality.contact_sheet import scene_sheet
    r, sc = _scene_renderer(pid, scene_id, 360, True)
    n = max(2, min(16, n))
    img = scene_sheet(r, None, n, 4, f"{scene_id}  ({sc['duration']:.1f}s)")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return Response(buf.getvalue(), media_type="image/jpeg")


# ---- draft-based studio endpoints (render exactly what the editor holds, before it is saved)
_draft_renderers: OrderedDict[str, object] = OrderedDict()


def _studio_context(pid: str, scene_id: str):
    from ..animation.timeline import build_timeline
    proj = projects.get_project(pid)
    sb = workflow.latest_storyboard(pid)
    if sb is None:
        raise KeyError("storyboard")
    segs = workflow.segments_for_render(pid)
    spec = FORMATS[proj["format"]]
    tl = build_timeline(sb["storyboard"]["scenes"], segs, spec)
    sc = next((s for s in tl.scenes if s["scene_id"] == scene_id), None)
    if sc is None:
        raise KeyError(scene_id)
    return proj, sb, segs, spec, tl, sc


@router.get("/projects/{pid}/studio/scene")
def studio_scene(pid: str, scene_id: str):
    """The scene as it will render (retimed to the measured narration) plus everything synced to it."""
    from ..captions.engine import build_captions
    proj, sb, segs, spec, tl, sc = _studio_context(pid, scene_id)
    s0, dur = sc["_start"], sc["duration"]
    stored = next(x for x in sb["storyboard"]["scenes"] if x["scene_id"] == scene_id)
    clean = {k: v for k, v in sc.items() if not k.startswith("_")}
    style = style_for(proj)
    seg_rows = {x["segment_key"]: x for x in workflow.list_segments(pid)}
    narr = [{"segment_id": p.segment_id, "start": round(p.start - s0, 3), "duration": round(p.duration, 3), "measured": p.measured,
             "text": seg_rows.get(p.segment_id, {}).get("text"), "seg_db_id": seg_rows.get(p.segment_id, {}).get("id"),
             "has_audio": bool(segs.get(p.segment_id, {}).get("path"))} for p in tl.placements if p.scene_id == scene_id]
    cues = [c.to_dict() for c in build_captions(tl.placements, segs, proj["format"]) if c.end > s0 and c.start < s0 + dur]
    for c in cues:
        c["start"], c["end"] = round(c["start"] - s0, 3), round(c["end"] - s0, 3)
    auto_sfx = [c for c in style.sound_plan(clean, 0.0, proj["format"])] if proj["settings"].get("auto_sfx", True) else []
    with session_scope() as s:
        from ..database.models import AudioTrack
        tracks = [{"kind": t.kind, "name": t.name, "start": t.start, "duration": t.duration, "volume_db": t.volume_db, "muted": t.muted}
                  for t in s.execute(select(AudioTrack).where(AudioTrack.project_id == pid)).scalars()]
    order = [x["scene_id"] for x in tl.scenes]
    return {"scene": clean, "start": s0, "stored_duration": stored["duration"], "retimed": abs(stored["duration"] - dur) > 1e-3,
            "narration": narr, "captions": cues, "auto_sfx": auto_sfx, "music": style.music_profile(),
            "tracks": tracks, "storyboard": {"id": sb["id"], "approved": sb["approved"], "revision": sb["revision"]},
            "scenes": order, "index": order.index(scene_id), "fps": spec.fps, "width": spec.width, "height": spec.height,
            "episode_duration": tl.duration}


class DraftFrameIn(BaseModel):
    scene: dict
    t: float = 0.0
    w: int = 540
    captions: bool = True
    state: bool = False


@router.post("/projects/{pid}/studio/frame")
def studio_draft_frame(pid: str, body: DraftFrameIn):
    import hashlib
    import json
    from ..captions.engine import CaptionDrawer, build_captions
    from ..rendering.compositor import SceneRenderer
    from ..storyboard.schema import SceneSpec
    proj, sb, segs, spec, tl, sc = _studio_context(pid, str(body.scene.get("scene_id", "")))
    from ..story.workflow import assert_single_style
    draft = dict(body.scene)
    assert_single_style(draft, proj["style_id"])
    draft["visual_style"] = proj["style_id"]
    clean = SceneSpec.model_validate(draft).model_dump()
    from ..painting.service import attach
    clean = attach(pid, [clean], proj["style_id"], proj["format"])[0]
    w = max(160, min(1920, int(body.w))) // 2 * 2
    key = hashlib.sha256(json.dumps([pid, clean, w, body.captions, sc["_start"], sb["updated_at"]], sort_keys=True, default=str).encode()).hexdigest()
    with _rlock:
        r = _draft_renderers.get(key)
        if r is not None:
            _draft_renderers.move_to_end(key)
    if r is None:
        style = style_for(proj)
        drawer = None
        if body.captions:
            drawer = CaptionDrawer(build_captions(tl.placements, segs, proj["format"]), style, proj["format"], spec.width, spec.height)
        r = SceneRenderer(clean, style, proj["format"], out_w=w, fps=spec.fps, scene_start=sc["_start"], caption_drawer=drawer, preview=True)
        with _rlock:
            _draft_renderers[key] = r
            while len(_draft_renderers) > 4:
                _draft_renderers.popitem(last=False)
    t = max(0.0, min(float(body.t), clean["duration"] - 1e-3))
    frame_no = int(round((sc["_start"] + t) * spec.fps))
    if body.state:
        st = r.state(t, frame_no)
        return {"t": t, "state": dataclasses.asdict(st), "design": [r.design_w, r.design_h]}
    img = r.render(t, frame_no)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- library
@router.get("/library/characters")
def characters(style: str | None = None):
    with session_scope() as s:
        stmt = select(Character)
        if style:
            stmt = stmt.where(Character.style_id == style)
        return [{"id": c.id, "style_id": c.style_id, "name": c.name, "version": c.version, "bible": c.bible,
                 "approved": c.approved, "builtin": c.builtin} for c in s.execute(stmt).scalars()]


@router.get("/library/poses")
def poses(style: str | None = None):
    with session_scope() as s:
        stmt = select(Pose)
        if style:
            stmt = stmt.where(Pose.style_id == style)
        return [{"id": p.id, "style_id": p.style_id, "name": p.name, "builtin": p.builtin} for p in s.execute(stmt).scalars()]


@router.get("/library/characters/{cid}/preview")
def character_preview(cid: str, pose: str = "stand", expression: str = "neutral", w: int = 360):
    """Renders the built-in character in a pose with the real style renderer (what you see is what renders)."""
    from ..rendering.compositor import SceneRenderer
    with session_scope() as s:
        c = s.get(Character, cid)
        if c is None:
            raise KeyError(cid)
        sid = c.style_id
    style = get_style(sid)
    if pose not in style.poses():
        raise ValueError(f"Unknown pose {pose}")
    bgs = list(style.background_templates())
    tr = style.traits
    bg = tr.preview_background if tr.preview_background in bgs else bgs[0]
    from ..rendering.pipeline import RENDERER_VERSION
    out_png = CACHE_DIR / "previews" / f"{cid}_{pose}_{expression}_{w}_{style.info.version}_{RENDERER_VERSION}.png"
    if not out_png.exists():
        scene = {"scene_id": "preview", "sequence": 1, "duration": 1.0, "visual_style": sid, "summary": "character preview",
                 "main_action": "idle", "background": {"template": bg, "time_of_day": tr.default_time_of_day},
                 "characters": [{"ref": "c", "character_id": cid, "x": 0.5, "facing": "right", "pose": pose,
                                 "expression": expression}],
                 "props": [], "texts": [], "animation_events": [], "camera": {"move": "static"},
                 "lights": [dict(lt) for lt in tr.preview_lights]}
        r = SceneRenderer(scene, style, "short", out_w=max(160, min(720, w)) // 2 * 2, fps=30, preview=True)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        r.render(0.5, 15).save(out_png)
    return FileResponse(out_png, media_type="image/png")


@router.get("/styles/{sid}/thumb")
def style_thumb(sid: str, w: int = 200):
    """A close crop of the style's lead character on its preview background: the picture on style cards."""
    style = get_style(sid)
    cid = next(iter(style.characters()), None)
    if cid is None:
        raise KeyError(sid)
    from ..rendering.pipeline import RENDERER_VERSION
    w = max(96, min(480, int(w))) // 2 * 2
    out_png = CACHE_DIR / "previews" / f"thumb_{sid}_{style.info.version}_{RENDERER_VERSION}_{w}.png"
    if not out_png.exists():
        full = character_preview(cid, "stand", "neutral", 720).path
        img = Image.open(full).convert("RGB")
        W, H = img.size
        # the cast stands around 60-70 % down a 9:16 frame: keep head to feet with some set around it (3:4)
        box = (int(W * 0.16), int(H * 0.30), int(W * 0.84), int(H * 0.30 + W * 0.68 * 4 / 3))
        img.crop(box).resize((w, w * 4 // 3), Image.Resampling.LANCZOS).save(out_png)
    return FileResponse(out_png, media_type="image/png")


def _render_preview(sid: str, scene_extra: dict, name: str, w: int) -> FileResponse:
    from ..rendering.compositor import SceneRenderer
    style = get_style(sid)
    from ..rendering.pipeline import RENDERER_VERSION
    out_png = CACHE_DIR / "previews" / f"{sid}_{style.info.version}_{RENDERER_VERSION}_{name}_{w}.png"
    if not out_png.exists():
        scene = {"scene_id": "scene_001", "sequence": 1, "duration": 1.0, "visual_style": sid, "summary": "preview", "main_action": "idle",
                 "background": {"template": "blank", "time_of_day": style.traits.default_time_of_day}, "characters": [], "props": [],
                 "texts": [], "animation_events": [], "camera": {"move": "static"},
                 "lights": [dict(lt) for lt in style.traits.preview_lights]}
        scene.update(scene_extra)
        r = SceneRenderer(scene, style, "short", out_w=max(120, min(720, w)) // 2 * 2, fps=30, preview=True)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        r.render(0.5, 15).save(out_png)
    return FileResponse(out_png, media_type="image/png")


@router.get("/library/vocabulary/{sid}")
def library_vocabulary(sid: str):
    from ..storyboard.builder import vocabulary
    get_style(sid)
    return vocabulary(sid)


@router.get("/library/{sid}/props/{prop_id}/preview")
def prop_preview(sid: str, prop_id: str, w: int = 240):
    from ..storyboard.builder import vocabulary
    get_style(sid)
    if prop_id not in vocabulary(sid)["props"]:
        raise KeyError(prop_id)
    return _render_preview(sid, {"props": [{"ref": "p", "prop_id": prop_id, "x": 0.5, "y": 0.6, "scale": 1.6}]}, f"prop_{prop_id}", w)


@router.get("/library/{sid}/backgrounds/{template}/preview")
def background_preview(sid: str, template: str, time_of_day: str = "", w: int = 240):
    style = get_style(sid)
    if template not in style.background_templates():
        raise KeyError(template)
    tod = time_of_day if time_of_day in ("day", "dusk", "night") else style.traits.default_time_of_day
    return _render_preview(sid, {"background": {"template": template, "time_of_day": tod}}, f"bg_{template}_{tod}", w)


@router.get("/library/sounds")
def sounds():
    from ..audio import synth
    return {"sfx": [{"id": k, "label": synth.SFX_INFO.get(k, k)} for k in sorted(synth.SFX)], "ambience": list(synth.AMBIENCES),
            "music": ["light", "tension", "tiptoe"], "note": "All sounds are generated procedurally by StickFrame (no third-party samples)."}


@router.get("/library/sounds/{kind}/{name}.wav")
def sound_preview(kind: str, name: str):
    from ..audio import audio_io, synth
    if kind == "sfx" and name in synth.SFX:
        data = synth.sfx(name)
    elif kind == "ambience" and name in synth.AMBIENCES:
        data = synth.ambience(name, 6.0)
    elif kind == "music" and name in ("light", "tension", "tiptoe"):
        data = synth.music(name, 12.0, "preview")
    else:
        raise KeyError(name)
    from ..rendering.pipeline import RENDERER_VERSION
    out = CACHE_DIR / "previews" / f"{kind}_{name}_{RENDERER_VERSION}.wav"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        audio_io.write_wav(out, data)
    return FileResponse(out, media_type="audio/wav")


@router.get("/library/assets")
def assets(kind: str | None = None, project_id: str | None = None):
    return library.list_assets(kind, project_id)


@router.post("/library/assets")
async def import_asset(kind: str = Form(...), license: str = Form(...), source: str = Form(""), attribution: str = Form(""),
                       confirm_rights: bool = Form(False), project_id: str = Form(""), file: UploadFile = File(...)):
    data = await file.read(library.MAX_IMPORT + 1)
    return library.import_asset(kind, file.filename or "file", data, license, source, attribution or None, confirm_rights,
                                project_id or None)


@router.get("/library/licenses")
def licenses():
    return {"choices": library.LICENSES}


# ---------------------------------------------------------------- review
@router.get("/projects/{pid}/review")
def get_review(pid: str):
    proj = projects.get_project(pid)
    return {"criteria": get_style(proj["style_id"]).visual_review_criteria(), "reviews": review.list_reviews(pid)}


@router.post("/projects/{pid}/review")
def post_review(pid: str, body: dict):
    return review.create_review(pid, str(body.get("output_id", "")), body)


# ---------------------------------------------------------------- publishing
def _approved_final(pid: str) -> tuple[dict, dict] | None:
    approved = [r for r in review.list_reviews(pid) if r["result"] == "approved" and r["target"] == "final"]
    if not approved:
        return None
    rv = approved[0]
    with session_scope() as s:
        o = s.get(RenderOutput, rv["render_output_id"])
        return (rv, _out_dict(o, None)) if o else None


@router.get("/projects/{pid}/publish")
def publish_info(pid: str):
    from ..publishing.package import build_metadata
    proj = projects.get_project(pid)
    sc = workflow.latest_script(pid, approved_only=True)
    if sc is None:
        raise ValueError("Approve a script first")
    af = _approved_final(pid)
    tl = None
    sources = {s["source"] for s in workflow.list_segments(pid)}
    if af:
        rp = af[1]["path"].rsplit("/", 1)[0] + "/timeline.json"
        try:
            import json
            tl = json.loads(from_root(rp).read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            tl = None
    meta = build_metadata(proj, sc, tl, sources)
    return {"metadata": meta, "approved_final": af[1] if af else None, "review": af[0] if af else None,
            "ready": af is not None, "blocker": None if af else "Render the final video and approve it in Visual Review first."}


@router.post("/projects/{pid}/publish/thumbnail")
def make_thumbnail(pid: str, body: dict | None = None):
    from ..publishing.package import thumbnail
    proj = projects.get_project(pid)
    sb = workflow.latest_storyboard(pid)
    sc = workflow.latest_script(pid, approved_only=True) or workflow.latest_script(pid)
    title = str((body or {}).get("title") or (sc["doc"]["title"] if sc else proj["name"]))[:80]
    out = project_dir(pid) / "publish" / "thumbnail.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    thumbnail(proj, sb["storyboard"]["scenes"] if sb else [], title, out)
    return {"path": rel_to_root(out)}


@router.post("/projects/{pid}/publish/export")
def export(pid: str, body: dict | None = None):
    from ..publishing.package import build_metadata, export_folder
    proj = projects.get_project(pid)
    af = _approved_final(pid)
    if af is None:
        raise PermissionError("Only a final render approved in Visual Review can be exported for publishing.")
    rv, out = af
    from ..core.ids import sha256_file
    vid = from_root(out["path"])
    if sha256_file(vid) != out["sha256"]:
        raise PermissionError("The approved video file changed after review. Re-render and review again.")
    sc = workflow.latest_script(pid, approved_only=True)
    sources = {s["source"] for s in workflow.list_segments(pid)}
    meta = build_metadata(proj, sc, None, sources)
    b = body or {}
    for k in ("title", "description", "tags"):
        if b.get(k):
            meta[k] = b[k]
    thumb = project_dir(pid) / "publish" / "thumbnail.png"
    m = out["meta"]
    files = {"video": vid, "thumbnail": thumb if thumb.exists() else None,
             "captions": from_root(m["srt"]) if m.get("srt") else None, "captions_vtt": from_root(m["vtt"]) if m.get("vtt") else None,
             "quality_report": from_root(m["report"]) if m.get("report") else None}
    notes = [f"Approved by {rv['reviewer']} on {rv['reviewed_at']} (output sha256 {out['sha256'][:16]}).",
             "Upload manually in YouTube Studio. StickFrame never uploads automatically."]
    d = export_folder(proj, files, meta, notes)
    projects.set_stage(pid, "publish")
    return {"folder": str(d), "path": rel_to_root(d)}


# ---------------------------------------------------------------- analytics
@router.get("/analytics")
def analytics_list():
    return {"records": analytics.list_records(), "summary": analytics.summary()}


@router.post("/analytics")
def analytics_add(body: dict):
    return analytics.add_record(body)


@router.patch("/analytics/{rid}")
def analytics_update(rid: str, body: dict):
    return analytics.update_record(rid, body)


@router.delete("/analytics/{rid}")
def analytics_delete(rid: str):
    analytics.delete_record(rid)
    return {"ok": True}


@router.post("/analytics/import")
async def analytics_import(file: UploadFile = File(...), project_id: str = Form("")):
    raw = await file.read(5 * 1024 * 1024 + 1)
    if len(raw) > 5 * 1024 * 1024:
        raise ValueError("CSV larger than 5 MB")
    text = raw.decode("utf-8-sig", errors="replace")
    return analytics.import_csv(text, {"project_id": project_id} if project_id else None)


@router.get("/projects/{pid}/report", response_class=PlainTextResponse)
def latest_report(pid: str):
    with session_scope() as s:
        q = s.execute(select(QualityReport).where(QualityReport.project_id == pid).order_by(QualityReport.created_at.desc())).scalars().first()
        if q is None or not q.report_path:
            raise KeyError("report")
        rp = q.report_path
    return from_root(rp).read_text(encoding="utf-8")
