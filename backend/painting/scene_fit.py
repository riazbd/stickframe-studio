"""Make code-drawn scenes sit inside a painting.

Three jobs, all style-agnostic:

* Set pieces. Static furniture and architecture props (a door nobody opens, a lamp nobody switches) are the
  painting's job once a place is painted, so the compositor stops drawing them; the painter is told about them
  instead (`set_piece_words`). Props that an event touches (a door that opens, a lamp that goes off) stay drawn.
* Painted practicals. Bright, compact light sources in a night or dusk painting (lamps, windows, signs) are
  found once per painting. The scene's main light is moved onto the strongest one, so the style's light pool and
  the character's shading agree with the picture.
* Practical dimming. A darkened copy of the painting has those lamps and their painted glow turned down; when the
  scene's main light flickers or goes off, the frame blends toward it, so the painted lamps react to light events.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

try:
    import cv2  # type: ignore
except Exception:  # noqa: BLE001
    cv2 = None

# Props that are part of a place rather than something a character handles or that carries the story by itself.
SET_PIECES: dict[str, str] = {
    "door": "a door", "lamp": "a floor lamp", "window": "a window", "bed": "a bed", "table": "a table",
    "chair": "a chair", "tree": "a tree", "streetlight": "a street lamp", "phone_booth": "a phone booth",
    "crates": "stacked crates", "car": "a parked car", "mirror": "a wall mirror", "tv": "a television",
}

DIM_STRENGTH = 0.82        # how far a painted lamp and its glow darken when the scene light is fully off
MAX_ANCHORS = 4


# Events that change a set piece in a way the painting can't show: a door that opens, a lamp that goes off, a chair
# that is pushed. A shake, a glow, a text pinned to it or a glance at it doesn't: frames 2026-12-12 showed a
# code-drawn window floating over the painted room, in front of the lead's head, because the model shook it.
CHANGES_A_SET_PIECE = {"prop_state", "prop_move", "prop_fall", "prop_hide", "prop_reveal", "light_on", "light_off",
                       "light_flicker", "light_move", "pick_up", "drop", "give", "push", "pull", "transform", "drag"}


def _touched_refs(scene: dict) -> set[str]:
    refs: set[str] = set()
    for ev in scene.get("animation_events") or []:
        if ev.get("action") not in CHANGES_A_SET_PIECE:
            continue
        if ev.get("target"):
            refs.add(str(ev["target"]))
        for v in (ev.get("params") or {}).values():
            if isinstance(v, str):
                refs.add(v)
    return refs


# Frames 2026-12-13 ("Why a Bigger Tip Saves Money"): a woman sat on thin air in a painted booth, because the chair
# set under her hips was a static set piece and the painting, which can't know where she sits, was left to draw it.
# A seat that holds a sitting or lying person is the person's prop, not the place's.
SEATS = {"chair", "bed", "stool", "bench", "sofa", "couch"}
SEATED_POSES = {"sit", "sitting", "lying"}


def _has_sitter(scene: dict) -> bool:
    if any(c.get("pose") in SEATED_POSES for c in scene.get("characters") or []):
        return True
    return any(e.get("action") in SEATED_POSES for e in scene.get("animation_events") or [])


def static_set_pieces(scene: dict) -> list[dict]:
    """Set-piece props in the scene that no event touches and nobody sits on."""
    touched = _touched_refs(scene)
    sat = _has_sitter(scene)
    return [p for p in scene.get("props") or [] if p.get("prop_id") in SET_PIECES and p.get("ref") not in touched
            and not p.get("held_by") and not (sat and p.get("prop_id") in SEATS)]


def hidden_prop_refs(scene: dict) -> set[str]:
    """Refs the compositor skips when the scene's background is painted."""
    return {p["ref"] for p in static_set_pieces(scene)}


# Big things a story happens at, that no prop can stand in for. Farm-silo Short 2026-12-12: the plot was a knock on a
# grain silo, the painting of "the dark farmyard" had none, and the model drew the silo as a rocket.
LANDMARKS = re.compile(
    r"\b(grain silo|silo|barn|lighthouse|water tower|windmill|clock tower|bell tower|tower|bridge|pier|dock|jetty|"
    r"tent|campfire|fountain|statue|gazebo|wishing well|shed|greenhouse|bus stop|gas pump|petrol pump|mailbox|gate|"
    r"playground|tire swing|swing set|ferris wheel|church|chapel|log cabin|porch|treehouse|scarecrow|tractor|"
    r"mile marker|billboard|phone booth|vending machine|elevator|escalator|staircase|fireplace|hearth|"
    r"checkout counter|reception desk|bar counter|stage)\b", re.I)


def landmark_words(scenes: list[dict]) -> list[str]:
    """Landmarks the scenes' plans name (summary, main action), for the painter to draw into the place."""
    seen: list[str] = []
    for sc in scenes:
        text = " ".join(str(sc.get(k) or "") for k in ("summary", "main_action"))
        loc = str((sc.get("background") or {}).get("location") or "").lower()
        for m in LANDMARKS.finditer(text):
            w = m.group(1).lower()
            if w not in loc and w not in seen and not any(w in x for x in seen):
                seen.append(w)
    return seen


def set_piece_words(scenes: list[dict]) -> list[str]:
    seen: list[str] = []
    for sc in scenes:
        for p in static_set_pieces(sc):
            w = SET_PIECES[p["prop_id"]]
            if w not in seen:
                seen.append(w)
    return seen


# ----------------------------------------------------------------------------------------------- practicals
@dataclass
class Anchor:
    x: float          # 0..1 across the painting as rendered (after cover-fit)
    y: float
    strength: float   # relative brightness * size, the strongest is 1.0
    color: tuple[int, int, int]


@dataclass
class Practicals:
    anchors: list[Anchor]
    dark: np.ndarray | None     # HxWx3 uint8, same size as the background raster


def find(bg_rgb: np.ndarray) -> Practicals:
    """Find painted light sources in an RGB uint8 image and build the dimmed copy."""
    if cv2 is None:
        return Practicals([], None)
    H, W = bg_rgb.shape[:2]
    sw = 320
    sh = max(8, round(H * sw / W))
    small = cv2.resize(bg_rgb, (sw, sh), interpolation=cv2.INTER_AREA).astype(np.float32)
    lum = small @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    local = cv2.GaussianBlur(lum, (0, 0), sigmaX=sw * 0.06)
    thr = max(150.0, float(np.percentile(lum, 99.0)))
    core = ((lum >= thr) & (lum - local > 38)).astype(np.uint8)
    n, labels, stats, cents = cv2.connectedComponentsWithStats(core, connectivity=8)
    area_total = sw * sh
    comps = []
    for i in range(1, n):
        a = stats[i, cv2.CC_STAT_AREA]
        if a < 3 or a > area_total * 0.03:  # specks, or a whole bright sky/wall: not a practical light
            continue
        m = labels == i
        peak = float(lum[m].max())
        col = small[m].mean(axis=0)
        comps.append((peak / 255.0 * (a ** 0.5), i, cents[i], col))
    if not comps:
        return Practicals([], None)
    comps.sort(key=lambda c: -c[0])
    comps = comps[:MAX_ANCHORS * 2]
    keep = np.zeros_like(core)
    for _, i, _, _ in comps:
        keep[labels == i] = 1
    core_f = cv2.dilate(keep, np.ones((3, 3), np.uint8)).astype(np.float32)
    halo = cv2.GaussianBlur(core_f, (0, 0), sigmaX=sw * 0.035)
    halo = halo / max(1e-6, float(halo.max()))
    # only darken what is actually brighter than its surroundings: lamps and painted glow, not the walls
    lift = np.clip((lum - local) / 60.0, 0, 1)
    mask = np.clip(core_f + halo * (0.35 + 0.65 * lift), 0, 1)
    mask = cv2.resize(mask, (W, H), interpolation=cv2.INTER_LINEAR)
    dark = (bg_rgb.astype(np.float32) * (1.0 - DIM_STRENGTH * mask[..., None])).clip(0, 255).astype(np.uint8)
    top = comps[0][0]
    anchors = [Anchor(float(c[0]) / sw, float(c[1]) / sh, s / top, tuple(int(v) for v in col))
               for s, _, c, col in comps[:MAX_ANCHORS]]
    return Practicals(anchors, dark)


def primary_light(scene: dict) -> dict | None:
    """The scene's own main light (not one emitted by a prop): what painted lamps follow."""
    best, score = None, -1.0
    for lt in scene.get("lights") or []:
        if lt.get("kind", "point") not in ("point", "window"):
            continue
        s = float(lt.get("intensity", 1.0)) * float(lt.get("radius", 0.35))
        if s > score:
            best, score = lt, s
    return best
