"""Narration segment production: Gemini TTS, Groq Orpheus then local Kokoro (quota fallbacks), user recordings,
labeled placeholder audio."""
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
from ..providers.orpheus_tts import OrpheusTTS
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


def _store(pid: str, seg_id: str, raw: Path, source: str, voice: str | None = None, model: str | None = None,
           provenance: dict | None = None) -> dict:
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
        if provenance:
            a.validation["provenance"] = provenance   # Phase B: exact model, voice, settings and requests of this take
        a.error = None if info["ok"] else "; ".join(i["message"] for i in info["issues"] if i["level"] == "error")
    log_activity("narration", f"Segment {seg['key']}: {source} audio ({info['duration']:.2f}s)", pid)
    return info


def project_engine(pid: str) -> str:
    """'kokoro' once a project's narration has switched to the local fallback, 'orpheus' once it switched to Groq's
    Orpheus, else 'gemini'. Keeps one voice per video: a project is never narrated with a mix of voices."""
    with session_scope() as s:
        srcs = {a.source for a in s.query(AudioSegment).filter(AudioSegment.project_id == pid)}
    for engine in ("kokoro", "orpheus", "chatterbox"):
        if engine in srcs:
            return engine
    return "gemini"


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


def generate_orpheus(pid: str, seg_id: str, voice: str | None = None) -> dict:
    seg = _seg(pid, seg_id)
    gvoice = _voice(pid, seg, voice)
    try:
        res = OrpheusTTS().synthesize(seg["text"], gvoice)
    except Exception as e:
        with session_scope() as s:
            a = s.get(AudioSegment, seg_id)
            a.status, a.error = "failed", str(e)[:500]
        raise
    raw = resolve_inside(project_dir(pid) / "audio" / "narration",
                         f"{safe_filename(seg['key'])}_orpheus_raw_{time.strftime('%Y%m%d-%H%M%S')}.wav")
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_bytes(res["wav"])
    return _store(pid, seg_id, raw, "orpheus", gvoice, f"{res['model']}:{res['voice']}", res.get("provenance"))


def style_plan(pid: str, seg_ids: list[str]) -> list[dict]:
    """Narration style and Chatterbox setting for each of these segments, read from the whole video's script in
    order, so voicing one segment again keeps the style the rest of the video has."""
    from . import voice_selection
    with session_scope() as s:
        rows = [(a.id, a.text or "") for a in s.query(AudioSegment).filter(AudioSegment.project_id == pid)
                .order_by(AudioSegment.sequence)]
    by_id = dict(zip([i for i, _ in rows], voice_selection.plan([t for _, t in rows])))
    missing = [i for i in seg_ids if i not in by_id]
    if missing:
        raise KeyError(missing[0])
    return [by_id[i] for i in seg_ids]


def generate_chatterbox(pid: str, seg_ids: list[str], voice: str | None = None, sleep=None) -> list[dict]:
    """Voice these segments with Chatterbox in one Kaggle run. All or nothing: raises before storing anything when a
    line did not come back, so a video never mixes two voices."""
    from ..providers import chatterbox_tts
    segs = [_seg(pid, i) for i in seg_ids]
    gvoice = _voice(pid, segs[0], voice) if segs else (voice or "Puck")
    styles = style_plan(pid, seg_ids)
    res = chatterbox_tts.narrate([x["text"] for x in segs], gvoice, styles=styles, **({"sleep": sleep} if sleep else {}))
    out = []
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for sid, x, wav in zip(seg_ids, segs, res["wavs"]):
        raw = resolve_inside(project_dir(pid) / "audio" / "narration", f"{safe_filename(x['key'])}_chatterbox_raw_{stamp}.wav")
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_bytes(wav)
        out.append(_store(pid, sid, raw, "chatterbox", _voice(pid, x, voice), f"{res['model']}:{res['voice']}",
                          res.get("provenance")))
    log_activity("narration", f"Chatterbox voiced {len(out)} segment(s) on Kaggle in {res['wall_s']:.0f}s "
                              f"(install {res.get('pip_s')}s, load {res.get('load_s')}s; {res['voice']})", pid)
    return out


def gemini_voice_on() -> bool:
    """Owner 2026-12-13: "no gemini tts. first orpheus, then chatterbox and then others". The Gemini voice is off;
    the narration job reads this as Gemini's quota being spent and goes straight to Orpheus, Chatterbox, Kokoro."""
    return bool(get_setting("tts_gemini", False))


def _no_gemini() -> None:
    if not gemini_voice_on():
        from ..providers.base import QuotaExhausted
        raise QuotaExhausted("the Gemini voice is switched off (owner: Orpheus, then Chatterbox)",
                             provider="gemini")


def generate(pid: str, seg_id: str, voice: str | None = None, model: str | None = None) -> dict:
    seg = _seg(pid, seg_id)
    engine = project_engine(pid)
    if engine == "chatterbox":
        return generate_chatterbox(pid, [seg_id], voice)[0]
    if engine == "kokoro":
        return generate_kokoro(pid, seg_id, voice)
    if engine == "orpheus":
        return generate_orpheus(pid, seg_id, voice)
    _no_gemini()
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


# ------------------------------------------------------------------ one request for a whole video
# Gemini's free TTS tier allows 10 requests a day (2026-12-12). One request per line spent the day's quota on the
# first Short (8-12 lines), and every video after it was voiced by Kokoro. Asking for all of a Short's lines in one
# request and cutting the answer at the pauses between them lets Puck voice up to ten videos a day.
JOINED_MAX_CHARS = 1600          # under the provider's 1800 per request, with room for the pause marks
JOINED_PAUSE_HINT = "Read each paragraph as its own line, with a clear, calm pause of about a second between paragraphs."
JOINED_SEP = " <long pause>\n\n"  # a paragraph break and the model's own pause tag between lines
JOINED_MIN_GAP_S = 0.22          # a pause shorter than this is a breath inside a sentence, not a line break


def plan_cuts(silences: list[tuple[float, float]], weights: list[float], start: float, end: float) -> list[float] | None:
    """Pick one pause per line break. `weights` are the lines' expected lengths (characters); the pauses chosen sit
    as near as possible to where those lengths say the breaks fall, preferring long pauses. None when the audio
    has fewer usable pauses than breaks, or a line would come out far off its expected length."""
    n = len(weights)
    if n < 2:
        return []
    total = float(sum(weights)) or 1.0
    span = max(1e-6, end - start)
    cands = [s for s in silences if s[1] - s[0] >= JOINED_MIN_GAP_S and start < s[0] and s[1] < end]
    if len(cands) < n - 1:
        return None
    exp, acc = [], 0.0
    for w in weights[:-1]:
        acc += w
        exp.append(start + span * acc / total)
    avg = span / n
    mids = [(a + b) / 2 for a, b in cands]

    def cost(k: int, c: int) -> float:
        return abs(mids[c] - exp[k]) / avg - 1.5 * min(0.8, cands[c][1] - cands[c][0])

    INF = float("inf")
    best = [[INF] * len(cands) for _ in range(n - 1)]
    back = [[-1] * len(cands) for _ in range(n - 1)]
    for c in range(len(cands)):
        best[0][c] = cost(0, c)
    for k in range(1, n - 1):
        run, arg = INF, -1
        for c in range(len(cands)):
            if c - 1 >= 0 and best[k - 1][c - 1] < run:
                run, arg = best[k - 1][c - 1], c - 1
            if arg >= 0:
                best[k][c] = run + cost(k, c)
                back[k][c] = arg
    last = min(range(len(cands)), key=lambda c: best[n - 2][c])
    if best[n - 2][last] == INF:
        return None
    picks = [last]
    for k in range(n - 2, 0, -1):
        picks.append(back[k][picks[-1]])
    picks.reverse()
    cuts = [mids[c] for c in picks]
    bounds = [start] + cuts + [end]
    for i, w in enumerate(weights):
        want = span * w / total
        got = bounds[i + 1] - bounds[i]
        if not (0.45 <= got / max(1e-6, want) <= 2.0):
            return None
    return cuts


def joined_fits(segs: list[dict]) -> bool:
    texts = [str(s.get("text") or "").strip() for s in segs]
    return len(texts) >= 2 and all(texts) and sum(len(t) + len(JOINED_SEP) for t in texts) <= JOINED_MAX_CHARS


def generate_joined(pid: str, seg_ids: list[str], voice: str | None = None, model: str | None = None) -> list[dict] | None:
    """Voice several lines with one Gemini request and cut the audio at the pauses between them. Returns each
    line's stored info in order, or None when the answer could not be cut cleanly (the caller then asks line by
    line). Provider errors (rate limit, daily quota) are raised as they are."""
    from ..story.projects import require
    _no_gemini()
    segs = [dict(_seg(pid, sid), id=sid) for sid in seg_ids]
    if not joined_fits(segs):
        return None
    voice = _voice(pid, segs[0], voice)
    model = model or (require(pid).settings or {}).get("tts_model") or get_setting("gemini_tts_model", "gemini-3.8-flash-tts")
    delivery = next((s["delivery"] for s in segs if s.get("delivery")), "") or ""
    delivery = (JOINED_PAUSE_HINT + (" " + delivery if delivery else ""))[:300]
    text = JOINED_SEP.join(str(s["text"]).strip() for s in segs)
    res = GeminiTTS().synthesize(text, voice, model, delivery, timeout=180.0)
    base = project_dir(pid) / "audio" / "narration"
    base.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    whole = resolve_inside(base, f"joined_gemini_raw_{stamp}.wav")
    whole.write_bytes(res["wav"])
    x = audio_io.load_any(whole)
    sr = audio_io.SR
    a, b = audio_io.speech_bounds(x, sr, -45.0)
    cuts = plan_cuts(audio_io.find_silences(x, sr, -42.0, JOINED_MIN_GAP_S), [len(s["text"]) for s in segs], a, b)
    if cuts is None:
        log_activity("narration", f"One-request narration could not be cut into {len(segs)} lines; asking line by line", pid)
        return None
    bounds = [0.0] + cuts + [len(x) / sr]
    out = []
    for i, s in enumerate(segs):
        piece = x[int(bounds[i] * sr): int(bounds[i + 1] * sr)]
        raw = resolve_inside(base, f"{safe_filename(s['key'])}_gemini_raw_{stamp}.wav")
        audio_io.write_wav(raw, piece.astype("float32"))
        out.append(_store(pid, s["id"], raw, "gemini", voice, res["model"]))
    log_activity("narration", f"Voiced {len(segs)} lines with one Gemini request", pid)
    return out


# ------------------------------------------------------------------------------------------------ speech check
# Phase B (owner 2026-12-15): a clip is checked against its script after it is made: one free Whisper request for the
# whole batch, plus the local aligner, which also measures each word's time for captions and cuts. A clip that says
# the wrong words is marked failed. "Keep retries bounded": a failed clip is made again at most MAX_VOICE_RETRIES
# times, and the better of the takes is kept.
MAX_VOICE_RETRIES = 1


def speech_check_on() -> bool:
    return bool(get_setting("speech_check", True))


def _snapshot(seg_id: str) -> dict:
    with session_scope() as s:
        a = s.get(AudioSegment, seg_id)
        return {k: getattr(a, k) for k in ("path", "original_path", "sha256", "duration", "source", "voice", "model",
                                           "status", "validation", "error")}


def _restore(seg_id: str, snap: dict) -> None:
    with session_scope() as s:
        a = s.get(AudioSegment, seg_id)
        for k, v in snap.items():
            setattr(a, k, v)


def _drop_take(pid: str, rejected: dict, kept: dict) -> None:
    """Delete the files of a retry take that was not kept (disk rule: keep no obsolete parts). Only files inside
    this project's folder, and never a file the kept take still uses."""
    from ..core.paths import from_root
    from . import speech_check
    keep = {kept.get("path"), kept.get("original_path")}
    root = project_dir(pid).resolve()
    for rel in (rejected.get("path"), rejected.get("original_path")):
        if not rel or rel in keep:
            continue
        p = from_root(rel)
        try:
            if root in p.resolve().parents:
                for f in (p, speech_check.sidecar_path(p)):
                    f.unlink(missing_ok=True)
        except OSError:
            pass


def _errors(rep: dict | None) -> int:
    if not rep:
        return 10 ** 6
    w = rep.get("whisper") or {}
    return int(w.get("errors", 0)) + (1000 if rep.get("verdict") == "fail" else 0)


def verify(pid: str, seg_ids: list[str]) -> dict[str, dict]:
    """Check these segments' clips against their text. Writes each clip's measured-word sidecar and records the
    verdict on the segment; a "fail" marks the segment failed with the words that were wrong."""
    from ..core.paths import from_root
    from . import speech_check
    rows = []
    with session_scope() as s:
        for sid in seg_ids:
            a = s.get(AudioSegment, sid)
            if a is not None and a.project_id == pid and a.path:
                rows.append((sid, a.text, from_root(a.path)))
    items, keep = [], []
    for sid, text, path in rows:
        try:
            items.append({"text": text, "audio": audio_io.load_any(path), "sr": audio_io.SR})
            keep.append((sid, text, path))
        except Exception as e:  # noqa: BLE001 - an unreadable clip is reported, not checked
            log_activity("narration", f"Speech check could not read {sid}: {str(e)[:120]}", pid)
    reps = speech_check.check_clips(items) if items else []
    out: dict[str, dict] = {}
    for (sid, text, path), rep in zip(keep, reps):
        try:
            speech_check.write_sidecar(path, text, rep)
        except OSError:
            pass
        w = rep.get("whisper") or {}
        summary = {"verdict": rep["verdict"], "reasons": rep["reasons"], "wer": w.get("wer"),
                   "issues": [(o["op"], o["script"], o["heard"]) for o in w.get("issues", [])][:12],
                   "aligner_mean_p": (rep.get("aligner") or {}).get("mean_score"), "whisper_request": w.get("request_id")}
        with session_scope() as s:
            a = s.get(AudioSegment, sid)
            a.validation = {**(a.validation or {}), "speech": summary}
            if rep["verdict"] == "fail":
                a.status = "failed"
                a.error = "Speech check: " + "; ".join(rep["reasons"])[:400]
        out[sid] = rep
    bad = [sid for sid, r in out.items() if r["verdict"] == "fail"]
    log_activity("narration", f"Speech check: {len(out)} clip(s), {len(bad)} failed"
                 + (f" ({'; '.join(out[b]['reasons'][0] for b in bad[:3])})" if bad else ""), pid)
    return out


def retry_failed(pid: str, reports: dict[str, dict], regenerate) -> dict[str, dict]:
    """Make the failed clips again, at most MAX_VOICE_RETRIES times, and keep the better take of each.
    `regenerate(seg_ids)` makes new takes of those segments with the video's own voice."""
    bad = [sid for sid, r in reports.items() if r.get("verdict") == "fail"]
    for attempt in range(MAX_VOICE_RETRIES):
        if not bad:
            break
        before = {sid: (_snapshot(sid), reports[sid]) for sid in bad}
        try:
            regenerate(bad)
        except Exception as e:  # noqa: BLE001 - the earlier takes stay as they were
            for sid, (snap, _) in before.items():
                _restore(sid, snap)
            log_activity("narration", f"Speech check retry {attempt + 1} could not make new takes: {str(e)[:160]}", pid)
            break
        again = verify(pid, bad)
        for sid in bad:
            new = again.get(sid)
            if _errors(new) > _errors(before[sid][1]):
                rejected = _snapshot(sid)
                _restore(sid, before[sid][0])          # the earlier take was better: keep it
                _drop_take(pid, rejected, before[sid][0])
            else:
                reports[sid] = new
        bad = [sid for sid in bad if reports[sid].get("verdict") == "fail"]
    return reports
