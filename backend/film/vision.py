"""Semantic checks: free vision models answer yes/no questions about one picture.

Rules (docs/VIDEO_QUALITY_STANDARD.md section 2):
- each picture is asked by up to two different free models; a defect counts if either model reports it;
- a picture no model could read is "unchecked", which is not a pass;
- replies are untrusted: only the named booleans are kept.
"""
from __future__ import annotations

import base64
import io
import json
import re

from PIL import Image

from ..core.logging_setup import get_logger

log = get_logger("stickframe.film.vision")

GEMINI_MODELS = ["gemini-3.1-flash-lite", "gemini-3.5-flash"]


def _jpeg(img: Image.Image, side: int = 1024) -> bytes:
    im = img.convert("RGB")
    im.thumbnail((side, side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    return buf.getvalue()


def _parse(text: str, keys: list[str]) -> dict | None:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    if not isinstance(d, dict):
        return None
    out = {}
    for k in keys:
        v = d.get(k)
        if isinstance(v, bool):
            out[k] = v
        elif isinstance(v, str) and v.strip().lower() in ("true", "false", "yes", "no"):
            out[k] = v.strip().lower() in ("true", "yes")
        else:
            return None
    if "words" in d and isinstance(d["words"], str):
        out["words"] = d["words"][:200]
    return out


def _gemini(model: str, img: Image.Image, prompt: str) -> str | None:
    from ..painting import picture_check as pc
    try:
        client = pc._client()
    except Exception:  # noqa: BLE001
        return None
    if client is None:
        return None
    from google.genai import types
    try:
        r = client.models.generate_content(
            model=model, contents=[types.Part.from_bytes(data=_jpeg(img), mime_type="image/jpeg"), prompt],
            config=types.GenerateContentConfig(temperature=0.0, response_mime_type="application/json", max_output_tokens=300))
        return getattr(r, "text", "") or ""
    except Exception as e:  # noqa: BLE001 - quota, overload: the next model
        log.info("vision %s failed: %s", model, type(e).__name__)
        return None


# A model that failed twice running (quota spent, or a free endpoint that only times out) is skipped for the rest of
# the run: on pilot 6 the free OpenRouter vision model timed out after 90 s on every frame, which made one QC pass
# take over an hour while it was never needed for the second answer.
_FAILS: dict[str, int] = {}


def _alive(model: str) -> bool:
    return _FAILS.get(model, 0) < 2


def _note(model: str, ok: bool) -> None:
    _FAILS[model] = 0 if ok else _FAILS.get(model, 0) + 1


def _others(img: Image.Image, prompt: str):
    """Answers from the non-Gemini free models, one at a time, so the caller can stop as soon as it has enough."""
    from ..painting import picture_check as pc
    for pid, model in (("groq", pc.GROQ_VISION), ("openrouter", pc.OPENROUTER_VISION)):
        if not _alive(model):
            continue
        try:
            t = pc._ask(pid, model, img, prompt, 900, 90) if pid == "openrouter" else pc._groq_ask(img, prompt, 300)
        except Exception:  # noqa: BLE001
            t = None
        _note(model, bool(t))
        if t:
            yield model, t


def ask(img: Image.Image, prompt: str, keys: list[str], want: int = 2) -> list[dict]:
    """Up to `want` answers from different free models: [{model, <keys>...}]."""
    answers: list[dict] = []
    for model in GEMINI_MODELS:
        if len(answers) >= want:
            break
        if not _alive(model):
            continue
        text = _gemini(model, img, prompt)
        _note(model, text is not None)
        d = _parse(text or "", keys)
        if d:
            answers.append({"model": model, **d})
    if len(answers) < want:
        for model, text in _others(img, prompt):
            d = _parse(text, keys)
            if d:
                answers.append({"model": model, **d})
            if len(answers) >= want:
                break
    return answers


PAINT_KEYS = ["shows_subject", "person", "writing", "broken", "flat_illustration", "abstract"]
JUDGE_VERSION = 2  # pilot 2: an abstract swirl passed as "a laptop fan vent"; "abstract" now fails on any model's word


def paint_prompt(subject: str) -> str:
    return ("Look at this picture carefully. It should be a flat 2D illustrated still for an animated video, showing: "
            f"{subject}. Answer only with JSON: "
            '{"shows_subject": true or false (the main thing described above is clearly visible and recognisable), '
            '"person": true or false (any human, face, hand, body part, silhouette or reflection of a person), '
            '"writing": true or false (any readable letters, words or numbers), '
            '"broken": true or false (melted, doubled or impossible objects, or the picture split into panels), '
            '"flat_illustration": true or false (a clean flat illustration, not a photo and not a rough painting), '
            '"abstract": true or false (mostly an abstract pattern, texture or swirl, so a viewer could not name the object '
            'or the room in one glance)}')


def judge_painting(img: Image.Image, subject: str) -> dict:
    """{"ok": bool, "unchecked": bool, "why": [...], "answers": [...]}

    A person or writing in the picture fails it on any model's word (the cheapest way to keep faces and fake text out).
    "Does not show the subject", "broken" and "not flat" need the first (stronger) model or every model to say so: on
    the first pilot the second model called four clean pictures broken that the first model and a human saw as fine.
    """
    ans = ask(img, paint_prompt(subject), PAINT_KEYS)
    if not ans:
        return {"ok": False, "unchecked": True, "why": ["no free vision model could read it"], "answers": [], "v": JUDGE_VERSION}
    why = []
    for k in ("person", "writing", "abstract"):
        for a in ans:
            if a[k]:
                why.append(f"{a['model']}: {k}")
    lead = ans[0]
    for k, bad, label in (("shows_subject", False, "does not show the subject"), ("broken", True, "broken"),
                          ("flat_illustration", False, "not a flat illustration")):
        votes = [a for a in ans if a[k] is bad]
        if lead[k] is bad or len(votes) == len(ans):
            why.append(f"{', '.join(a['model'] for a in votes)}: {label}")
    return {"ok": not why, "unchecked": False, "why": why, "answers": ans, "v": JUDGE_VERSION}


def locate(img: Image.Image, thing: str) -> tuple[float, float, float, float] | None:
    """Where `thing` is in the picture, as (x0, y0, x1, y1) shares of its size, from the first vision model that answers
    with a usable box; None when no model finds it. Used to cut a close-up out of a painting that passed its check."""
    prompt = (f"Find the main object described here in the picture: {thing}. Answer only with JSON: "
              '{"found": true or false, "box_2d": [ymin, xmin, ymax, xmax] on a 0 to 1000 scale}')
    for model in GEMINI_MODELS:
        text = _gemini(model, img, prompt)
        m = re.search(r"\{.*\}", text or "", re.S)
        if not m:
            continue
        try:
            d = json.loads(m.group(0))
        except ValueError:
            continue
        b = d.get("box_2d") if isinstance(d, dict) else None
        if not d.get("found") or not isinstance(b, list) or len(b) != 4 or not all(isinstance(v, (int, float)) for v in b):
            continue
        y0, x0, y1, x1 = (max(0.0, min(1000.0, float(v))) / 1000 for v in b)
        if x1 - x0 > 0.03 and y1 - y0 > 0.03:
            return (x0, y0, x1, y1)
    return None


FRAME_KEYS = ["matches", "readable", "defect"]


def frame_prompt(spoken: str, intended: str, exact_words: str) -> str:
    ask_words = (', "words": the exact words written on the screen or in the picture, if any' if exact_words else "")
    return ("This is one frame from a narrated video. While this frame is on screen the narrator says: "
            f"\"{spoken}\". The picture is meant to show: {intended}. Answer only with JSON: "
            '{"matches": true or false (a viewer would see that the picture fits what the narrator says), '
            '"readable": true or false (any words in the picture are sharp and easy to read on a phone; true if there are none), '
            '"defect": true or false (something looks wrong: floating or impossible objects, glitches, cut-off text, '
            f'unreadable clutter){ask_words}}}')
