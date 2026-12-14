"""Chatterbox TTS on Kaggle's free GPU - the voice after Orpheus.

Owner's decisions (2026-12-13): "Add after Gemini", then "no gemini tts. first orpheus, then chatterbox and then
others". A video that does not fit Groq Orpheus's small free day is narrated with Resemble AI's Chatterbox (MIT
licence) before the local Kokoro voice, which the owner found robotic.
  * Chatterbox needs a GPU, so a whole video is voiced in ONE private Kaggle run (the painter's account and API):
    about 4 minutes to install and load, then roughly real time for the speech (test 2026-12-13: 5.6 s of speech in
    4.8 s on a T4).
  * It reads in the channel's own voice: the newest Orpheus clip the studio made for the same voice (Puck -> Orpheus
    "daniel") is sent along as the voice to follow, so a channel sounds the same whichever of the two read a video.
    With no such clip, a male voice is not attempted (Chatterbox's built-in voice is a woman's).
  * A video is voiced whole or not at all, so it never mixes two voices; any failure hands it to Kokoro.
"""
from __future__ import annotations

import base64
import io
import json
import re
import time
import wave

import numpy as np

from ..core.logging_setup import get_logger
from ..database.repo import get_setting
from .kokoro_tts import GEMINI_MALE, clean_text

log = get_logger("chatterbox_tts")

PROVIDER = "kaggle_chatterbox"
MODEL_ID = "ResembleAI/chatterbox (Kaggle T4)"
SLUG = "stickframe-voice"
SR = 24000
MAX_CHUNK = 280          # characters a generation is asked to read; longer lines are cut at sentence breaks
MAX_PIECES = 400
JOIN_PAUSE_S = 0.12
MAX_REPUSH = 2       # stuck runs cleared and pushed again within one video's wait
POLL_S = 20
MAX_WAIT_S = 50 * 60
QUEUE_LIMIT_S = 15 * 60
REF_MIN_S, REF_MAX_S = 4.0, 9.0
REF_SR = 16000

KERNEL_TEMPLATE = r'''
import base64, json, os, subprocess, sys, time, traceback
OUT = "/kaggle/working"
out = {"t0": time.time()}
PIECES = json.loads(base64.b64decode("@@PIECES_B64@@").decode())
REF = "@@REF_B64@@"
try:
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "chatterbox-tts", "torchvision==0.21.0"],
                       capture_output=True, text=True)
    out["pip_s"] = round(time.time() - out["t0"], 1)
    out["pip_tail"] = (r.stdout + r.stderr)[-400:]
    import torchaudio as ta
    from chatterbox.tts import ChatterboxTTS
    t = time.time()
    m = ChatterboxTTS.from_pretrained(device="cuda")
    out["load_s"] = round(time.time() - t, 1)
    prompt = None
    if REF:
        prompt = os.path.join(OUT, "voice_ref.wav")
        open(prompt, "wb").write(base64.b64decode(REF))
    secs, errs = {}, {}
    for i, s in enumerate(PIECES):
        name = "v%03d" % i
        try:
            t = time.time()
            wav = m.generate(s, audio_prompt_path=prompt, exaggeration=0.5, cfg_weight=0.5)
            ta.save(os.path.join(OUT, name + ".wav"), wav, m.sr)
            secs[name] = round(time.time() - t, 1)
        except Exception as e:
            errs[name] = str(e)[:300]
    if prompt:
        os.remove(prompt)
    out.update(secs=secs, errors=errs)
except Exception:
    out["fatal"] = traceback.format_exc()[-3000:]
json.dump(out, open(os.path.join(OUT, "result.json"), "w"))
'''


# Owner 2026-12-14: "When Orpheus runs out for the day, keep coming with Chatterbox." Kaggle's two GPU places were taken
# most of 2026-12-13, and every Short after the Orpheus allowance fell to Kokoro. A busy Kaggle is now waited out.
BUSY_WAIT_S = 90 * 60     # how long a video waits for one of Kaggle's GPU places before it gives up
BUSY_RETRY_S = 5 * 60


class ChatterboxUnavailable(Exception):
    pass


class ChatterboxBusy(ChatterboxUnavailable):
    """Kaggle had no GPU place for the whole wait."""


def enabled() -> bool:
    """Chatterbox is the voice after Orpheus whenever Kaggle is set up; a busy or paused Kaggle is waited for."""
    from ..painting import kaggle_painter as kp
    return bool(get_setting("tts_fallback_chatterbox", True)) and kp.configured()


def kokoro_allowed() -> bool:
    """Kokoro reads a video only when Chatterbox can't exist here at all, or the owner turns it back on."""
    return bool(get_setting("tts_kokoro_last_resort", False)) or not enabled()


WORDS_FOR = {"short": 330, "long": 1100}   # the longest script of each format (playbook "story", a long video)


def voice_open(fmt: str = "short") -> tuple[bool, str]:
    """Can a new video of this format get its voice now? Orpheus when the longest such script fits what is left of
    today's free allowance, else Chatterbox on Kaggle, unless the weekly GPU quota is spent or our own voice run is
    stuck in Kaggle's queue (the voice never runs beside it). 2026-12-14: with Orpheus spent and the voice run stuck,
    a Short was still started, and spent its storyboard, paintings and an hour and a half before failing."""
    from ..painting import kaggle_painter as kp
    from . import orpheus_tts
    if fmt == "short" and orpheus_tts.fits(["Word word word word word word word word, word word." ] * (WORDS_FOR["short"] // 10)):
        return True, "Orpheus"
    if not enabled():
        return False, "Orpheus has no room left today and Kaggle is not set up"
    if kp.quota_paused_until() > time.time():
        return False, "Orpheus has no room left today and Kaggle's weekly GPU quota is spent"
    stuck = kp.stuck_runs().get(SLUG)
    if stuck:
        return False, ("Orpheus has no room left today and our voice run has been stuck in Kaggle's queue since "
                       + time.strftime("%H:%M UTC", time.gmtime(stuck)))
    cleared = kp.jammed(SLUG)
    if cleared:
        return False, ("Orpheus has no room left today and Kaggle started none of our voice runs; the last was "
                       "cleared as stuck at " + time.strftime("%H:%M UTC", time.gmtime(cleared)))
    return True, "Chatterbox"


def pieces(text: str) -> list[str]:
    from .orpheus_tts import chunks
    return chunks(clean_text(text or ""), MAX_CHUNK)


REF_LINE = ("Here is the part nobody tells you. The price was never about the thing itself, "
            "it was about how many people wanted it at the same moment.")


def _ref_wav(x: np.ndarray) -> bytes | None:
    nz = np.flatnonzero(np.abs(x) > 0.01)
    if len(nz) < REF_MIN_S * REF_SR:
        return None
    x = x[nz[0]:nz[-1] + 1][: int(REF_MAX_S * REF_SR)]
    if len(x) < REF_MIN_S * REF_SR:
        return None
    x = x / max(1e-6, float(np.max(np.abs(x)))) * 0.9
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(REF_SR)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def reference_clip(gemini_voice: str | None) -> bytes | None:
    """A few seconds of the channel's own voice as a 16 kHz mono WAV: an Orpheus clip of the same project voice from
    narration the studio already made, else one kept from before, else one line asked of Orpheus now and kept. None
    when there is none (Orpheus's free day may be spent)."""
    from ..audio import audio_io
    from ..core.paths import CACHE_DIR, from_root, safe_filename
    from ..database.db import session_scope
    from ..database.models import AudioSegment
    voice = (gemini_voice or "").strip()
    with session_scope() as s:
        rows = (s.query(AudioSegment.path, AudioSegment.duration)
                .filter(AudioSegment.source == "orpheus", AudioSegment.voice == voice, AudioSegment.path.isnot(None),
                        AudioSegment.duration >= REF_MIN_S)
                .order_by(AudioSegment.updated_at.desc()).limit(12).all())
    for path, _dur in rows:
        try:
            ref = _ref_wav(audio_io.load_any(from_root(path), REF_SR))
        except Exception:  # noqa: BLE001 - a missing or unreadable file: try the next clip
            continue
        if ref:
            return ref
    kept = CACHE_DIR / "voice_refs" / f"orpheus_{safe_filename(voice or 'default')}.wav"
    if kept.exists():
        return kept.read_bytes()
    try:
        from .orpheus_tts import OrpheusTTS, enabled as orpheus_on
        if not orpheus_on():
            return None
        res = OrpheusTTS().synthesize(REF_LINE, voice)
        x = _read(res["wav"])
        x = np.interp(np.linspace(0, len(x) - 1, int(len(x) * REF_SR / SR)), np.arange(len(x)), x).astype(np.float32)
        ref = _ref_wav(x)
    except Exception as e:  # noqa: BLE001 - Orpheus refused (its day is spent): no clip to follow
        log.info("no Orpheus reference clip: %s", str(e)[:200])
        return None
    if ref:
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_bytes(ref)
    return ref


def build_source(all_pieces: list[str], ref: bytes | None) -> str:
    return (KERNEL_TEMPLATE.replace("@@PIECES_B64@@", base64.b64encode(json.dumps(all_pieces).encode()).decode())
            .replace("@@REF_B64@@", base64.b64encode(ref).decode() if ref else ""))


def _read(b: bytes) -> np.ndarray:
    with wave.open(io.BytesIO(b)) as w:
        if w.getsampwidth() != 2:
            raise ValueError("unexpected sample width")
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
        if w.getnchannels() > 1:
            x = x.reshape(-1, w.getnchannels()).mean(axis=1)
        if w.getframerate() != SR:
            n = int(round(len(x) * SR / w.getframerate()))
            x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
    return x


def _wav(x: np.ndarray) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def narrate(lines: list[str], gemini_voice: str | None, wait_s: float = BUSY_WAIT_S, sleep=time.sleep) -> dict:
    """Voice every line in one Kaggle run. Returns {wavs: [bytes per line], model, voice, wall_s}. Raises
    ChatterboxUnavailable unless every line came back; ChatterboxBusy when Kaggle had no GPU place for `wait_s`."""
    import fcntl

    import httpx

    from ..painting import kaggle_painter as kp
    if not enabled():
        raise ChatterboxUnavailable("Kaggle is not set up.")
    male = (gemini_voice or "").strip() in GEMINI_MALE
    ref = reference_clip(gemini_voice)
    if ref is None and male:
        raise ChatterboxUnavailable(f"no Orpheus clip of the {gemini_voice} voice to follow yet; Chatterbox's own voice is a woman's")
    split = [pieces(t) for t in lines]
    flat = [p for ps in split for p in ps]
    if not flat or len(flat) > MAX_PIECES:
        raise ChatterboxUnavailable(f"{len(flat)} pieces to read")
    t0 = time.time()
    with open("/tmp/stickframe-kaggle-voice.lock", "w") as lock, httpx.Client() as c:
        fcntl.flock(lock, fcntl.LOCK_EX)
        deadline = t0 + wait_s
        src = build_source(flat, ref)
        pushed = None
        while True:
            left_paused = kp.quota_paused_until() - time.time()
            mine = kp.own_run(c, SLUG)
            if mine and mine.get("key") == kp.work_key(src) and mine["status"] != "stuck":
                # our own earlier run of these same lines is still in Kaggle's queue or running: take it, never
                # push a second one beside it (that is how two forgotten runs once held both GPU places for hours)
                log.info("chatterbox takes over its own earlier run of the same lines (%s)", mine["status"])
                pushed = float(mine.get("t") or time.time())
                break
            if left_paused > 0:
                why = f"Kaggle's weekly GPU quota is spent ({kp._state().get('why') or 'quota'})"
                if time.time() + left_paused > deadline:
                    raise ChatterboxBusy(why)
            elif mine and mine["status"] == "stuck":
                why = "our earlier voice run is stuck in Kaggle's queue; it is waited for until it is stopped on Kaggle"
            elif mine:
                why = f"our earlier voice run is still {mine['status']} on Kaggle; it is waited for, not stacked"
            else:
                try:
                    kp._push(src, c, SLUG)
                    pushed = time.time()
                    break
                except kp.PainterUnavailable as e:
                    why = str(e)
                    if "quota" in why.lower():
                        raise ChatterboxBusy(why) from e
            if time.time() + BUSY_RETRY_S > deadline:
                raise ChatterboxBusy(f"Kaggle stayed busy for {wait_s / 60:.0f} minutes ({why[:160]})")
            log.info("chatterbox waits for a Kaggle GPU place: %s", why[:160])
            sleep(max(1.0, min(BUSY_RETRY_S, left_paused)) if left_paused > 0 else BUSY_RETRY_S)
        sleep(POLL_S)
        st, started = "queued", False
        # the run is ours and already in Kaggle's queue: leaving it there would hold one of the two GPU places
        # for nothing, so it is waited for until the video's wait is over
        queue_limit = max(QUEUE_LIMIT_S, deadline - pushed)
        repushes = 0
        while time.time() - pushed < MAX_WAIT_S + queue_limit:
            st = kp._status(c, SLUG)
            if st in kp.ENDED:
                kp.forget_run(SLUG)
                break
            started = started or st == "running"
            if not started and time.time() - pushed > kp.STUCK_S and repushes < MAX_REPUSH:
                # 2026-12-14: a voice run sat in Kaggle's queue from 18:40 and this wait only read its status, so the
                # stuck-run rule (own_run: delete our kernel, push again) never ran while a Short waited on it
                if kp.own_run(c, SLUG) is None:      # it was cleared (or ended): push the same lines again at once
                    kp._push(src, c, SLUG)
                    pushed, repushes = time.time(), repushes + 1
                    log.info("chatterbox pushed its lines again after clearing a run stuck in Kaggle's queue")
                    sleep(POLL_S)
                    continue
            if not started and time.time() - pushed > queue_limit:
                # still written down: the next try of these lines takes this run, and no other voice run is stacked
                raise ChatterboxBusy(f"Kaggle had no free GPU for {queue_limit // 60:.0f} minutes")
            sleep(POLL_S)
        if st != "complete":
            raise ChatterboxUnavailable(f"Kaggle voice run ended as '{st}' after {time.time() - t0:.0f} s")
        user = kp._creds()[0]
        code, data = kp._call(c, "ListKernelSessionOutput", {"userName": user, "kernelSlug": SLUG, "pageSize": 500})
        if code >= 400:
            raise ChatterboxUnavailable(f"Kaggle output list failed: HTTP {code}")
        files, meta = {}, {}
        for f in data.get("files") or []:
            name, url = str(f.get("fileName", "")), str(f.get("url", ""))
            if not url.startswith("https://"):
                continue
            if re.fullmatch(r"v\d{3}\.wav", name):
                files[name] = c.get(url, timeout=120, follow_redirects=True).content
            elif name == "result.json":
                try:
                    meta = json.loads(c.get(url, timeout=60, follow_redirects=True).content)
                except ValueError:
                    meta = {}
    if meta.get("fatal"):
        raise ChatterboxUnavailable("the Kaggle voice run failed: " + str(meta["fatal"]).strip().splitlines()[-1][:200])
    wavs, k = [], 0
    gap = np.zeros(int(JOIN_PAUSE_S * SR), dtype=np.float32)
    for ps in split:
        parts = []
        for _ in ps:
            b = files.get(f"v{k:03d}.wav")
            k += 1
            if not b:
                raise ChatterboxUnavailable(f"piece {k - 1} came back empty ({(meta.get('errors') or {}).get(f'v{k - 1:03d}', 'no file')})")
            parts += [_read(b), gap]
        wavs.append(_wav(np.concatenate(parts[:-1])))
    log.info("chatterbox voiced %d lines (%d pieces) in %.0f s", len(lines), len(flat), time.time() - t0)
    return {"wavs": wavs, "model": MODEL_ID, "voice": f"follows the Orpheus {gemini_voice} voice" if ref else "chatterbox default",
            "wall_s": round(time.time() - t0, 1), "load_s": meta.get("load_s"), "pip_s": meta.get("pip_s")}
