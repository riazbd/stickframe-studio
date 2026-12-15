"""Each video's own look, so no two videos in a row come out of one template.

Owner 2026-12-15: "Can't we make every video so much artistic ... like the video is directed by a very best director?
... and not fixed into one single template?" and "not you, the system will."

The system picks a treatment for every video before its first frame is drawn: a colour grade, a caption look and how
the camera is held. The story decides the family (a tense story is never graded like a sunny one), and the choice
differs from the last videos' choices, so a viewer scrolling the channel sees directed films, not one preset. The
treatment is written into the project's settings, so a re-render keeps it.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import replace
from functools import lru_cache

from PIL import Image

from . import mood

# A grade works like a film colourist's: lift (shadows), gamma (mids) and gain (highlights) per channel, then contrast
# and saturation. Values stay gentle: the cartoon's own colours and the scene's light still lead.
GRADES: dict[str, dict] = {
    "clean":       {"lift": (0, 0, 0), "gamma": (1, 1, 1), "gain": (1, 1, 1), "contrast": 1.0, "sat": 1.0},
    "warm_film":   {"lift": (0.03, 0.015, 0.0), "gamma": (1.04, 1.0, 0.95), "gain": (1.03, 1.0, 0.93),
                    "contrast": 1.03, "sat": 0.94},
    "golden_hour": {"lift": (0.02, 0.008, 0.0), "gamma": (1.08, 1.02, 0.9), "gain": (1.06, 0.99, 0.86),
                    "contrast": 1.05, "sat": 1.06},
    "soft_pastel": {"lift": (0.06, 0.05, 0.06), "gamma": (1.03, 1.02, 1.03), "gain": (0.98, 0.98, 1.0),
                    "contrast": 0.92, "sat": 0.86},
    "punchy":      {"lift": (0, 0, 0), "gamma": (1.0, 1.0, 1.0), "gain": (1.02, 1.02, 1.02), "contrast": 1.12,
                    "sat": 1.14},
    "teal_orange": {"lift": (0.0, 0.02, 0.035), "gamma": (1.02, 1.0, 0.98), "gain": (1.05, 1.0, 0.92),
                    "contrast": 1.07, "sat": 1.02},
    "cool_dawn":   {"lift": (0.0, 0.015, 0.04), "gamma": (0.97, 1.0, 1.05), "gain": (0.96, 0.99, 1.04),
                    "contrast": 1.02, "sat": 0.9},
    "moody":       {"lift": (0.0, 0.01, 0.03), "gamma": (0.92, 0.94, 1.0), "gain": (0.95, 0.96, 1.0),
                    "contrast": 1.08, "sat": 0.8},
    "faded_noir":  {"lift": (0.03, 0.03, 0.04), "gamma": (0.95, 0.95, 0.97), "gain": (0.97, 0.97, 0.98),
                    "contrast": 1.1, "sat": 0.58},
}
LIGHT_GRADES = ("warm_film", "golden_hour", "soft_pastel", "punchy", "teal_orange", "clean")
TENSE_GRADES = ("moody", "cool_dawn", "faded_noir", "teal_orange")

# Caption looks: each is readable on a phone (big, heavy outline, in the top area that YouTube's buttons never cover);
# they differ in typeface, colour and size, so the words feel part of each film, not a preset.
CAPTIONS: dict[str, dict] = {
    "rounded": {},                                                       # the engine's own: Nunito, cream
    # brand bible colours only: Paper letters, Ink outline, on an Ink or Cobalt plate (Riot red is kept for attention)
    "poster":  {"font": "anton", "weight": None, "size_k": 1.08, "fill": "#EFE8DA", "outline": "#0E0D0C"},
    # Paper on a Cobalt plate, Ink outline (2026-12-15: a cobalt outline alone was lost on light rooms)
    "cobalt":  {"font": "nunito", "size_k": 1.0, "fill": "#EFE8DA", "outline": "#0E0D0C", "plate": (35, 64, 255, 210)},
}
# How the camera is held: steady on a tripod, or a hand-held operator's slight living drift.
CAMERAS = ("steady", "handheld")
HANDHELD_PX = 5.0      # design px of drift each way: alive, never shaky
HANDHELD_ZOOM = 1.025  # the margin that drift needs, so no edge of the picture ever shows

KEEP = 3               # none of the last KEEP videos shares this one's grade or caption look


MIN_W, MAX_W = 0.25, 3.0   # a look the results disfavour is picked rarely, never never: it gets a fresh chance


def _pick(options, avoid, seed: str, salt: str, weights: dict | None = None) -> str:
    """Draws one option, skipping the ones just used. weights (from results) make a look that did well likelier and
    one that did badly rarer; a look nobody has judged yet counts as average (1.0)."""
    avoid = list(avoid)   # newest first
    for k in range(len(avoid), -1, -1):   # rule out the last k looks, as many as still leave a choice
        free = [o for o in options if o not in avoid[:k]]
        if free:
            break
    w = [min(MAX_W, max(MIN_W, float((weights or {}).get(o, 1.0) or 1.0))) for o in free]
    x = int(hashlib.sha256(f"{seed}|{salt}".encode()).hexdigest()[:12], 16) / float(16 ** 12) * sum(w)
    for o, wi in zip(free, w):
        x -= wi
        if x < 0:
            return o
    return free[-1]


def choose(story_text: str, recent: list[dict], seed: str, weights: dict | None = None) -> dict:
    """The treatment for a video whose narration is story_text. recent: the last videos' treatments, newest first.
    weights: {"grade": {id: w}, "captions": {id: w}, "camera": {id: w}} learned from how earlier videos scored; the
    recent videos only decide what is not repeated, never what is copied."""
    weights = weights if isinstance(weights, dict) else {}
    tense = mood.story_tone([story_text]) == "tense"
    last = [r for r in recent if isinstance(r, dict)][:KEEP]
    grade = _pick(TENSE_GRADES if tense else LIGHT_GRADES, [r.get("grade") for r in last], seed, "grade",
                  weights.get("grade"))
    caps = _pick(tuple(CAPTIONS), [r.get("captions") for r in last], seed, "captions", weights.get("captions"))
    cam = _pick(CAMERAS, [last[0].get("camera")] if last else [], seed, "camera", weights.get("camera"))
    return {"grade": grade, "captions": caps, "camera": cam}


def valid(t) -> dict | None:
    """A stored treatment, kept only if every part is one this renderer knows."""
    if not isinstance(t, dict):
        return None
    if t.get("grade") in GRADES and t.get("captions") in CAPTIONS and t.get("camera") in CAMERAS:
        return {"grade": t["grade"], "captions": t["captions"], "camera": t["camera"]}
    return None


def learn(rows: list[dict], min_n: int = 2) -> dict:
    """Look weights from results. rows: [{"treatment": {...}, "score": float}] where score is the video's result on a
    common scale (judge score, or views and retention). Each look's weight is its average score over the average of
    all, so a look that keeps doing worse is picked less. A look with fewer than min_n videos keeps 1.0."""
    scored = [(valid(r.get("treatment")), float(r["score"])) for r in rows
              if r.get("score") is not None and valid(r.get("treatment"))]
    if not scored:
        return {}
    mean = sum(s for _, s in scored) / len(scored)
    if mean <= 0:
        return {}
    out: dict = {}
    for part in ("grade", "captions", "camera"):
        by: dict[str, list[float]] = {}
        for t, s in scored:
            by.setdefault(t[part], []).append(s)
        w = {k: round(min(MAX_W, max(MIN_W, (sum(v) / len(v) / mean) ** 2)), 3) for k, v in by.items() if len(v) >= min_n}
        if w:
            out[part] = w
    return out


@lru_cache(maxsize=32)
def _luts(grade_id: str) -> tuple[list[int], float] | None:
    g = GRADES.get(grade_id)
    if g is None or grade_id == "clean":
        return None
    lut: list[int] = []
    for ch in range(3):
        lift, gamma, gain = g["lift"][ch], g["gamma"][ch], g["gain"][ch]
        for i in range(256):
            x = i / 255.0
            x = x * gain + lift * (1 - x)
            x = max(0.0, x) ** (1.0 / gamma)
            x = (x - 0.5) * g["contrast"] + 0.5
            lut.append(int(round(min(1.0, max(0.0, x)) * 255)))
    return lut, float(g["sat"])


def grade(img: Image.Image, grade_id: str | None) -> Image.Image:
    """The video's grade on one frame (texts and captions are drawn after it, in their own colours)."""
    spec = _luts(str(grade_id or ""))
    if spec is None:
        return img
    lut, sat = spec
    rgb = img.convert("RGB") if img.mode != "RGB" else img
    out = rgb.point(lut)
    if abs(sat - 1.0) > 0.01:
        out = Image.blend(out.convert("L").convert("RGB"), out, sat)
    return out


def caption_style(cs, caption_id: str | None, fmt: str, w: int, h: int):
    c = CAPTIONS.get(str(caption_id or ""))
    if not c:
        return cs
    return replace(cs, font=c.get("font", cs.font), weight=c.get("weight", cs.weight), size=cs.size * c.get("size_k", 1.0),
                   fill=c.get("fill", cs.fill), outline=c.get("outline", cs.outline),
                   box=True if c.get("plate") else cs.box, box_rgba=tuple(c["plate"]) if c.get("plate") else cs.box_rgba)


def camera_offset(camera_id: str | None, t: float, seed: str = "") -> tuple[float, float]:
    """Design-pixel drift of a hand-held camera at global time t: slow, smooth, a few pixels."""
    if camera_id != "handheld":
        return 0.0, 0.0
    p = (int(hashlib.sha256(seed.encode()).hexdigest()[:6], 16) % 1000) / 1000.0 * 6.283
    dx = math.sin(t * 0.9 + p) * 0.6 + math.sin(t * 2.3 + 1.7 * p) * 0.4
    dy = math.sin(t * 0.7 + 2.1 * p) * 0.6 + math.sin(t * 1.9 + p) * 0.4
    return dx * HANDHELD_PX, dy * HANDHELD_PX
