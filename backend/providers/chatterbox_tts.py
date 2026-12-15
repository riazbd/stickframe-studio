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
# Phase B (owner 2026-12-15, "Pin the exact Orpheus and Chatterbox model checkpoints, dependencies and
# configurations"): the run installs exact versions, loads the model files of one fixed revision and checks their
# hashes before use, and records what it ran with in result.json.
PIP_PINS = ["chatterbox-tts==0.1.7", "torch==2.6.0", "torchaudio==2.6.0", "torchvision==0.21.0"]
HF_REPO = "ResembleAI/chatterbox"
HF_REVISION = "5bb1f6ee58e50c3b8d408bc82a6d3740c2db6e18"   # read 2026-12-15 (lastModified 2026-06-10)
# file -> sha256 (large files), or "git:<blob sha1>" for the small file stored without LFS
HF_FILES = {
    "ve.safetensors": "f0921cab452fa278bc25cd23ffd59d36f816d7dc5181dd1bef9751a7fb61f63c",
    "t3_cfg.safetensors": "914cb1696f47527fe8852ca8f1fe1fa63cb34f76f9c715e84e067b744dd0da81",
    "s3gen.safetensors": "2b78103c654207393955e4900aac14a12de8ef25f4b09424f1ef91941f161d4e",
    "tokenizer.json": "git:abd07c710243ba89bf1b21780e7c37ddde92334e",
    "conds.pt": "6552d70568833628ba019c6b03459e77fe71ca197d5c560cef9411bee9d87f4e",
}
# chatterbox-tts 0.1.7 defaults, now written down instead of implied; the same seed scheme makes a run repeatable
GEN = {"exaggeration": 0.5, "cfg_weight": 0.5, "temperature": 0.8, "repetition_penalty": 1.2, "min_p": 0.05, "top_p": 1.0}
SEED = 20261215

# The voice to follow. Chatterbox reads it at 24 kHz for its decoder's voice (first 10 s) and at 16 kHz for its
# speaker embedding and prompt (first 6 s). Before 2026-12-15 the studio sent a 16 kHz clip, so the decoder's voice
# had nothing above 8 kHz to copy, and the clip was cut at a fixed 9 s, often mid-word. Orpheus speaks at 24 kHz, so
# its clip now goes at its own rate (never upsampled), cut at a pause, at a steady speech level.
REF_SR = 24000
REF_MIN_S, REF_MAX_S = 5.0, 10.0
REF_RMS_DB, REF_PEAK_DB = -20.0, -1.0

KERNEL_TEMPLATE = r"""
import base64, hashlib, json, os, random, subprocess, sys, time, traceback
OUT = "/kaggle/working"
out = {"t0": time.time()}
import zlib
JOB = json.loads(zlib.decompress(base64.b64decode("@@JOB_B64@@")).decode())


def digest(path, kind):
    h = hashlib.sha1() if kind == "git" else hashlib.sha256()
    if kind == "git":
        h.update(b"blob %d\0" % os.path.getsize(path))
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


try:
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-q"] + JOB["pins"], capture_output=True, text=True)
    out["pip_s"] = round(time.time() - out["t0"], 1)
    out["pip_tail"] = (r.stdout + r.stderr)[-400:]
    import importlib.metadata as md
    import numpy as np
    import torch
    import torchaudio as ta
    from huggingface_hub import hf_hub_download
    from chatterbox.tts import ChatterboxTTS
    vers = {}
    for name in ("chatterbox-tts", "torch", "torchaudio", "torchvision", "transformers", "librosa", "resemble-perth",
                 "huggingface-hub", "safetensors", "numpy"):
        try:
            vers[name] = md.version(name)
        except Exception:
            vers[name] = None
    out["versions"] = vers
    out["gpu"] = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "none"
    t = time.time()
    hashes, folder = {}, None
    for name, want in JOB["hf"]["files"].items():
        path = hf_hub_download(JOB["hf"]["repo"], name, revision=JOB["hf"]["revision"])
        folder = os.path.dirname(path)
        kind, want = ("git", want[4:]) if want.startswith("git:") else ("sha256", want)
        got = digest(path, kind)
        hashes[name] = got
        if got != want:
            raise RuntimeError("model file %s does not match its pinned hash" % name)
    out["hashes_ok"] = hashes
    m = ChatterboxTTS.from_local(folder, "cuda")
    out["load_s"] = round(time.time() - t, 1)
    secs, errs = {}, {}
    for cfg in JOB["configs"]:
        g = cfg["gen"]
        prompt = None
        if cfg.get("ref"):
            data = base64.b64decode(JOB["refs"][cfg["ref"]])
            prompt = os.path.join(OUT, "voice_ref_%s.%s" % (cfg["ref"], "flac" if data[:4] == b"fLaC" else "wav"))
            open(prompt, "wb").write(data)
        if prompt and cfg.get("once", True):
            m.prepare_conditionals(prompt, exaggeration=g["exaggeration"])   # one voice for the whole run
        for i, s in enumerate(JOB["pieces"]):
            gi = g
            if isinstance(s, dict):          # a piece with its own performance setting of the same voice
                gi = dict(g, **(s.get("gen") or {}))
                s = s["text"]
            name = "%sv%03d" % (cfg.get("tag", ""), i)
            seed = JOB["seed"] + i
            random.seed(seed)
            np.random.seed(seed)
            torch.manual_seed(seed)
            torch.cuda.manual_seed_all(seed)
            try:
                t = time.time()
                again = prompt if (prompt and not cfg.get("once", True)) else None
                wav = m.generate(s, audio_prompt_path=again, **gi)
                ta.save(os.path.join(OUT, name + ".wav"), wav, m.sr)
                secs[name] = round(time.time() - t, 1)
            except Exception as e:
                errs[name] = str(e)[:300]
        if prompt:
            os.remove(prompt)
    out.update(secs=secs, errors=errs, sr=m.sr)
    if JOB.get("speaker_sim"):
        exec(base64.b64decode(JOB["speaker_sim"]).decode())
except Exception:
    out["fatal"] = traceback.format_exc()[-3000:]
json.dump(out, open(os.path.join(OUT, "result.json"), "w"))
"""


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


def _speech_rms_db(x: np.ndarray, sr: int) -> float:
    from ..audio import audio_io
    env = audio_io.rms_envelope(x, sr, 0.02)
    loud = env[env > 10 ** (-45 / 20)]
    return 20 * np.log10(float(np.sqrt(np.mean(loud ** 2))) + 1e-12) if len(loud) else -120.0


def prepare_reference(x: np.ndarray, sr: int = REF_SR) -> tuple[np.ndarray, dict] | None:
    """Speech-only reference of REF_MIN_S..REF_MAX_S seconds, ending at a pause (or the clip's own end), at a steady
    speech level with a peak ceiling. Never resampled here: the caller gives it at its own rate."""
    from ..audio import audio_io
    x = np.asarray(x, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if not len(x):
        return None
    a, b = audio_io.speech_bounds(x, sr, -45.0)
    x = x[int(a * sr):int(b * sr)]
    dur = len(x) / sr
    if dur < REF_MIN_S:
        return None
    cut_how = "whole clip"
    if dur > REF_MAX_S:
        pauses = [(s0, s1) for s0, s1 in audio_io.find_silences(x, sr, -40.0, 0.12, 0.01) if REF_MIN_S <= s0 <= REF_MAX_S]
        if pauses:
            end = pauses[-1][0] + 0.03
            cut_how = "at a pause"
        else:  # no pause in the window: cut at its quietest 20 ms, with a short fade, rather than mid-sound
            env = audio_io.rms_envelope(x, sr, 0.02)
            hop = len(x) / max(1, len(env))
            lo, hi = int(REF_MIN_S * sr / hop), int(REF_MAX_S * sr / hop)
            end = (lo + int(np.argmin(env[lo:hi]))) * hop / sr
            cut_how = "at the quietest point"
        x = x[:int(end * sr)]
    fade = int(0.02 * sr)
    if len(x) > 2 * fade:
        x = x.copy()
        x[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    gain = 10 ** ((REF_RMS_DB - _speech_rms_db(x, sr)) / 20)
    peak = float(np.max(np.abs(x))) * gain
    ceiling = 10 ** (REF_PEAK_DB / 20)
    if peak > ceiling:
        gain *= ceiling / peak
    x = (x * gain).astype(np.float32)
    info = {"sr": sr, "seconds": round(len(x) / sr, 3), "cut": cut_how,
            "speech_rms_db": round(_speech_rms_db(x, sr), 1),
            "peak_db": round(20 * np.log10(float(np.max(np.abs(x))) + 1e-12), 1)}
    return x, info


def _pcm_wav(x: np.ndarray, sr: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def _ref_wav(x: np.ndarray, sr: int = REF_SR) -> bytes | None:
    got = prepare_reference(x, sr)
    return _pcm_wav(got[0], sr) if got else None


def reference_clip(gemini_voice: str | None) -> bytes | None:
    """5-10 s of the channel's own voice as a 24 kHz mono WAV: an Orpheus clip of the same project voice from
    narration the studio already made (its untouched 24 kHz original when kept), else one kept from before, else one
    line asked of Orpheus now and kept. None when there is none (Orpheus's free day may be spent)."""
    from ..audio import audio_io
    from ..core.paths import CACHE_DIR, from_root, safe_filename
    from ..database.db import session_scope
    from ..database.models import AudioSegment
    voice = (gemini_voice or "").strip()
    with session_scope() as s:
        rows = (s.query(AudioSegment.original_path, AudioSegment.path, AudioSegment.duration)
                .filter(AudioSegment.source == "orpheus", AudioSegment.voice == voice, AudioSegment.path.isnot(None),
                        AudioSegment.duration >= REF_MIN_S)
                .order_by(AudioSegment.updated_at.desc()).limit(12).all())
    for original, path, _dur in rows:
        for cand in (original, path):
            if not cand:
                continue
            try:
                # Orpheus's own file is 24 kHz; the processed copy is 48 kHz and comes DOWN to 24 kHz
                ref = _ref_wav(audio_io.load_any(from_root(cand), REF_SR))
            except Exception:  # noqa: BLE001 - a missing or unreadable file: try the next clip
                continue
            if ref:
                return ref
    # "_24k": references kept before 2026-12-15 were 16 kHz and are not reused
    kept = CACHE_DIR / "voice_refs" / f"orpheus_{safe_filename(voice or 'default')}_24k.wav"
    if kept.exists():
        return kept.read_bytes()
    try:
        from .orpheus_tts import OrpheusTTS, enabled as orpheus_on
        if not orpheus_on():
            return None
        res = OrpheusTTS().synthesize(REF_LINE, voice)
        ref = _ref_wav(*_read_native(res["wav"]))
    except Exception as e:  # noqa: BLE001 - Orpheus refused (its day is spent): no clip to follow
        log.info("no Orpheus reference clip: %s", str(e)[:200])
        return None
    if ref:
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_bytes(ref)
    return ref


def reference_info(ref: bytes | None) -> dict | None:
    if not ref:
        return None
    import hashlib
    with wave.open(io.BytesIO(ref)) as w:
        sr, n = w.getframerate(), w.getnframes()
    return {"sha256": hashlib.sha256(ref).hexdigest(), "sr": sr, "seconds": round(n / sr, 3)}


def make_job(all_pieces: list[str], refs: dict[str, bytes], configs: list[dict], speaker_sim: str | None = None) -> dict:
    return {"pins": PIP_PINS, "hf": {"repo": HF_REPO, "revision": HF_REVISION, "files": HF_FILES}, "seed": SEED,
            "pieces": all_pieces, "refs": {k: base64.b64encode(v).decode() for k, v in refs.items()},
            "configs": configs, "speaker_sim": base64.b64encode(speaker_sim.encode()).decode() if speaker_sim else None}


def styled_pieces(split: list[list[str]], styles: list[dict] | None) -> list:
    """Kernel pieces: plain text, or {"text", "gen"} where a line's style changes a setting of the same voice."""
    out = []
    for i, ps in enumerate(split):
        gen = dict((styles[i].get("gen") or {})) if styles is not None else {}
        bad = set(gen) - set(GEN)
        if bad:
            raise ValueError(f"unknown generation settings {sorted(bad)}")
        out += [{"text": p, "gen": gen} if gen else p for p in ps]
    return out


def build_source(all_pieces: list, ref: bytes | None) -> str:
    """The production run: one voice, conditionals prepared once, the pinned generation settings."""
    cfg = {"tag": "", "ref": "main" if ref else None, "once": True, "gen": dict(GEN)}
    return build_job_source(make_job(all_pieces, {"main": ref} if ref else {}, [cfg]))


KERNEL_MAX_CHARS = 1_000_000   # Kaggle refuses a kernel source of 1 MB or more


def build_job_source(job: dict) -> str:
    import zlib
    src = KERNEL_TEMPLATE.replace("@@JOB_B64@@", base64.b64encode(zlib.compress(json.dumps(job).encode(), 9)).decode())
    if len(src) >= KERNEL_MAX_CHARS:
        raise ChatterboxUnavailable(f"the Kaggle job is {len(src)} characters; Kaggle takes under {KERNEL_MAX_CHARS}")
    return src


def _read_native(b: bytes) -> tuple[np.ndarray, int]:
    with wave.open(io.BytesIO(b)) as w:
        if w.getsampwidth() != 2:
            raise ValueError("unexpected sample width")
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
        if w.getnchannels() > 1:
            x = x.reshape(-1, w.getnchannels()).mean(axis=1)
    return x, sr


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


def narrate(lines: list[str], gemini_voice: str | None, wait_s: float = BUSY_WAIT_S, sleep=time.sleep,
            styles: list[dict] | None = None) -> dict:
    """Voice every line in one Kaggle run. Returns {wavs: [bytes per line], model, voice, wall_s}. Raises
    ChatterboxUnavailable unless every line came back; ChatterboxBusy when Kaggle had no GPU place for `wait_s`.
    `styles` (voice_selection.plan, one per line) gives each line its performance setting of the same voice."""
    import fcntl

    import httpx

    from ..painting import kaggle_painter as kp
    if not enabled():
        raise ChatterboxUnavailable("Kaggle is not set up.")
    male = (gemini_voice or "").strip() in GEMINI_MALE
    ref = reference_clip(gemini_voice)
    if ref is None and male:
        raise ChatterboxUnavailable(f"no Orpheus clip of the {gemini_voice} voice to follow yet; Chatterbox's own voice is a woman's")
    if styles is not None and len(styles) != len(lines):
        raise ValueError(f"{len(styles)} styles for {len(lines)} lines")
    split = [pieces(t) for t in lines]
    flat = [p for ps in split for p in ps]
    if not flat or len(flat) > MAX_PIECES:
        raise ChatterboxUnavailable(f"{len(flat)} pieces to read")
    job_pieces = styled_pieces(split, styles)
    t0 = time.time()
    with open("/tmp/stickframe-kaggle-voice.lock", "w") as lock, httpx.Client() as c:
        fcntl.flock(lock, fcntl.LOCK_EX)
        deadline = t0 + wait_s
        src = build_source(job_pieces, ref)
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
            "wall_s": round(time.time() - t0, 1), "load_s": meta.get("load_s"), "pip_s": meta.get("pip_s"),
            "provenance": {"pins": PIP_PINS, "hf_repo": HF_REPO, "hf_revision": HF_REVISION, "gen": GEN, "seed": SEED,
                           "reference": reference_info(ref), "versions": meta.get("versions"), "gpu": meta.get("gpu"),
                           "hashes_checked": sorted(meta.get("hashes_ok") or {}),
                           "styles": [{"style": x.get("style"), "config": x.get("config"), "gen": dict(GEN, **(x.get("gen") or {}))}
                                      for x in styles] if styles is not None else None}}
