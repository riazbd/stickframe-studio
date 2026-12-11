"""Gemini TTS - the exclusive narration provider (Interactions API via google-genai).

Rules enforced here:
  * the user must have accepted the free-tier data-use notice (setting gemini_tts_consent);
  * only VERIFIED_FREE TTS models from the catalog are used; no paid fallback exists;
  * local daily/minute limits (gemini_limits) are checked before each request;
  * audio is returned as WAV bytes; durations are measured later from the file, never assumed.
"""
from __future__ import annotations

import base64
import concurrent.futures as _cf
import threading
import time
from typing import Any, Callable

from ..core import secrets
from ..core.logging_setup import get_logger, register_secret
from ..database.repo import get_setting
from . import quota
from .base import (AuthError, BadResponse, BlockedByPolicy, NotConfigured, ProviderError, ProviderTimeout, QuotaExhausted,
                   RateLimited, ServerError)
from .model_catalog import GEMINI_AUDIO_TAGS, GEMINI_TTS_MODELS, GEMINI_VOICES

log = get_logger("gemini_tts")
_client_factory: Callable[[str], Any] | None = None  # tests inject a fake client here

ALLOWED_MODELS = {m["model_id"] for m in GEMINI_TTS_MODELS}
MAX_CHARS = 1800


def set_client_factory(f: Callable[[str], Any] | None) -> None:
    global _client_factory
    _client_factory = f


def _client():
    key = secrets.get_secret("GEMINI_API_KEY")
    if not key:
        raise NotConfigured("GEMINI_API_KEY is not stored. Add it on the Settings page.", provider="gemini")
    register_secret(key)
    if _client_factory is not None:
        return _client_factory(key)
    from google import genai
    from google.genai import types
    # TTS models are published under v1beta only (verified 2026-12-09: absent from the v1 model list)
    # retries off: the SDK otherwise retries a 429 (free tier: 10 requests/day) silently for minutes,
    # which looks like a hang; our job layer reports and retries on its own terms
    return genai.Client(api_key=key, http_options=types.HttpOptions(
        api_version="v1beta", retry_options=types.HttpRetryOptions(attempts=1)))


def _map_exc(e: Exception, model: str | None) -> ProviderError:
    if isinstance(e, ProviderError):
        return e
    status = getattr(e, "code", None) or getattr(e, "status_code", None)
    resp = getattr(e, "response", None)
    if status is None and resp is not None:
        status = getattr(resp, "status_code", None)
    try:
        status = int(status) if status is not None else None
    except (TypeError, ValueError):
        status = None
    msg = str(e)[:400]
    low = msg.lower()
    kw = {"status": status, "provider": "gemini", "model": model}
    if status in (401, 403) or "api key not valid" in low or "permission" in low:
        return AuthError(f"Gemini rejected the key ({status}).", **kw)
    if status == 429 or "resource_exhausted" in low or "quota" in low:
        if "per day" in low or "daily" in low or "perday" in low:
            return QuotaExhausted(f"Gemini free-tier daily quota exhausted: {msg}", **kw)
        return RateLimited(f"Gemini rate limit: {msg}", **kw)
    if "timeout" in low or "timed out" in low:
        return ProviderTimeout(f"Gemini request timed out: {msg}", **kw)
    if status is not None and status >= 500:
        return ServerError(f"Gemini server error {status}: {msg}", **kw)
    if status in (400, 404):
        return ProviderError(f"Gemini rejected the request ({status}): {msg}", **kw)
    return ServerError(f"Gemini error: {type(e).__name__}: {msg}", **kw)


def _get(obj: Any, name: str, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _extract_audio(interaction: Any) -> tuple[bytes, str, int | None]:
    oa = _get(interaction, "output_audio")
    if oa is None:
        for step in _get(interaction, "steps", None) or []:
            for c in _get(step, "content", None) or _get(step, "output", None) or []:
                if _get(c, "type") == "audio" and _get(c, "data"):
                    oa = c
    if oa is None or not _get(oa, "data"):
        raise BadResponse("Gemini returned no audio content", provider="gemini")
    data = _get(oa, "data")
    raw = base64.b64decode(data) if isinstance(data, str) else bytes(data)
    return raw, str(_get(oa, "mime_type") or "audio/wav"), _get(oa, "sample_rate")


def to_wav_bytes(raw: bytes, mime: str, sample_rate: int | None) -> bytes:
    from ..audio.audio_io import pcm16_bytes_to_wav
    if raw[:4] == b"RIFF":
        return raw
    if "l16" in mime or "pcm" in mime:
        rate = sample_rate or 24000
        if "rate=" in mime:
            try:
                rate = int(mime.split("rate=")[1].split(";")[0])
            except ValueError:
                pass
        return pcm16_bytes_to_wav(raw, rate, 1)
    raise BadResponse(f"Unexpected audio format '{mime}'", provider="gemini")


class GeminiTTS:
    id = "gemini"

    def voices(self, live: bool = False) -> list[dict]:
        base = [{"name": n, "style": s} for n, s in GEMINI_VOICES]
        if not live:
            return base
        try:
            client = _client()  # hold a reference: a temporary client closes its connection when collected
            listed = client.voices.list()
            names = []
            for v in (_get(listed, "voices", None) or listed or []):
                n = _get(v, "name") or _get(v, "voice") or _get(v, "id")
                if n:
                    names.append(str(n).split("/")[-1])
            if names:
                known = {b["name"]: b for b in base}
                return [known.get(n, {"name": n, "style": ""}) for n in names]
        except Exception as e:  # noqa: BLE001 - live list is optional; static list is the documented set
            log.warning("voice list failed", extra={"error": type(e).__name__})
        return base

    def test_connection(self) -> dict:
        c = _client()
        model = get_setting("gemini_tts_model", "gemini-3.8-flash-tts")
        try:
            info = c.models.get(model=model)
        except Exception as e:  # noqa: BLE001
            raise _map_exc(e, model) from e
        name = _get(info, "display_name") or _get(info, "name") or model
        return {"ok": True, "detail": f"Authenticated; model '{name}' is accessible. (No audio generated by this test.)"}

    def synthesize(self, text: str, voice: str, model: str | None = None, delivery: str | None = None,
                   speakers: list[dict] | None = None, purpose: str = "narration", timeout: float = 120.0) -> dict:
        if not get_setting("gemini_tts_consent", False):
            raise BlockedByPolicy("Accept the Gemini free-tier data-use notice in Settings before generating narration.",
                                  provider="gemini")
        model = model or get_setting("gemini_tts_model", "gemini-3.8-flash-tts")
        if model not in ALLOWED_MODELS:
            raise BlockedByPolicy(f"TTS model '{model}' is not a verified-free Gemini TTS model.", provider="gemini", model=model)
        from .service import list_providers  # local import: avoid cycle
        prov = next((p for p in list_providers() if p["id"] == "gemini"), None)
        if prov and not prov["enabled"]:
            raise BlockedByPolicy("Gemini provider is disabled.", provider="gemini")
        mrow = next((m for m in (prov or {}).get("models", []) if m["model_id"] == model), None)
        if mrow is not None and not mrow["eligibility"]["ok"]:
            raise BlockedByPolicy(f"{model}: {mrow['eligibility']['reason']}", provider="gemini", model=model)
        text = (text or "").strip()
        if not text:
            raise ProviderError("Empty narration text", provider="gemini")
        if len(text) > MAX_CHARS:
            raise ProviderError(f"Segment too long ({len(text)} chars > {MAX_CHARS}); split it into smaller segments.", provider="gemini")
        quota.check_allowed("gemini")
        content: dict = {"type": "text", "text": text}
        if delivery:
            content["annotations"] = [{"type": "speech_metadata", "style": delivery[:300]}]
        if speakers:
            speech_config = [{"speaker": s["speaker"], "voice": s["voice"]} for s in speakers]
        else:
            speech_config = [{"voice": voice}]
        body = {"model": model, "input": [{"type": "user_input", "content": [content]}],
                "response_format": {"type": "audio"}, "generation_config": {"speech_config": speech_config}}
        sem = quota.semaphore("gemini")
        sem.acquire()
        t0 = time.perf_counter()
        try:
            client = _client()  # hold a reference: a temporary client closes its connection when collected
            # The SDK's timeout is an httpx per-read timeout, not a total one, and the call can keep a
            # connection open for many minutes (seen 2026-12-10). Enforce a wall-clock deadline.
            # A daemon thread, so a hung call can never keep the process from exiting.
            fut: _cf.Future = _cf.Future()

            def _call() -> None:
                try:
                    fut.set_result(client.interactions.create(timeout=timeout, **body))
                except BaseException as exc:  # noqa: BLE001 - re-raised in the caller below
                    fut.set_exception(exc)

            threading.Thread(target=_call, name="gemini-tts", daemon=True).start()
            try:
                interaction = fut.result(timeout=timeout + 5)
            except _cf.TimeoutError:
                raise ProviderTimeout(f"Gemini request timed out after {int(timeout)} s", provider="gemini",
                                      model=model) from None
            raw, mime, sr = _extract_audio(interaction)
            wav = to_wav_bytes(raw, mime, sr)
        except Exception as e:  # noqa: BLE001
            err = _map_exc(e, model)
            quota.record("gemini", model, False, err.status, purpose=purpose, error=str(err))
            raise err from e
        finally:
            sem.release()
        lat = int((time.perf_counter() - t0) * 1000)
        usage = _get(interaction, "usage") or {}
        tin = int(_get(usage, "total_input_tokens", 0) or _get(usage, "input_tokens", 0) or 0)
        tout = int(_get(usage, "total_output_tokens", 0) or _get(usage, "output_tokens", 0) or 0)
        quota.record("gemini", model, True, 200, tin, tout, 0.0, lat, purpose)
        return {"wav": wav, "model": model, "voice": voice, "latency_ms": lat, "mime": mime, "interaction_id": _get(interaction, "id")}


AUDIO_TAGS = GEMINI_AUDIO_TAGS
