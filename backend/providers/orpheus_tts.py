"""Groq Orpheus TTS - a natural-sounding free voice between Gemini and Kokoro.

Owner's decision (2026-12-13, "Add it"): when Gemini's free daily quota is spent, a video is narrated with
Canopy Labs' Orpheus (English) on Groq's free plan before falling back to the local Kokoro voice.
  * Free plan limits (Groq rate-limits page, read 2026-12-12): 10 requests a minute, 100 a day, 3,600 tokens a
    day. Each request takes at most 200 characters, so a line is cut at sentence or comma breaks and the pieces
    are joined. A video is only started on Orpheus when all of it fits what is left of today's allowance, so one
    video never runs out halfway and mixes two voices.
  * Groq may ask the account holder to accept the model's terms in its console before it serves the model. That
    is the owner's step; until then the request is refused and the video goes to Kokoro.
  * The key is GROQ_API_KEY (already used for writing); it travels only in the Authorization header.
"""
from __future__ import annotations

import io
import math
import re
import time
import wave

import numpy as np

from ..core.logging_setup import get_logger, register_secret
from ..database.repo import get_setting
from ..core import secrets
from . import http, quota
from .base import BlockedByPolicy, NotConfigured, ProviderError, QuotaExhausted, RateLimited, map_http_error
from .kokoro_tts import GEMINI_MALE, clean_text
from .model_catalog import GROQ_BASE

log = get_logger("orpheus_tts")

PROVIDER = "groq_tts"
MODEL_ID = "canopylabs/orpheus-v1-english"
MAX_CHUNK = 200
REQUESTS_PER_DAY = 95          # Groq allows 100; a few kept spare
TOKENS_PER_DAY = 3400          # Groq allows 3,600
# Groq counts about one token per character for Orpheus: a 145-character request was "Requested 138" tokens
# (2026-12-13). At 3.5 the agency thought a day held ~12,000 characters, started videos that ran out partway, and
# then voiced them again with Kokoro. The day holds about 3,400 characters: about four 150-word Shorts.
CHARS_PER_TOKEN = 1.0
JOIN_PAUSE_S = 0.08            # breath between the pieces of one line
VOICES = {"male": ["daniel", "troy", "austin"], "female": ["hannah", "diana", "autumn"]}
DEFAULT_MALE, DEFAULT_FEMALE = "daniel", "hannah"
TERMS_MARK = "terms"
PER_MINUTE = 9                 # Groq allows 10 a minute; a long video's 30+ pieces are paced under it
RATE_WAIT_BUDGET_S = 240.0


def enabled() -> bool:
    return bool(get_setting("tts_fallback_orpheus", True)) and bool(secrets.get_secret("GROQ_API_KEY"))


def voice_for(gemini_voice: str | None) -> str:
    """The project's Gemini voice keeps its gender: Puck (male) is read by a male Orpheus voice."""
    male = (gemini_voice or "").strip() in GEMINI_MALE
    key = "orpheus_voice_male" if male else "orpheus_voice_female"
    v = str(get_setting(key, DEFAULT_MALE if male else DEFAULT_FEMALE))
    return v if v in VOICES["male" if male else "female"] else (DEFAULT_MALE if male else DEFAULT_FEMALE)


def chunks(text: str, limit: int = MAX_CHUNK) -> list[str]:
    """Cut a line into pieces of at most `limit` characters, at sentence ends, then commas, then spaces."""
    text = clean_text(text or "")
    out: list[str] = []
    for sent in re.split(r"(?<=[.!?])\s+", text):
        sent = sent.strip()
        while len(sent) > limit:
            cut = max(sent.rfind(", ", 0, limit), sent.rfind("; ", 0, limit), sent.rfind(": ", 0, limit))
            cut = cut + 1 if cut > limit // 3 else sent.rfind(" ", 0, limit)
            if cut <= 0:
                cut = limit
            out.append(sent[:cut].strip())
            sent = sent[cut:].strip()
        if sent:
            if out and len(out[-1]) + 1 + len(sent) <= limit:
                out[-1] = f"{out[-1]} {sent}"  # sentences share a request: the daily allowance is counted per request
            else:
                out.append(sent)
    return [c for c in out if c]


def tokens_for(piece: str) -> int:
    return max(1, math.ceil(len(piece) / CHARS_PER_TOKEN))


def cost(texts: list[str]) -> tuple[int, int]:
    """(requests, tokens) to voice these lines."""
    pieces = [p for t in texts for p in chunks(t)]
    return len(pieces), sum(tokens_for(p) for p in pieces)


TERMS_RETRY_S = 3600  # after a terms refusal, try again an hour later (the owner may have accepted them meanwhile)


def refused_today() -> bool:
    """Groq refused the model for a reason that won't pass by itself (terms not accepted, model gone), and nothing
    has worked since. 2026-12-13: the owner accepted the terms 40 minutes after the refusal, and a day-long skip
    would have kept their voice off until tomorrow, so a refusal holds for an hour, and any success ends it."""
    from datetime import datetime, timedelta

    from sqlalchemy import select

    from ..database.db import session_scope
    from ..database.models import ProviderUsage
    with session_scope() as s:
        last = s.execute(select(ProviderUsage.ok, ProviderUsage.error, ProviderUsage.ts)
                         .where(ProviderUsage.provider_id == PROVIDER, ProviderUsage.ts >= quota.day_start(PROVIDER))
                         .order_by(ProviderUsage.ts.desc()).limit(1)).first()
    if last is None or last.ok or TERMS_MARK not in str(last.error or ""):
        return False
    return datetime.utcnow() - last.ts < timedelta(seconds=TERMS_RETRY_S)


def fits(texts: list[str]) -> bool:
    """True when the whole of these lines can be voiced with what is left of today's free allowance."""
    if not enabled() or refused_today():
        return False
    use = quota.usage_today(PROVIDER)
    if use["daily_quota_spent"]:
        return False
    req, tok = cost(texts)
    return use["requests"] + req <= REQUESTS_PER_DAY and use["tokens_in"] + tok <= TOKENS_PER_DAY


def _decode(wav_bytes: bytes) -> tuple[np.ndarray, int]:
    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        sr, n, ch, sw = w.getframerate(), w.getnframes(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(n)
    if sw != 2:
        raise ProviderError(f"Orpheus returned {sw * 8}-bit audio; expected 16-bit", provider=PROVIDER)
    x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    return x, sr


def _wav(samples: np.ndarray, sr: int) -> bytes:
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


class OrpheusTTS:
    id = PROVIDER

    def __init__(self) -> None:
        self.requests: list[dict] = []

    def _key(self) -> str:
        v = secrets.get_secret("GROQ_API_KEY")
        if not v:
            raise NotConfigured("GROQ_API_KEY is not stored. Add it on the Settings page.", provider=PROVIDER)
        register_secret(v)
        return v

    def _one(self, piece: str, voice: str, timeout: float) -> bytes:
        use = quota.usage_today(PROVIDER)
        if use["requests"] >= REQUESTS_PER_DAY or use["tokens_in"] + tokens_for(piece) > TOKENS_PER_DAY:
            raise QuotaExhausted(f"Orpheus free daily allowance used ({use['requests']} requests). "
                                 f"{quota.reset_note(PROVIDER)}", provider=PROVIDER)
        body = {"model": MODEL_ID, "input": piece, "voice": voice, "response_format": "wav"}
        t0 = time.perf_counter()
        try:
            with http.client(timeout) as c:
                r = c.post(f"{GROQ_BASE}/audio/speech", json=body,
                           headers={"Authorization": f"Bearer {self._key()}", "Accept": "audio/wav"})
        except Exception as e:  # noqa: BLE001 - network errors are recorded and raised as a provider error
            quota.record(PROVIDER, MODEL_ID, False, None, tokens_in=tokens_for(piece), purpose="narration",
                         error=f"network: {type(e).__name__}")
            raise ProviderError(f"Network error: {type(e).__name__}", provider=PROVIDER, model=MODEL_ID) from e
        lat = int((time.perf_counter() - t0) * 1000)
        if r.status_code >= 400:
            low = r.text.lower()
            err: ProviderError
            if "terms" in low and ("accept" in low or "require" in low):
                err = BlockedByPolicy("Groq asks the account holder to accept the Orpheus model terms in the Groq "
                                      f"console first ({TERMS_MARK}).", provider=PROVIDER, model=MODEL_ID)
            else:
                ra = r.headers.get("retry-after")
                try:
                    retry = float(ra) if ra else None
                except ValueError:
                    retry = None
                err = map_http_error(r.status_code, r.text, PROVIDER, MODEL_ID, retry)
            quota.record(PROVIDER, MODEL_ID, False, r.status_code, tokens_in=tokens_for(piece), latency_ms=lat,
                         purpose="narration", error=str(err))
            raise err
        quota.record(PROVIDER, MODEL_ID, True, r.status_code, tokens_in=tokens_for(piece), latency_ms=lat, purpose="narration")
        # Phase B: the model is hosted, so its weights can't be pinned here; each take records which request and
        # region produced it, next to the pinned model id and voice
        self.requests.append({"id": r.headers.get("x-request-id"), "region": r.headers.get("x-groq-region"),
                              "chars": len(piece)})
        if not r.content.startswith(b"RIFF"):
            raise ProviderError("Orpheus returned something other than WAV audio", provider=PROVIDER, model=MODEL_ID)
        return r.content

    def _paced(self, piece: str, voice: str, timeout: float) -> bytes:
        waited = 0.0
        while True:
            if quota.usage_today(PROVIDER)["last_minute"] >= PER_MINUTE:
                pause = 7.0
            else:
                try:
                    return self._one(piece, voice, timeout)
                except RateLimited as e:
                    pause = max(3.0, min(60.0, float(getattr(e, "retry_after", None) or 10.0)))
            if waited + pause > RATE_WAIT_BUDGET_S:
                raise QuotaExhausted("Orpheus kept rate-limiting; giving the video to Kokoro.", provider=PROVIDER)
            time.sleep(pause)
            waited += pause

    def synthesize(self, text: str, gemini_voice: str | None = None, timeout: float = 60.0) -> dict:
        pieces = chunks(text)
        if not pieces:
            raise ProviderError("Empty narration text", provider=PROVIDER)
        voice = voice_for(gemini_voice)
        parts, sr = [], None
        for i, piece in enumerate(pieces):
            x, r = _decode(self._paced(piece, voice, timeout))
            if sr is not None and r != sr:
                raise ProviderError(f"Orpheus pieces came back at different rates ({sr} and {r})", provider=PROVIDER)
            sr = r
            if i:
                parts.append(np.zeros(int(JOIN_PAUSE_S * sr), dtype=np.float32))
            parts.append(x)
        log.info("orpheus narration", extra={"voice": voice, "pieces": len(pieces)})
        return {"wav": _wav(np.concatenate(parts), int(sr)), "model": MODEL_ID, "voice": voice, "mime": "audio/wav",
                "provenance": {"provider": "groq", "model": MODEL_ID, "voice": voice, "sr": int(sr),
                               "join_pause_s": JOIN_PAUSE_S, "requests": list(self.requests[-len(pieces):])}}
