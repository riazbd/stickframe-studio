"""Checks a painting before it is used: scenery only, so a person, a face or readable writing in the picture is a
reject (the code-drawn cast stands in front of it, and stray text looks broken).

Free Gemini vision models only, tried in order. The reply is untrusted: only two booleans are read from it. If no
model answers (no key, quota, network), the painting is accepted as before; the check never blocks a video.
"""
from __future__ import annotations

import io
import json
import re
import threading
import time

from PIL import Image

from ..core import secrets
from ..core.logging_setup import get_logger

log = get_logger("stickframe.painter")

MODELS = ["gemini-3.1-flash-lite", "gemini-3.5-flash"]


def _config(types, model: str, max_tokens: int):
    return types.GenerateContentConfig(temperature=0.0, response_mime_type="application/json", max_output_tokens=max_tokens)
PROMPT = ("This picture must be an empty background set for an animation. Look carefully, including small, distant, "
          "partly hidden or reflected figures, silhouettes, posters and screens. Answer only with JSON: "
          '{"person": true or false (any human, humanoid figure, face, hand, mannequin or animal), '
          '"text": true or false (any readable letters, words or numbers), '
          '"floor_blocked": true or false (a bed, sofa, table, counter, parked car or other big thing fills the front of the '
          'floor along the bottom of the picture, so a person standing at the front would stand on it), '
          '"no_place": true or false (no readable place: a close-up of boards, a wall, ground or a texture fills the '
          'picture, with no far side, no horizon and nothing to show where it is), '
          '"no_ground": true or false (the bottom third has no near floor or ground to stand on at eye level: it is a '
          'far-off view of mountains, a lake, treetops, rooftops or a valley seen from above, so a person drawn there '
          'would stand on something far away), '
          '"not_flat": true or false (it is not flat 2D cartoon background art: it looks like a photograph, a 3D '
          'render, or a painting with visible brush strokes or heavy texture), '
          '"split": true or false (the picture is cut into two or more panels stacked or side by side, or shows the '
          'same room or place repeated, one above the other)}')

_client_factory = None  # tests replace this


def set_client_factory(fn) -> None:
    global _client_factory
    _client_factory = fn


def _client():
    if _client_factory is not None:
        return _client_factory()
    import os
    if os.environ.get("STICKFRAME_TEST_SECRETS") == "1":
        return None  # tests never call a real model
    key = secrets.get_secret("GEMINI_API_KEY")
    if not key:
        return None
    from google import genai
    from google.genai import types
    return genai.Client(api_key=key, http_options=types.HttpOptions(timeout=60_000,
                                                                     retry_options=types.HttpRetryOptions(attempts=1)))


def _jpeg(img: Image.Image) -> bytes:
    im = img.convert("RGB")
    im.thumbnail((768, 768))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    return buf.getvalue()


def _parse(text: str) -> dict | None:
    m = re.search(r"\{.*?\}", text or "", re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    if not isinstance(d, dict) or not isinstance(d.get("person"), bool) or not isinstance(d.get("text"), bool):
        return None
    return {"person": d["person"], "text": d["text"], "floor_blocked": d.get("floor_blocked") is True,
            "no_place": d.get("no_place") is True, "no_ground": d.get("no_ground") is True, "not_flat": d.get("not_flat") is True, "split": d.get("split") is True}


# 2026-12-12: once Gemini's free daily quota ran out every check failed, every painting went through unchecked and
# the floor was never read, so people stood on far-off shacks and lakes. Groq's free plan has a model that reads
# pictures; it is the second opinion when Gemini can't answer.
GROQ_VISION = "qwen/qwen3.8-27b"
GROQ_SPACING = 6.0   # seconds between picture calls
GROQ_TRIES = 3
GROQ_BACKOFF = 15.0
GROQ_MAX_WAIT = 30.0
_GROQ_LOCK = threading.Lock()
OPENROUTER_VISION = "nvidia/nemotron-3.5-super-vl:free"  # free, reads pictures; thinks first, so it needs room
EXHAUSTED_PAUSE_S = 1800
_EXHAUSTED: dict[str, float] = {}
_GROQ_LAST = [0.0]


def _groq_ask(img: Image.Image, prompt: str, max_tokens: int) -> str | None:
    """Groq first, then OpenRouter's free picture model. 2026-12-13: Gemini's and Groq's free picture limits were both
    used up by midnight and every painting went through unchecked (three rooms stacked in one picture, a boy
    floating between them)."""
    for pid, model, toks, timeout in (("groq", GROQ_VISION, max_tokens, 60), ("openrouter", OPENROUTER_VISION, 2500, 90)):
        txt = _ask(pid, model, img, prompt, toks, timeout)
        if txt:
            return txt
    return None


def _ask(provider_id: str, model: str, img: Image.Image, prompt: str, max_tokens: int, timeout: float) -> str | None:
    if _testing():
        return None  # tests never call a real model
    if _EXHAUSTED.get(provider_id, 0) > time.time():
        return None  # its free allowance ran out a little while ago: don't spend a call finding that out again
    import base64
    from ..providers import http
    from ..providers.text_providers import GROQ_BASE, OPENROUTER_BASE, PROVIDERS
    p = PROVIDERS.get(provider_id)
    try:
        if p is None or not p._key("GROQ_API_KEY" if provider_id == "groq" else "OPENROUTER_API_KEY"):
            return None
    except Exception:  # noqa: BLE001 - no key set
        return None
    base = GROQ_BASE if provider_id == "groq" else OPENROUTER_BASE
    im = img.convert("RGB")
    im.thumbnail((512, 512))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    url = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    body = {"model": model, "temperature": 0, "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": [{"type": "text", "text": prompt},
                                                      {"type": "image_url", "image_url": {"url": url}}]}]}
    # Groq's free tier counts tokens per minute, and a picture is a lot of tokens, so the painter's bursts of
    # checks ran into the limit every time. One call at a time, spaced out, and a wait-and-retry when it still
    # says "too many".
    with _GROQ_LOCK:
        for attempt in range(GROQ_TRIES):
            gap = GROQ_SPACING - (time.monotonic() - _GROQ_LAST[0])
            if gap > 0:
                time.sleep(gap)
            try:
                data, _, _ = http.request_json("POST", f"{base}/chat/completions", p._headers(),
                                               provider_id, model, body, timeout)
                return str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
            except Exception as e:  # noqa: BLE001 - quota, network
                name = type(e).__name__
                log.info("%s picture reading failed: %s", provider_id, name)
                if "Quota" in name:
                    _EXHAUSTED[provider_id] = time.time() + EXHAUSTED_PAUSE_S
                    return None
                if "RateLimit" not in name or attempt == GROQ_TRIES - 1:
                    return None
                wait = getattr(e, "retry_after", None) or GROQ_BACKOFF * (attempt + 1)
                time.sleep(min(float(wait), GROQ_MAX_WAIT))
            finally:
                _GROQ_LAST[0] = time.monotonic()
    return None


def check(img: Image.Image) -> dict | None:
    """{"person": bool, "text": bool, "model": str}, or None when no free model could look at it."""
    try:
        client = _client()
    except Exception as e:  # noqa: BLE001
        log.info("painting check unavailable: %s", type(e).__name__)
        return None
    if client is None:
        return _groq_check(img) if _client_factory is None and not _testing() else None
    from google.genai import types
    data = _jpeg(img)
    for model in MODELS:
        try:
            r = client.models.generate_content(
                model=model, contents=[types.Part.from_bytes(data=data, mime_type="image/jpeg"), PROMPT],
                config=_config(types, model, 200))
            d = _parse(getattr(r, "text", "") or "")
            if d:
                return {**d, "model": model}
        except Exception as e:  # noqa: BLE001 - quota, overload, network: next model
            log.info("painting check %s failed: %s", model, type(e).__name__)
    return _groq_check(img)


def _groq_check(img: Image.Image) -> dict | None:
    d = _parse(_groq_ask(img, PROMPT, 200) or "")
    return {**d, "model": GROQ_VISION} if d else None


def acceptable(img: Image.Image) -> tuple[bool, str]:
    r = check(img)
    if r is None:
        return True, "unchecked"
    # 2026-12-12: rooms painted with the bed across the front left people standing on the blanket
    bad = [k for k in ("person", "text") if r[k]] + (["something big across the front floor"] if r.get("floor_blocked") else [])
    if r.get("no_place"):  # 2026-12-12: two campfire scenes were bare wooden boards, the person floating on them
        bad.append("no readable place, only a surface")
    if r.get("no_ground"):  # 2026-12-12: mountain vistas with no near ground; the man stood on a far-off shack
        bad.append("no near ground to stand on")
    if r.get("not_flat"):  # 2026-12-12: the Ohio highway Short mixed oil-painted roads and a photographed garage
        bad.append("the wrong look (photo or brushy painting)")
    if r.get("split"):  # cabin Short 2026-12-12: a tall room painted as three rooms stacked one above the other
        bad.append("split into stacked panels")
    return (not bad), ("clean" if not bad else "has " + " and ".join(bad))


# ------------------------------------------------------------------ where people stand
# 2026-12-12: figures stood at one fixed height in every painting, so in a room painted with a lower floor they hung
# in the air, and in a long corridor they were the wrong size for where their feet were. A free vision model reads
# where the open floor is; the reply is untrusted and only five clamped numbers are kept.
FLOOR_PROMPT = (
    "This is an empty set painted for an animation. Cartoon people will be drawn standing in front of it. Find the open "
    "floor or ground near the front of the picture where a person could stand with both feet on the floor, not on "
    "furniture, a rug edge, a bed, a table, a car, a step or a wall. Give positions as fractions of the picture "
    "(0 = top or left edge, 1 = bottom or right edge). Answer only with JSON: "
    '{"feet_y": how far down that standing spot is, "person_h": how tall a normal adult standing there would look, as '
    'a fraction of the picture height, "horizon": how far down the eye-level line is (where the floor would meet the '
    'far distance), "clear_left": where that open floor starts across, "clear_right": where it ends}')


def _floor_parse(text: str) -> dict | None:
    m = re.search(r"\{.*?\}", text or "", re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
        f = {k: float(d[k]) for k in ("feet_y", "person_h", "horizon", "clear_left", "clear_right")}
    except (ValueError, TypeError, KeyError):
        return None
    if not (0.45 <= f["feet_y"] <= 0.97 and 0.12 <= f["person_h"] <= 0.85 and 0.0 <= f["horizon"] < f["feet_y"] - 0.08
            and 0.0 <= f["clear_left"] < f["clear_right"] <= 1.0):
        return None
    return {k: round(v, 3) for k, v in f.items()}


def floor(img: Image.Image) -> dict | None:
    """{"feet_y", "person_h", "horizon", "clear_left", "clear_right", "model"} or None when no free model answered."""
    try:
        client = _client()
    except Exception as e:  # noqa: BLE001
        log.info("floor reading unavailable: %s", type(e).__name__)
        return None
    if client is None:
        return _groq_floor(img) if _client_factory is None and not _testing() else None
    from google.genai import types
    data = _jpeg(img)
    for model in MODELS:
        try:
            r = client.models.generate_content(
                model=model, contents=[types.Part.from_bytes(data=data, mime_type="image/jpeg"), FLOOR_PROMPT],
                config=_config(types, model, 300))
            d = _floor_parse(getattr(r, "text", "") or "")
            if d:
                return {**d, "model": model}
        except Exception as e:  # noqa: BLE001
            log.info("floor reading %s failed: %s", model, type(e).__name__)
    return _groq_floor(img)


def _groq_floor(img: Image.Image) -> dict | None:
    d = _floor_parse(_groq_ask(img, FLOOR_PROMPT, 300) or "")
    return {**d, "model": GROQ_VISION} if d else None


def _testing() -> bool:
    import os
    return os.environ.get("STICKFRAME_TEST_SECRETS") == "1"
