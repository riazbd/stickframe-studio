"""Narration segment production: Gemini TTS, local Kokoro (quota fallback), user recordings, labeled placeholder audio."""
from __future__ import annotations

import time
from pathlib import Path

from ..core.ids import sha256_file, sha256_text
from ..core.paths import CACHE_DIR, project_dir, rel_to_root, resolve_inside, safe_filename
from ..database.db import session_scope
from ..database.models import AudioSegment
from ..database.repo import get_setting, log_activity
from ..providers.gemini_tts import GeminiTTS
from ..providers.kokoro_tts import KokoroTTS
from . import audio_io, narration

IMPORT_EXTS = {".wav", ".mp3", ".m4a", ".aac", ".ogg", ".flac", ".opus", ".webm"}
MAX_IMPORT_BYTES = 150 * 1024 * 1024


def _seg(pid: str, seg_id: str) -> dict:
    with session_scope() as s:
        a = s.get(AudioSegment, seg_id)
        if a is None or a.project_id != pid:
            raise KeyError(seg_id)
        if a.locked:
            raise PermissionError("Segment is locked; unlock it to replace its audio.")
        return {"key": a.segment_key, "text": a.text, "delivery": a.delivery, "voice": a.voice}


def _store(pid: str, seg_id: str, raw: Path, source: str, voice: str | None = None, model: str | None = None) -> dict:
    base = project_dir(pid) / "audio" / "narration"
    seg = _seg(pid, seg_id)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = resolve_inside(base, f"{safe_filename(seg['key'])}_{source}_{stamp}.wav")
    info = narration.process_segment(raw, out, seg["text"])
    with session_scope() as s:
        a = s.get(AudioSegment, seg_id)
        a.path = rel_to_root(out)
        a.original_path = rel_to_root(raw)
        a.sha256 = sha256_file(out)
        a.duration = info["duration"]
        a.source = source
        a.voice = voice or a.voice
        a.model = model
        a.status = "generated" if info["ok"] else "failed"
        a.approved = False
        a.validation = {k: info[k] for k in ("issues", "level_db", "raw_peak_db", "source_clipping", "estimated_duration", "silences")}
        a.error = None if info["ok"] else "; ".join(i["message"] for i in info["issues"] if i["level"] == "error")
    log_activity("narration", f"Segment {seg['key']}: {source} audio ({info['duration']:.2f}s)", pid)
    return info


def project_engine(pid: str) -> str:
    """'kokoro' once a project's narration has switched to the local fallback, else 'gemini'.
    Keeps one voice per video: a project is never narrated with a mix of Gemini and Kokoro."""
    with session_scope() as s:
        srcs = {a.source for a in s.query(AudioSegment).filter(AudioSegment.project_id == pid)}
    return "kokoro" if "kokoro" in srcs else "gemini"


def _voice(pid: str, seg: dict, voice: str | None) -> str:
    from ..story.projects import require
    proj_voice = (require(pid).settings or {}).get("voice")
    return voice or seg["voice"] or proj_voice or get_setting("default_voice") or "Kore"


def generate_kokoro(pid: str, seg_id: str, voice: str | None = None) -> dict:
    seg = _seg(pid, seg_id)
    gvoice = _voice(pid, seg, voice)
    try:
        res = KokoroTTS().synthesize(seg["text"], gvoice)
    except Exception as e:
        with session_scope() as s:
            a = s.get(AudioSegment, seg_id)
            a.status, a.error = "failed", str(e)[:500]
        raise
    raw = resolve_inside(project_dir(pid) / "audio" / "narration",
                         f"{safe_filename(seg['key'])}_kokoro_raw_{time.strftime('%Y%m%d-%H%M%S')}.wav")
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_bytes(res["wav"])
    # the segment keeps the project's Gemini voice name; the Kokoro voice used is recorded in the activity log
    info = _store(pid, seg_id, raw, "kokoro", gvoice, f"{res['model']}:{res['voice']}")
    return info


def generate(pid: str, seg_id: str, voice: str | None = None, model: str | None = None) -> dict:
    seg = _seg(pid, seg_id)
    if project_engine(pid) == "kokoro":
        return generate_kokoro(pid, seg_id, voice)
    from ..story.projects import require
    voice = _voice(pid, seg, voice)
    model = model or (require(pid).settings or {}).get("tts_model") or get_setting("gemini_tts_model", "gemini-3.8-flash-tts")
    try:
        res = GeminiTTS().synthesize(seg["text"], voice, model, seg["delivery"])
    except Exception as e:
        with session_scope() as s:
            a = s.get(AudioSegment, seg_id)
            a.status, a.error = "failed", str(e)[:500]
        raise
    raw = project_dir(pid) / "audio" / "narration" / f"{safe_filename(seg['key'])}_gemini_raw_{time.strftime('%Y%m%d-%H%M%S')}.wav"
    raw.write_bytes(res["wav"])
    return _store(pid, seg_id, raw, "gemini", voice, res["model"])


def import_file(pid: str, seg_id: str, data: bytes, filename: str) -> dict:
    ext = Path(filename).suffix.lower()
    if ext not in IMPORT_EXTS:
        raise ValueError(f"Unsupported audio type '{ext}'. Use one of: {', '.join(sorted(IMPORT_EXTS))}")
    if len(data) > MAX_IMPORT_BYTES:
        raise ValueError("File is larger than 150 MB")
    seg = _seg(pid, seg_id)
    dst = resolve_inside(project_dir(pid) / "audio" / "imported",
                         f"{safe_filename(seg['key'])}_{time.strftime('%Y%m%d-%H%M%S')}{ext}")
    dst.write_bytes(data)
    try:
        audio_io.load_any(dst)[:10]
    except Exception as e:  # noqa: BLE001
        dst.unlink(missing_ok=True)
        raise ValueError(f"Could not decode the audio file: {e}") from e
    return _store(pid, seg_id, dst, "imported")


def placeholder(pid: str, seg_id: str) -> dict:
    """Synthetic speech-timed test signal (NOT a voice). Outputs using it are marked not-for-publishing."""
    seg = _seg(pid, seg_id)
    raw = project_dir(pid) / "audio" / "narration" / f"{safe_filename(seg['key'])}_synthetic_raw.wav"
    audio_io.write_wav(raw, narration.synthetic_test_voice(seg["text"], seg["key"]))
    return _store(pid, seg_id, raw, "synthetic-test")


def audition(voice: str, text: str, model: str | None = None, delivery: str | None = None) -> Path:
    """Short voice sample through Gemini (counts against the local Gemini limits). Cached by content."""
    text = (text or "").strip()[:220] or "Here is how this voice sounds for your narration."
    model = model or get_setting("gemini_tts_model", "gemini-3.8-flash-tts")
    d = CACHE_DIR / "auditions"
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"{sha256_text(f'{voice}|{model}|{delivery}|{text}')[:24]}.wav"
    if out.exists():
        return out
    res = GeminiTTS().synthesize(text, voice, model, delivery, purpose="audition")
    out.write_bytes(res["wav"])
    return out
