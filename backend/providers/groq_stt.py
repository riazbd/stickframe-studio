"""Groq Whisper speech-to-text: hears what a narration clip actually says, so it can be checked against the script.

Phase B (owner 2026-12-15): "Add generated-speech versus original-script verification to detect missing, repeated
and incorrect words." Free plan only.
  * Model whisper-large-v3-turbo, read from Groq's model list on 2026-12-15; the free plan's response headers
    showed 100 requests a day for it. A whole video is checked in ONE request: its clips are joined with silence
    between them and the words are given back to each clip by time, so a day holds many videos' checks.
  * Results are cached by the audio's SHA-256, so checking the same take twice costs nothing.
  * Whisper hears with a language model, so it can quietly "correct" a voice (smooth over a repeated word, or
    hear the word it expected). It is one opinion; speech_check adds the local aligner's per-word evidence.
  * The key is GROQ_API_KEY; it travels only in the Authorization header.
"""
from __future__ import annotations

import hashlib
import time

from ..core import secrets
from ..core.logging_setup import register_secret
from . import http, quota
from .base import NotConfigured, ProviderError, QuotaExhausted, map_http_error
from .model_catalog import GROQ_BASE

PROVIDER = "groq_stt"
MODEL_ID = "whisper-large-v3-turbo"
REQUESTS_PER_DAY = 90          # Groq's headers said 100 on 2026-12-15; a few kept spare
MAX_BYTES = 24 * 1024 * 1024   # free plan takes files up to 25 MB


def enabled() -> bool:
    return bool(secrets.get_secret("GROQ_API_KEY"))


def room_today() -> int:
    return max(0, REQUESTS_PER_DAY - quota.usage_today(PROVIDER)["requests"])


def transcribe(wav: bytes, purpose: str = "speech_check", timeout: float = 120.0) -> dict:
    """WAV bytes -> {"text", "words": [{"word", "start", "end"}], "model", "request_id", "cached"}."""
    if len(wav) > MAX_BYTES:
        raise ProviderError("audio too large for one Whisper request", provider=PROVIDER, model=MODEL_ID)
    digest = hashlib.sha256(wav).hexdigest()
    key = quota.cache_key(PROVIDER, MODEL_ID, {"sha256": digest, "granularity": "word", "language": "en"})
    hit = quota.cache_get(key)
    if hit:
        quota.record(PROVIDER, MODEL_ID, True, 200, purpose=purpose, cached=True)
        return {**hit, "cached": True}
    if room_today() <= 0:
        raise QuotaExhausted(f"Whisper free daily allowance used. {quota.reset_note(PROVIDER)}", provider=PROVIDER)
    v = secrets.get_secret("GROQ_API_KEY")
    if not v:
        raise NotConfigured("GROQ_API_KEY is not stored.", provider=PROVIDER)
    register_secret(v)
    data = {"model": MODEL_ID, "response_format": "verbose_json", "language": "en", "temperature": "0",
            "timestamp_granularities[]": ["word", "segment"]}
    t0 = time.perf_counter()
    try:
        with http.client(timeout) as c:
            r = c.post(f"{GROQ_BASE}/audio/transcriptions", data=data, files={"file": ("clip.wav", wav, "audio/wav")},
                       headers={"Authorization": f"Bearer {v}"})
    except Exception as e:  # noqa: BLE001 - recorded and raised as a provider error
        quota.record(PROVIDER, MODEL_ID, False, None, purpose=purpose, error=f"network: {type(e).__name__}")
        raise ProviderError(f"Network error: {type(e).__name__}", provider=PROVIDER, model=MODEL_ID) from e
    lat = int((time.perf_counter() - t0) * 1000)
    if r.status_code >= 400:
        err = map_http_error(r.status_code, r.text, PROVIDER, MODEL_ID, None)
        quota.record(PROVIDER, MODEL_ID, False, r.status_code, latency_ms=lat, purpose=purpose, error=str(err))
        raise err
    quota.record(PROVIDER, MODEL_ID, True, r.status_code, latency_ms=lat, purpose=purpose)
    j = r.json()
    out = {"text": j.get("text", ""), "model": MODEL_ID, "request_id": r.headers.get("x-request-id"),
           "words": [{"word": w.get("word", ""), "start": float(w.get("start", 0.0)), "end": float(w.get("end", 0.0))}
                     for w in (j.get("words") or [])],
           "segments": [{"text": s.get("text", ""), "start": float(s.get("start", 0.0)), "end": float(s.get("end", 0.0)),
                         "no_speech_prob": s.get("no_speech_prob"), "avg_logprob": s.get("avg_logprob")}
                        for s in (j.get("segments") or [])]}
    quota.cache_put(key, PROVIDER, MODEL_ID, out)
    return {**out, "cached": False}
