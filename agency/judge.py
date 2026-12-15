"""Visual judge: a free vision model watches the finished Short (as a frame grid) before it may be published.

StickFrame's QC checks the technical side (audio, sync, black frames). This checks what a viewer feels:
does the picture show what the voice says, does it change often, is anything broken or confusing.
The model's answer is untrusted data: parsed as JSON and clamped. If the judge is unavailable the verdict is
"unjudged" and the video is held back (2026-12-12: nothing unchecked reaches the channel).
"""
from __future__ import annotations

import base64
import io
import json
import re
import subprocess
import tempfile
from pathlib import Path

import httpx
from PIL import Image

from backend.core import secrets
from backend.rendering.encoder import ffmpeg

# Gemini API free tier, tried in order. 2026-12-15: gemini-3.5-flash and the newer flash models answer 429 on this
# free key, so every video was judged by 3.1-flash-lite alone; 3.5-flash-lite is newer and free.
MODELS = ["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemma-4-31b-it"]
READINGS = 2   # independent readings by different models, averaged: one reading gave "places 1" to a bedroom that
               # matched its narration (2026-12-15, 7.84 turned down on that one number)
# OpenRouter models priced at exactly 0 that take images (checked against /models before each use: never paid)
OPENROUTER_MODELS = ["google/gemma-4-31b-it:free", "nvidia/nemotron-3.5-super-vl:free", "meta/muse-ember-1.1:free"]
PASS_SCORE = 6.5  # 10 = top 1% of Shorts. 5.0 let the vent video out (2026-12-12): the owner was ashamed of it
PASS_EACH = 6.0   # and no single score may be weak: a floating figure or a muddled story sinks a video by itself
KEYS = ("hook", "match", "variety", "clarity", "grounded", "people", "places", "story", "overall")
N_FRAMES = 12

PROMPT = """You are a strict YouTube {kind} editor. Above is a 3x4 grid of frames, in order, each the finished picture of a scene just before its cut, from a {dur:.0f}-second
{shape} (read left-to-right, top-to-bottom). Narration:
\"\"\"{script}\"\"\"

Judge as a viewer scrolling on a phone. Score each 1-10 (10 = top 1% of Shorts):
- hook: does frame 1 make you stop scrolling?
- match: do the pictures show what the narration talks about (key objects/actions visible)?
- variety: does the picture change enough across frames (new scenes, props, actions), or is it the same shot?
- clarity: is everything readable on a phone, nothing broken, no random/confusing shapes, no overlapping text? The
  subtitle near the bottom shows the spoken words a few at a time as they are said, so a part-sentence there is
  normal; judge it only on size and contrast. Other words on screen must be complete, large and make sense.
- grounded: do people stand, sit and walk ON the floor or ground (not floating in the air, not standing on furniture,
  not too big or small for the room), and do objects sit where they belong (a window in a wall, a lamp on the floor
  or a table, nothing hanging in mid-air)? One floating person or object is a 3.
- people: do faces, hands, arms, legs and bodies look natural and well drawn, with expressions and poses that fit
  the moment? Missing people in a scene that talks about someone, twisted limbs, blank faces or the same stiff pose
  everywhere score low.
- places: does each place look real and fit what the voice says (a bathroom when it says bathroom), and does the
  story stay in the place it is set in instead of jumping between unrelated rooms and streets?
- story: does the narration tell one clear story in plain words that a normal viewer follows and would retell? Lines
  that sound deep but say nothing, a lecture dropped into a story, or a twist with no set-up score low.
- overall: would this get watched to the end, and would the channel's owner be proud to post it?
Return JSON only: {{"hook":n,"match":n,"variety":n,"clarity":n,"grounded":n,"people":n,"places":n,"story":n,"overall":n,
"problems":["short concrete problems, max 6"],"fixes":["concrete storyboard/script changes that would fix them, max 5"]}}"""


SETTLE = 0.35  # seconds before a cut: the scene's picture is finished (pens done, figures in place)


def sample_times(duration: float, scenes: list[dict] | None = None, n: int = N_FRAMES) -> list[float]:
    """Where to look. Evenly spaced times catch pen styles mid-drawing and figures mid-move, so the judge scored
    half-drawn pictures. With the render's timeline, every frame is a scene's finished picture just before its cut;
    with fewer scenes than frames, the longest scenes add a middle frame too."""
    sc = [s for s in (scenes or []) if float(s.get("duration") or 0) > 0]
    if not sc:
        return [max(0.05, duration * (i + 0.5) / n) for i in range(n)]
    if len(sc) >= n:
        picks = [sc[round(i * (len(sc) - 1) / (n - 1))] for i in range(n)] if n > 1 else [sc[-1]]
        times = [float(s["start"]) + float(s["duration"]) - min(SETTLE, float(s["duration"]) / 3) for s in picks]
    else:
        times = [float(s["start"]) + float(s["duration"]) - min(SETTLE, float(s["duration"]) / 3) for s in sc]
        longest = sorted(sc, key=lambda s: -float(s["duration"]))
        k = 0
        while len(times) < n and k < len(longest) * 3:
            s = longest[k % len(longest)]
            frac = (1, 2, 3)[k // len(longest) % 3] / 4  # middle, then quarter points
            times.append(float(s["start"]) + float(s["duration"]) * frac)
            k += 1
    return sorted(max(0.05, min(duration - 0.05, t)) if duration else max(0.05, t) for t in times)[:n]


FADE_KEEP = 0.12  # a caption fades in and out over 0.08 s: frames this near a cue's edge show it half see-through


def clear_of_fades(times: list[float], cues: list[dict] | None) -> list[float]:
    """2026-12-15: three of twelve frames caught a caption mid-fade, a faint plate the judge called low contrast;
    a viewer sees it whole. A frame that falls in a fade moves just inside the caption."""
    if not cues:
        return times
    out = []
    for t in times:
        for c in cues:
            a, b = float(c.get("start", 0) or 0), float(c.get("end", 0) or 0)
            if b - a < 2 * FADE_KEEP + 0.05 or not a <= t <= b:
                continue
            if t > b - FADE_KEEP:
                t = b - FADE_KEEP
            elif t < a + FADE_KEEP:
                t = a + FADE_KEEP
            break
        out.append(round(t, 3))
    return out


def _cues_of(video: Path) -> list[dict] | None:
    try:
        d = json.loads((video.parent / "captions.json").read_text(encoding="utf-8"))
        return d if isinstance(d, list) else None
    except (OSError, ValueError):
        return None


def _scenes_of(video: Path) -> list[dict] | None:
    try:
        return json.loads((video.parent / "timeline.json").read_text(encoding="utf-8")).get("scenes")
    except (OSError, ValueError, AttributeError):
        return None


def _frames(video: Path, duration: float) -> bytes:
    with tempfile.TemporaryDirectory() as td:
        tiles = []
        for i, t in enumerate(clear_of_fades(sample_times(duration, _scenes_of(video)), _cues_of(video))):
            out = Path(td) / f"f{i:02d}.jpg"
            subprocess.run([ffmpeg(), "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                            "-vf", "scale=270:-2", "-y", str(out)], capture_output=True, timeout=60)
            if out.exists():
                tiles.append(Image.open(out).convert("RGB"))
        if not tiles:
            raise RuntimeError("no frames extracted")
        w, h = tiles[0].size
        grid = Image.new("RGB", (w * 4, h * 3), "white")
        for i, im in enumerate(tiles):
            grid.paste(im.resize((w, h)), ((i % 4) * w, (i // 4) * h))
        buf = io.BytesIO()
        grid.save(buf, "JPEG", quality=82)
        return buf.getvalue()


def _clamp(d: dict) -> dict:
    out = {}
    for k in KEYS:
        try:
            out[k] = max(1.0, min(10.0, float(d.get(k, 0))))
        except (TypeError, ValueError):
            out[k] = 1.0
    out["problems"] = [str(p)[:200] for p in (d.get("problems") or [])][:6]
    out["fixes"] = [str(p)[:200] for p in (d.get("fixes") or [])][:5]
    return out


def _score(d: dict, model: str) -> dict:
    s = _clamp(d)
    score = round(0.08 * s["hook"] + 0.14 * s["match"] + 0.08 * s["variety"] + 0.08 * s["clarity"] + 0.12 * s["grounded"]
                  + 0.1 * s["people"] + 0.08 * s["places"] + 0.14 * s["story"] + 0.18 * s["overall"], 2)
    low = min(s[k] for k in KEYS)
    s.update(score=score, model=model, verdict="pass" if score >= PASS_SCORE and low >= PASS_EACH else "fail")
    return s


def _json(text: str) -> dict | None:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
        return d if isinstance(d, dict) and "overall" in d else None
    except ValueError:
        return None


def _gemini(img: bytes, prompt: str, skip: set[str] = frozenset()) -> tuple[dict | None, str]:
    key = secrets.get_secret("GEMINI_API_KEY")
    if not key:
        return None, "no GEMINI_API_KEY | "
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=150_000, retry_options=types.HttpRetryOptions(attempts=1)))
    last = ""
    for model in MODELS:
        if model in skip:
            continue
        try:
            r = client.models.generate_content(
                model=model, contents=[types.Part.from_bytes(data=img, mime_type="image/jpeg"), prompt],
                config=types.GenerateContentConfig(temperature=0.2, response_mime_type="application/json", max_output_tokens=4096))
            d = _json(r.text)
            if d:
                return _score(d, model), ""
            last += f"{model}: no JSON | "
        except Exception as e:  # quota, overload, network: next model
            last += f"{model}: {type(e).__name__} {str(e)[:80]} | "
    return None, last


def _free_openrouter_ids() -> set[str]:
    try:
        data = httpx.get("https://openrouter.ai/api/v1/models", timeout=30).json()["data"]
    except Exception:
        return set()
    return {m["id"] for m in data if str((m.get("pricing") or {}).get("prompt")) == "0"
            and str((m.get("pricing") or {}).get("completion")) == "0"}


def _openrouter(img: bytes, prompt: str, skip: set[str] = frozenset()) -> tuple[dict | None, str]:
    key = secrets.get_secret("OPENROUTER_API_KEY")
    if not key:
        return None, "no OPENROUTER_API_KEY | "
    free = _free_openrouter_ids()
    url = "data:image/jpeg;base64," + base64.b64encode(img).decode()
    last = ""
    for model in OPENROUTER_MODELS:
        if model in skip:
            continue
        if model not in free:  # FREE_ONLY: skip anything that is not priced at zero right now
            last += f"{model}: not free/listed | "
            continue
        try:
            r = httpx.post("https://openrouter.ai/api/v1/chat/completions", timeout=180,
                           headers={"Authorization": f"Bearer {key}"},
                           json={"model": model, "temperature": 0.2, "max_tokens": 3000,
                                 "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}},
                                                                           {"type": "text", "text": prompt}]}]})
            if r.status_code != 200:
                last += f"{model}: HTTP {r.status_code} | "
                continue
            d = _json(r.json()["choices"][0]["message"].get("content") or "")
            if d:
                return _score(d, model), ""
            last += f"{model}: no JSON | "
        except Exception as e:
            last += f"{model}: {type(e).__name__} | "
    return None, last


def judge(video: Path, script_text: str, duration: float, keep_sheet: Path | None = None, fmt: str = "short") -> dict:
    """{"verdict": "pass"|"fail"|"unjudged", "score": float, ...scores, problems, fixes}
    keep_sheet: also save the frame grid there (for the owner's Telegram report and later review)."""
    try:
        img = _frames(video, duration or 40)
    except Exception as e:
        return {"verdict": "unjudged", "reason": f"frames: {str(e)[:120]}"}
    if keep_sheet is not None:
        try:
            keep_sheet.write_bytes(img)
        except OSError:
            pass
    kind, shape = ("long-form video", "horizontal YouTube video") if fmt == "long" else ("Shorts", "vertical Short")
    prompt = PROMPT.format(dur=duration or 40, script=script_text[:2500], kind=kind, shape=shape)
    reasons, got = "", []
    for i in range(READINGS):
        used = {g["model"] for g in got}
        for fn in (_gemini, _openrouter):
            out, why = fn(img, prompt, used)
            if out:
                got.append(out)
                break
            reasons += why
        if len(got) < i + 1:
            break  # no other model could read it
    if not got:
        return {"verdict": "unjudged", "reason": reasons[:600]}
    return combine(got)


def combine(readings: list[dict]) -> dict:
    """The mean of each score across the readings, scored as one; problems and fixes from all of them."""
    if len(readings) == 1:
        return readings[0]
    d = {k: sum(float(r[k]) for r in readings) / len(readings) for k in KEYS}
    d["problems"] = [p for r in readings for p in r.get("problems") or []]
    d["fixes"] = [p for r in readings for p in r.get("fixes") or []]
    out = _score(d, "+".join(r["model"] for r in readings))
    out["readings"] = [{k: r[k] for k in KEYS} | {"model": r["model"]} for r in readings]
    return out
