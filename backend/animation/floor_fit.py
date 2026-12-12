"""Fit a scene's people and objects to the floor of its painted picture.

2026-12-12: the owner saw a figure "standing in the air". Every room got the style's one feet line (0.70 of the
frame in a Short, 0.82 in a long video) whatever the picture showed, so in many rooms people stood on the back wall
or on the bed. Each painting is now read once (painting.service.measure_floors) for where the open floor is, how tall a
standing adult looks there and where the eye-level line is, as the frame shows it. This module moves the floor band
of the scene (from the horizon down to the feet line) onto the painted one, and scales the cast to the painted size.

The reading comes from a small free vision model, so it is clamped: the feet line moves at most a little above the
style's own and never below 0.93 (feet stay in frame), and the cast shrinks by at most 15% and never grows more than 5%.
"""
from __future__ import annotations

import copy

FEET_MAX = 0.93
FEET_UP = 0.06          # the feet line may move at most this far above the style's own
FIT_MIN, FIT_MAX = 0.85, 1.05  # the reader's adult height runs large: 1.25 gave giants (2026-12-12 sheet)
HORIZON_MIN, HORIZON_MAX = 0.30, 0.62
FOCUS_MIN, FOCUS_MAX = 0.30, 0.75


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def plan(floor: dict, ground: float, horizon: float, char_h: float) -> dict | None:
    """The new feet line, horizon and cast size for a reading, or None when the reading is unusable.
    `char_h` is the style's standing height as a fraction of the frame height."""
    try:
        feet = float(floor["feet_y"])
        person = float(floor["person_h"])
        hz = float(floor.get("horizon", horizon))
    except (KeyError, TypeError, ValueError):
        return None
    feet = _clamp(feet, ground - FEET_UP, FEET_MAX)
    hz = _clamp(hz, HORIZON_MIN, min(HORIZON_MAX, feet - 0.18))
    fit = _clamp(person / max(0.05, char_h), FIT_MIN, FIT_MAX)
    # a head must stay in frame: a standing adult at the feet line is at most the space above it
    fit = min(fit, max(FIT_MIN, (feet - 0.03) / max(0.05, char_h)))
    return {"ground": round(feet, 4), "horizon": round(hz, 4), "fit": round(fit, 4)}


def _map_y(y: float, g0: float, h0: float, g1: float, h1: float) -> float:
    """Map a point of the old floor band (horizon h0 .. feet line g0) onto the new one; points above the old horizon
    keep their distance above it."""
    if y >= h0:
        k = (y - h0) / max(1e-3, g0 - h0)
        return h1 + k * (g1 - h1)
    return y + (h1 - h0)


def fit_scene(scene: dict, ground: float, horizon: float, char_h: float) -> tuple[dict, dict | None]:
    """Returns (scene, plan). The scene is a fitted copy when its painting carries a usable floor reading."""
    bg = scene.get("background") if isinstance(scene.get("background"), dict) else {}
    pnt = bg.get("painting") if isinstance(bg.get("painting"), dict) else {}
    fl = pnt.get("floor")
    p = plan(fl, ground, horizon, char_h) if isinstance(fl, dict) else None
    if p is None:
        return scene, None
    g1, h1, fit = p["ground"], p["horizon"], p["fit"]
    if abs(g1 - ground) < 0.005 and abs(fit - 1.0) < 0.01 and abs(h1 - horizon) < 0.005:
        return scene, p
    sc = copy.deepcopy(scene)
    movers = set()
    for key in ("characters", "props"):
        for spec in sc.get(key) or []:
            movers.add(spec.get("ref"))
            if isinstance(spec.get("y"), (int, float)):
                spec["y"] = round(_map_y(float(spec["y"]), ground, horizon, g1, h1), 4)
            # depth: a figure further back is drawn smaller; keep that ratio and add the painted size
            spec["scale"] = round(float(spec.get("scale", 1.0) or 1.0) * fit, 4)
    for ev in sc.get("animation_events") or []:
        prm = ev.get("params")
        if not isinstance(prm, dict) or ev.get("target") not in movers:
            continue
        for k in ("y", "ground_y"):
            if isinstance(prm.get(k), (int, float)):
                prm[k] = round(_map_y(float(prm[k]), ground, horizon, g1, h1), 4)
    for sh in sc.get("shots") or []:
        if isinstance(sh.get("focus_y"), (int, float)):
            sh["focus_y"] = round(_clamp(float(sh["focus_y"]) + (g1 - ground), FOCUS_MIN, FOCUS_MAX), 4)
    cam = sc.get("camera")
    if isinstance(cam, dict) and isinstance(cam.get("focus_y"), (int, float)):
        cam["focus_y"] = round(_clamp(float(cam["focus_y"]) + (g1 - ground), FOCUS_MIN, FOCUS_MAX), 4)
    return sc, p
