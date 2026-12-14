"""System routes: health, doctor, settings, secrets (write-only), dashboard, activity, styles."""
from __future__ import annotations

import json
import platform
import sys

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select

from ..config.settings import APP_VERSION, DEFAULT_SETTINGS, FREE_ONLY_MODE
from ..core import secrets
from ..core.paths import FONTS_DIR, FRONTEND_DIST, ROOT, WORK, disk_free_bytes
from ..database.db import session_scope
from ..database.models import Project, RenderJob, RenderOutput
from ..database.repo import all_settings, recent_activity, set_setting
from ..rendering import encoder
from ..rendering.text import FONT_FILES
from ..styles.registry import all_styles, get_style

router = APIRouter(tags=["system"])


@router.get("/health")
def health():
    return {"ok": True, "version": APP_VERSION, "free_only_mode": FREE_ONLY_MODE}


CRITICAL = ("python", "ffmpeg", "ffprobe", "libx264", "fonts", "database", "write", "disk")


@router.get("/doctor")
def doctor():
    checks = []

    def add(cid, ok, detail, fix=None):
        checks.append({"id": cid, "ok": bool(ok), "detail": detail, "fix": fix})
    add("python", sys.version_info[:2] >= (3, 11), f"Python {platform.python_version()}", "Install Python 3.11+ (3.12 recommended)")
    ff = encoder.find_tool("ffmpeg")
    add("ffmpeg", ff is not None, encoder.version() or "not found", "Install FFmpeg: winget install Gyan.FFmpeg.Essentials")
    add("ffprobe", encoder.find_tool("ffprobe") is not None, encoder.find_tool("ffprobe") or "not found")
    if ff:
        add("libx264", encoder.has_encoder("libx264"), "H.264 encoder libx264")
    missing_fonts = [f for f in FONT_FILES.values() if not (FONTS_DIR / f).exists()]
    add("fonts", not missing_fonts, "All bundled fonts present" if not missing_fonts else f"Missing: {missing_fonts}")
    free = disk_free_bytes(WORK) / 1e9
    add("disk", free > 3, f"{free:.1f} GB free on the data drive", "Free disk space (renders need ~1-3 GB working space)")
    add("keyring", secrets.backend_name() not in ("none", "fail"), f"Secret storage: {secrets.backend_name()}",
        "Windows Credential Manager via keyring is expected; environment variables work read-only as a fallback")
    add("frontend", (FRONTEND_DIST / "index.html").exists(), "Frontend build present" if (FRONTEND_DIST / "index.html").exists()
        else "Frontend not built", "Run build.bat")
    try:
        import cv2  # noqa: F401
        add("opencv", True, "OpenCV acceleration available")
    except Exception:  # noqa: BLE001
        add("opencv", False, "OpenCV not installed - rendering uses the slower Pillow path", "pip install opencv-python-headless")
    # database: reachable, schema migrated, integrity ok
    try:
        from sqlalchemy import text
        from ..database.db import get_engine
        from ..database.migrations import MIGRATIONS, current_version
        with get_engine().connect() as conn:
            integrity = conn.execute(text("PRAGMA quick_check")).scalar()
            ver = current_version(conn)
        latest = MIGRATIONS[-1][0]
        add("database", integrity == "ok" and ver == latest, f"SQLite schema v{ver}/{latest}, integrity {integrity}",
            "Restore the latest copy from backups/ or delete data/stickframe.db to start fresh")
    except Exception as e:  # noqa: BLE001 - reported, not raised
        add("database", False, f"Database error: {type(e).__name__}: {e}", "Run install.bat again; check that data/ is writable")
    # write permission in every data folder
    from ..core.paths import DATA_DIR, EXPORTS_DIR, PROJECTS_DIR, RENDERS_DIR
    bad = []
    for d in (DATA_DIR, PROJECTS_DIR, RENDERS_DIR, EXPORTS_DIR):
        try:
            probe = d / ".write_test"
            probe.write_bytes(b"ok")
            probe.unlink()
        except OSError:
            bad.append(str(d))
    add("write", not bad, "Data folders are writable" if not bad else f"Not writable: {bad}",
        "Move the studio folder somewhere you own (for example Documents) or fix folder permissions")
    # providers: informative only - the studio works without AI keys (manual script + imported voice)
    from ..providers.service import list_providers
    provs = list_providers()
    text_ok = [p["id"] for p in provs if p["id"] != "gemini" and p.get("configured")]
    gem = next((p for p in provs if p["id"] == "gemini"), None)
    add("providers", bool(text_ok), f"Text providers with keys: {', '.join(text_ok) or 'none'}",
        "Optional: add a free key in Settings > Keys to enable AI topics/scripts/storyboards")
    add("voice", bool(gem and gem.get("configured")), "Gemini TTS key saved" if gem and gem.get("configured") else "No Gemini key",
        "Optional: add GEMINI_API_KEY in Settings > Keys, or import your own narration audio")
    from ..providers import kokoro_tts
    ks = kokoro_tts.status()
    add("kokoro", ks["ready"], ks["detail"], "Optional: run scripts/get_kokoro.py for the local narration fallback")
    for c in checks:
        c["critical"] = c["id"] in CRITICAL
    return {"ok": all(c["ok"] for c in checks if c["critical"]), "checks": checks,
            "root": str(ROOT), "workdir": str(WORK)}


SETTING_KEYS = {"provider_order", "openrouter_limits", "nvidia_limits", "cloudflare_limits", "gemini_limits", "gemini_tts_model",
                "gemini_tts_consent", "default_voice", "tts_fallback_kokoro", "kokoro_voice_female",
                "kokoro_voice_male", "render", "request_timeout_s", "reviewer_name", "creation_presets", "painter",
                "kaggle_clear_stuck", "look_weights"}
LIMIT_CAPS = {"openrouter_limits": {"requests_per_day": 1000, "requests_per_minute": 20, "concurrency": 2},
              "nvidia_limits": {"requests_per_day": 5000, "requests_per_minute": 40, "concurrency": 2},
              "cloudflare_limits": {"neurons_per_day": 10000, "requests_per_day": 5000, "requests_per_minute": 60, "concurrency": 2},
              "gemini_limits": {"requests_per_day": 1000, "requests_per_minute": 30, "concurrency": 2}}


@router.get("/settings")
def get_settings():
    s = all_settings()
    from ..providers import kokoro_tts
    return {"settings": {k: v for k, v in s.items() if k in SETTING_KEYS or k in DEFAULT_SETTINGS},
            "free_only_mode": FREE_ONLY_MODE, "limit_caps": LIMIT_CAPS, "kokoro": kokoro_tts.status()}


@router.put("/settings")
def put_settings(body: dict):
    if "free_only_mode" in body or "FREE_ONLY_MODE" in body:
        raise HTTPException(400, "FREE_ONLY_MODE is enforced by the backend and cannot be changed.")
    for k, v in body.items():
        if k not in SETTING_KEYS:
            raise HTTPException(400, f"Unknown setting '{k}'")
        if k in LIMIT_CAPS:
            if not isinstance(v, dict):
                raise HTTPException(400, f"{k} must be an object")
            cur = all_settings().get(k, {})
            for lk, lv in v.items():
                if lk == "account_plan":
                    if lv not in ("free", "paid", "unknown"):
                        raise HTTPException(400, "account_plan must be free, paid or unknown")
                    continue
                cap = LIMIT_CAPS[k].get(lk)
                if cap is None or not isinstance(lv, (int, float)) or lv < 0 or lv > cap:
                    raise HTTPException(400, f"{k}.{lk} must be a number between 0 and {cap}")
            v = {**cur, **v}
        if k == "painter":
            if not isinstance(v, dict):
                raise HTTPException(400, "painter must be an object")
            caps = {"modal_cap_usd_month": 30.0, "workspace_ceiling_usd": 30.0, "cloudflare_images_per_day": 38,
                    "h3_cap_usd_month": 30.0, "max_views": 3}
            for lk, lv in v.items():
                if lk == "enabled":
                    if not isinstance(lv, bool):
                        raise HTTPException(400, "painter.enabled must be true or false")
                elif lk == "order":
                    if not isinstance(lv, list) or any(x not in ("kaggle", "modal", "cloudflare") for x in lv) or len(set(lv)) != len(lv):
                        raise HTTPException(400, "painter.order lists kaggle, modal and/or cloudflare once each")
                elif lk == "rev":
                    continue  # bookkeeping of backend.painting.budget's settings upgrades
                elif lk in caps:
                    if not isinstance(lv, (int, float)) or isinstance(lv, bool) or lv < 0 or lv > caps[lk]:
                        raise HTTPException(400, f"painter.{lk} must be a number between 0 and {caps[lk]}")
                else:
                    raise HTTPException(400, f"Unknown painter setting '{lk}'")
            v = {**(all_settings().get("painter") or {}), **v}
        if k == "provider_order":
            if sorted(v) != sorted(["nvidia", "openrouter", "cloudflare"]):
                raise HTTPException(400, "provider_order must list nvidia, openrouter and cloudflare once each")
        if k == "tts_fallback_kokoro" and not isinstance(v, bool):
            raise HTTPException(400, "tts_fallback_kokoro must be true or false")
        if k in ("kokoro_voice_female", "kokoro_voice_male"):
            from ..providers.kokoro_tts import VOICES
            if v not in VOICES[k]:
                raise HTTPException(400, f"{k} must be one of {', '.join(VOICES[k])}")
        if k == "gemini_tts_model" and v not in ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"):
            raise HTTPException(400, "Unsupported TTS model")
        if k == "creation_presets":
            if not isinstance(v, list) or len(v) > 30 or not all(isinstance(x, dict) and str(x.get("name", "")).strip() for x in v):
                raise HTTPException(400, "creation_presets must be a list (max 30) of objects with a name")
            if len(json.dumps(v)) > 64_000:
                raise HTTPException(400, "creation_presets too large")
        if k == "look_weights":
            from ..rendering import treatment as _tr
            known = {"grade": _tr.GRADES, "captions": _tr.CAPTIONS, "camera": _tr.CAMERAS}
            if not isinstance(v, dict) or any(part not in known or not isinstance(w, dict) for part, w in v.items()):
                raise HTTPException(400, "look_weights maps grade, captions and camera to {look: weight}")
            v = {part: {lk: round(min(_tr.MAX_W, max(_tr.MIN_W, float(lv))), 3) for lk, lv in w.items()
                        if lk in known[part] and isinstance(lv, (int, float)) and not isinstance(lv, bool)}
                 for part, w in v.items()}
        if k == "render":
            cur = all_settings().get("render", {})
            v = {**cur, **{rk: rv for rk, rv in v.items() if rk in cur}}
            v["crf"] = int(min(30, max(14, v.get("crf", 20))))
            v["workers"] = int(min(2, max(1, v.get("workers", 1))))
            if v.get("preset") not in ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium"):
                v["preset"] = "veryfast"
        set_setting(k, v)
    return get_settings()


class SecretIn(BaseModel):
    name: str
    value: str


@router.get("/secrets")
def secrets_status():
    return {"backend": secrets.backend_name(), "secrets": secrets.status()}


@router.post("/secrets")
def store_secret(body: SecretIn):
    if body.name not in secrets.CREDENTIAL_NAMES:
        raise HTTPException(400, "Unknown credential name")
    val = body.value.strip()
    if not val or len(val) > 512 or any(c.isspace() for c in val):
        raise HTTPException(400, "Invalid credential value")
    secrets.set_secret(body.name, val)
    return {"stored": body.name, "status": next((x for x in secrets.status() if x["name"] == body.name), None)}


@router.delete("/secrets/{name}")
def delete_secret(name: str):
    if name not in secrets.CREDENTIAL_NAMES:
        raise HTTPException(400, "Unknown credential name")
    secrets.delete_secret(name)
    return {"deleted": name}


@router.get("/activity")
def activity(limit: int = 40):
    return recent_activity(min(200, max(1, limit)))


@router.get("/dashboard")
def dashboard():
    from ..jobs.queue import list_jobs
    from ..providers.service import list_providers
    with session_scope() as s:
        by_stage = dict(s.execute(select(Project.stage, func.count(Project.id)).where(Project.archived.is_(False)).group_by(Project.stage)).all())
        by_style = dict(s.execute(select(Project.style_id, func.count(Project.id)).where(Project.archived.is_(False)).group_by(Project.style_id)).all())
        total = s.execute(select(func.count(Project.id)).where(Project.archived.is_(False))).scalar_one()
        outputs = s.execute(select(func.count(RenderOutput.id)).where(RenderOutput.kind == "final")).scalar_one()
        recent = s.execute(select(Project).where(Project.archived.is_(False)).order_by(Project.updated_at.desc()).limit(6)).scalars().all()
        recent_d = [{"id": p.id, "name": p.name, "style_id": p.style_id, "format": p.format, "stage": p.stage} for p in recent]
        running = s.execute(select(func.count(RenderJob.id)).where(RenderJob.state.in_(["RUNNING", "QUEUED", "PAUSED"]))).scalar_one()
    provs = [{"id": p["id"], "name": p["name"], "kind": p["kind"], "configured": p["configured"], "enabled": p["enabled"],
              "health": p["health"], "eligible_models": sum(1 for m in p["models"] if m["eligibility"]["ok"]), "quota": p["quota"]}
             for p in list_providers()]
    from ..core.paths import EXPORTS_DIR, PROJECTS_DIR, RENDERS_DIR, CACHE_DIR, dir_size_bytes
    exports = []
    if EXPORTS_DIR.exists():
        for e in sorted(EXPORTS_DIR.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True)[:6]:
            exports.append({"name": e.name, "kind": "folder" if e.is_dir() else "file", "modified": e.stat().st_mtime})
    storage = {k: dir_size_bytes(d) if d.exists() else 0 for k, d in
               (("projects", PROJECTS_DIR), ("renders", RENDERS_DIR), ("exports", EXPORTS_DIR), ("cache", CACHE_DIR))}
    with session_scope() as s:
        failed = s.execute(select(func.count(RenderJob.id)).where(RenderJob.state == "FAILED")).scalar_one()
        drafts = s.execute(select(func.count(Project.id)).where(Project.archived.is_(False), Project.status == "draft")).scalar_one()
        completed = s.execute(select(func.count(Project.id)).where(Project.status == "completed")).scalar_one()
    return {"projects": {"total": total, "drafts": drafts, "completed": completed, "by_stage": by_stage, "by_style": by_style,
                         "recent": recent_d},
            "final_videos": outputs, "jobs": {"active": running, "failed": failed, "recent": list_jobs(limit=6)},
            "providers": provs, "tts": {"consent": bool(all_settings().get("gemini_tts_consent")),
                                         "model": all_settings().get("gemini_tts_model")},
            "storage": {**storage, "free": disk_free_bytes(WORK)}, "exports": exports, "activity": recent_activity(12),
            "free_only_mode": FREE_ONLY_MODE}


@router.get("/styles")
def styles():
    return [s.to_card() | {"max_static_seconds": s.max_static_seconds, "review_criteria": s.visual_review_criteria(),
                           "characters": list(s.characters().values()), "backgrounds": s.background_templates()}
            for s in all_styles().values()]


@router.get("/styles/{sid}")
def style_detail(sid: str):
    s = get_style(sid)
    return s.to_card() | {"config": s.config(), "poses": sorted(s.poses()), "expressions": sorted(s.expressions()),
                          "characters": list(s.characters().values()), "backgrounds": s.background_templates(),
                          "review_criteria": s.visual_review_criteria()}


@router.post("/system/shutdown")
def shutdown():
    """Graceful stop for stop-studio.bat (local only: host + header guarded like every mutating call)."""
    from .. import runtime
    if not runtime.request_shutdown():
        raise HTTPException(409, "Not running under the StickFrame launcher; close the server window instead.")
    return {"stopping": True}
