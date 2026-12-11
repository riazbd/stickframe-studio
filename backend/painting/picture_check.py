"""Checks a painting before it is used: scenery only, so a person, a face or readable writing in the picture is a
reject (the code-drawn cast stands in front of it, and stray text looks broken).

Free Gemini vision models only, tried in order. The reply is untrusted: only two booleans are read from it. If no
model answers (no key, quota, network), the painting is accepted as before; the check never blocks a video.
"""
from __future__ import annotations

import io
import json
import re

from PIL import Image

from ..core import secrets
from ..core.logging_setup import get_logger

log = get_logger("stickframe.painter")

MODELS = ["gemini-3.1-flash-lite", "gemini-3.5-flash"]
PROMPT = ("This picture must be an empty background set for an animation. Look carefully, including small, distant, "
          "partly hidden or reflected figures, silhouettes, posters and screens. Answer only with JSON: "
          '{"person": true or false (any human, humanoid figure, face, hand, mannequin or animal), '
          '"text": true or false (any readable letters, words or numbers)}')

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
    return {"person": d["person"], "text": d["text"]}


def check(img: Image.Image) -> dict | None:
    """{"person": bool, "text": bool, "model": str}, or None when no free model could look at it."""
    try:
        client = _client()
    except Exception as e:  # noqa: BLE001
        log.info("painting check unavailable: %s", type(e).__name__)
        return None
    if client is None:
        return None
    from google.genai import types
    data = _jpeg(img)
    for model in MODELS:
        try:
            r = client.models.generate_content(
                model=model, contents=[types.Part.from_bytes(data=data, mime_type="image/jpeg"), PROMPT],
                config=types.GenerateContentConfig(temperature=0.0, response_mime_type="application/json",
                                                   max_output_tokens=200))
            d = _parse(getattr(r, "text", "") or "")
            if d:
                return {**d, "model": model}
        except Exception as e:  # noqa: BLE001 - quota, overload, network: next model
            log.info("painting check %s failed: %s", model, type(e).__name__)
    return None


def acceptable(img: Image.Image) -> tuple[bool, str]:
    r = check(img)
    if r is None:
        return True, "unchecked"
    bad = [k for k in ("person", "text") if r[k]]
    return (not bad), ("clean" if not bad else "has " + " and ".join(bad))
