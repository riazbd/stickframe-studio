"""Kokoro TTS - local, offline narration used when the Gemini free tier's daily quota is spent.

Owner's decision (2026-12-10): add Kokoro as the quota fallback, overriding prompt.txt's "Gemini only" line.
  * Runs entirely on this machine (onnxruntime, CPU). No network call, no key, no cost.
  * Model: Kokoro-82M v1.0 (Apache-2.0) via the kokoro-onnx package (MIT). Its phonemizer and the
    bundled espeak-ng library are GPL-3.0: fine for local use; redistributing the app carries GPL terms.
  * Files live in <root>/models/kokoro and are checked against pinned SHA-256 hashes before loading
    (`scripts/get_kokoro.py` downloads them).
"""
from __future__ import annotations

import hashlib
import io
import re
import threading
import time
import wave
from pathlib import Path

import numpy as np

from ..core.logging_setup import get_logger
from ..core.paths import ROOT, resolve_inside
from ..database.repo import get_setting
from .base import NotConfigured, ProviderError

log = get_logger("kokoro_tts")

MODEL_DIR = ROOT / "models" / "kokoro"
FILES = {
    "kokoro-v1.0.onnx": "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}
RELEASE_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
MODEL_ID = "kokoro-82m-v1.0"
MAX_CHARS = 1800

# Gemini's prebuilt voices by gender (Google's voice list), so a project's chosen voice keeps its gender.
GEMINI_MALE = {"Puck", "Charon", "Fenrir", "Orus", "Enceladus", "Iapetus", "Umbriel", "Algieba", "Algenib",
               "Rasalgethi", "Alnilam", "Schedar", "Achird", "Zubenelgenubi", "Sadachbia", "Sadaltager"}
# The highest-graded American English voices in Kokoro v1.0.
DEFAULT_FEMALE = "af_heart"
DEFAULT_MALE = "am_michael"
# American English voices offered in Settings, best graded first.
VOICES = {"kokoro_voice_female": ["af_heart", "af_bella", "af_nicole", "af_aoede", "af_kore", "af_sarah", "af_nova", "af_sky"],
          "kokoro_voice_male": ["am_michael", "am_fenrir", "am_puck", "am_echo", "am_eric", "am_liam", "am_onyx", "am_adam"]}

# Kokoro v1.0 has namesakes of some Gemini voices: keep the same voice when Gemini's quota runs out
# (owner, 2026-12-12: "voice will be Puck's voice, from Gemini and also from Kokoro").
TWINS = {"Puck": "am_puck", "Fenrir": "am_fenrir", "Kore": "af_kore", "Aoede": "af_aoede"}

_lock = threading.Lock()
_engine = None
_verified: set[str] = set()


def model_paths() -> dict[str, Path]:
    return {name: resolve_inside(MODEL_DIR, name) for name in FILES}


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def status() -> dict:
    """Cheap readiness check (no hashing, no model load)."""
    try:
        import kokoro_onnx  # noqa: F401
    except ImportError:
        return {"ready": False, "detail": "Package kokoro-onnx is not installed (pip install -r requirements.txt)."}
    missing = [n for n, p in model_paths().items() if not p.is_file()]
    if missing:
        return {"ready": False, "detail": f"Model files missing in models/kokoro: {', '.join(missing)}. Run scripts/get_kokoro.py."}
    return {"ready": True, "detail": f"Local Kokoro ({MODEL_ID}) is installed."}


def enabled() -> bool:
    return bool(get_setting("tts_fallback_kokoro", True))


def _load():
    global _engine
    with _lock:
        if _engine is not None:
            return _engine
        st = status()
        if not st["ready"]:
            raise NotConfigured(st["detail"], provider="kokoro")
        paths = model_paths()
        for name, p in paths.items():
            if name not in _verified:
                if _sha256(p) != FILES[name]:
                    raise ProviderError(f"models/kokoro/{name} does not match its pinned hash; re-run scripts/get_kokoro.py.",
                                        provider="kokoro")
                _verified.add(name)
        from kokoro_onnx import Kokoro
        _engine = Kokoro(str(paths["kokoro-v1.0.onnx"]), str(paths["voices-v1.0.bin"]))
        return _engine


def voice_for(gemini_voice: str | None) -> str:
    """Map the project's Gemini voice to its Kokoro namesake, else a Kokoro voice of the same gender (settings)."""
    name = (gemini_voice or "").strip()
    if name in TWINS:
        return TWINS[name]
    male = name in GEMINI_MALE
    key = "kokoro_voice_male" if male else "kokoro_voice_female"
    return str(get_setting(key, DEFAULT_MALE if male else DEFAULT_FEMALE))


_TAGS = {"<short pause>": ",", "<long pause>": "."}


def clean_text(text: str) -> str:
    """Gemini audio tags mean nothing to Kokoro: pauses become punctuation, the rest are dropped."""
    for tag, rep in _TAGS.items():
        text = text.replace(tag, rep)
    text = re.sub(r"<[^<>]{1,40}>", " ", text)
    text = re.sub(r"\s+([,.])", r"\1", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def _wav_bytes(samples: np.ndarray, sr: int) -> bytes:
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


class KokoroTTS:
    id = "kokoro"

    def synthesize(self, text: str, voice: str | None = None, speed: float = 1.0) -> dict:
        text = clean_text(text or "")
        if not text:
            raise ProviderError("Empty narration text", provider="kokoro")
        if len(text) > MAX_CHARS:
            raise ProviderError(f"Segment too long ({len(text)} chars > {MAX_CHARS}).", provider="kokoro")
        engine = _load()
        kvoice = voice if voice and voice in set(engine.get_voices()) else voice_for(voice)
        t0 = time.perf_counter()
        with _lock:  # one synthesis at a time: onnxruntime already uses every core
            samples, sr = engine.create(text, voice=kvoice, speed=max(0.7, min(1.3, float(speed))), lang="en-us")
        lat = int((time.perf_counter() - t0) * 1000)
        log.info("kokoro narration", extra={"voice": kvoice, "latency_ms": lat, "seconds": round(len(samples) / sr, 2)})
        return {"wav": _wav_bytes(np.asarray(samples, dtype=np.float32), int(sr)), "model": MODEL_ID, "voice": kvoice,
                "latency_ms": lat, "mime": "audio/wav"}
