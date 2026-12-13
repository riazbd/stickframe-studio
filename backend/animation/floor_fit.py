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


LANE_MIN = 0.22      # an open-floor reading narrower than this is not trusted (the reader guessed)
BODY_HALF = 0.06     # half a standing person's width, as a fraction of the frame width
GAP = 0.14           # two people's centres at least this far apart (staging.PEOPLE_GAP)
FOLLOW_SHOT = 0.1    # a shot centred this close to a person's old place follows them to the new one
MARGIN = 0.02        # feet at least this far below the base of furniture: in front of it, not on it
K_FORWARD = 1.2      # a person may step forward until drawn this much larger than at the front feet line
SIDE_REACH = 0.3     # how far sideways a person may move to find open floor
PROP_HALF = 0.04
GAP_PER_HEIGHT = 0.4   # centres at least 0.4 of a standing person's height apart, measured across the frame
BACK_DEPTH = 0.5       # a person this far back is drawn smaller and higher: still never over someone in front
EDGE = 0.1             # nobody's centre nearer the frame's side than this


def people_gap(char_h: float, fit: float = 1.0, aspect: float | None = None) -> float:
    """How far apart two people's centres must be, as a fraction of the frame width. 2026-12-13, "Why Free Water
    Costs $20": GAP (0.14) is a fraction of the width, but a Short's frame is narrow, so there a person is 0.2 of the
    width across and two people 0.14 apart were drawn one inside the other (judge 4.42: "characters stack on top of
    each other", "severe clipping in frames 8, 11, 12")."""
    if not aspect:
        return GAP
    return max(GAP, round(GAP_PER_HEIGHT * char_h * fit / aspect, 4))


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


def fit_scene(scene: dict, ground: float, horizon: float, char_h: float,
              aspect: float | None = None) -> tuple[dict, dict | None]:
    """Returns (scene, plan). The scene is a fitted copy when its painting carries a usable floor reading.
    `aspect` is the frame's width over its height; with it, people are also kept a body's width apart."""
    sc, p = _fit_scene(scene, ground, horizon, char_h, aspect)
    if aspect:
        fit = p["fit"] if p else 1.0
        gap, unit = people_gap(char_h, fit, aspect), char_h * fit / aspect
        if crowded(sc, gap, unit):
            sc = copy.deepcopy(sc) if sc is scene else sc
            keep_apart(sc, gap, p.get("lane") if p else None, unit)
    if sc is not scene:
        keep_seats_under_sitters(scene, sc)
    return sc, p


SEATS = ("chair", "stool", "bench", "sofa", "couch")  # staging.SEAT_PROPS
SEAT_NEAR = 0.1  # a seat this close across the frame to a sitter is that sitter's seat


def _sitters(sc: dict) -> list[dict]:
    sit_ev = {e.get("target") for e in sc.get("animation_events") or [] if e.get("action") == "sit"}
    return [c for c in sc.get("characters") or [] if isinstance(c.get("x"), (int, float)) and not c.get("in_vehicle")
            and (c.get("pose") == "sit" or c.get("ref") in sit_ev)]


def keep_seats_under_sitters(before: dict, after: dict) -> None:
    """2026-12-13, "The Open Tab Trail": a woman sat beside her chair or in front of it in every scene. Staging puts
    the chair under the hips, then the fitting above moves people onto the painted open floor, apart from each other
    and off the furniture, and moved the chair by its own rules (the probe: her at 551 px, the chair at 518). A seat
    now moves with the person sitting on it: the same shift, the same height, the same size."""
    old = {c.get("ref"): c for c in _sitters(before)}
    seats0 = {q.get("ref"): q for q in before.get("props") or []
              if q.get("prop_id") in SEATS and not q.get("held_by") and isinstance(q.get("x"), (int, float))}
    seats1 = {q.get("ref"): q for q in after.get("props") or [] if q.get("ref") in seats0}
    used: set = set()
    for c1 in _sitters(after):
        c0 = old.get(c1.get("ref"))
        if c0 is None:
            continue
        x0 = float(c0["x"])
        best = min((r for r in seats0 if r not in used and r in seats1), default=None,
                   key=lambda r: abs(float(seats0[r]["x"]) - x0))
        if best is None or abs(float(seats0[best]["x"]) - x0) > SEAT_NEAR:
            continue
        used.add(best)
        q0, q1 = seats0[best], seats1[best]
        s0, s1 = float(c0.get("scale", 1.0) or 1.0), float(c1.get("scale", 1.0) or 1.0)
        k = s1 / s0 if s0 > 0 else 1.0
        q1["x"] = round(float(c1["x"]) + (float(q0["x"]) - x0) * k, 4)
        q1["y"] = c1.get("y") if isinstance(c1.get("y"), (int, float)) else None
        q1["scale"] = round(float(q0.get("scale", 1.0) or 1.0) * k, 4)
        q1["depth"] = float(c1.get("depth") or 0.0) if q1["y"] is None else 0.0


def _close_scene(sc: dict) -> bool:
    from ..styles.cartoon.staging import CLOSE_ACTIONS
    return any(e.get("action") in CLOSE_ACTIONS for e in sc.get("animation_events") or [])


def _standing(sc: dict) -> list[dict]:
    return [c for c in sc.get("characters") or [] if c.get("visible", True) and not c.get("in_vehicle")
            and isinstance(c.get("x"), (int, float)) and c.get("pose") != "lying"]


def _is_back(c: dict) -> bool:
    if isinstance(c.get("y"), (int, float)) and float(c.get("scale", 1.0) or 1.0) < 0.9:
        return True  # placed higher and drawn smaller: further back
    return float(c.get("depth") or 0) >= BACK_DEPTH


# How far a pose reaches forward of the feet, as a fraction of the person's height (measured on the drawn cartoon,
# 2026-12-13): a barista slumping over the counter and a customer leaning in, 0.24 apart, met head to head.
REACH_H = {"slump": 0.2, "lean_in": 0.2, "bow": 0.2, "point": 0.22, "crouch": 0.1, "shrug": 0.05, "talk": 0.05,
           "think": 0.03, "hold": 0.08, "wave": 0.05}


def _reach(sc: dict, c: dict, toward_right: bool) -> float:
    """The furthest forward reach, in person heights, of the poses `c` takes in the scene, when facing the other."""
    facing = str(c.get("facing", "right"))
    if facing not in ("left", "right") or (facing == "right") != toward_right:
        return 0.0
    poses = [str(c.get("pose", "stand"))] + [str(e.get("action")) for e in sc.get("animation_events") or []
                                             if e.get("target") == c.get("ref")]
    return max((REACH_H.get(p, 0.0) for p in poses), default=0.0)


def _pair_need(sc: dict, a: dict, b: dict, gap: float, unit: float) -> float:
    """Centre distance a (left) and b (right) need: a body's width plus whatever each reaches toward the other."""
    base = gap if not (_is_back(a) or _is_back(b)) else gap * 0.75
    if _is_back(a) != _is_back(b):
        return base  # one is set back: only their bodies must not cover each other
    return base + unit * (_reach(sc, a, True) + _reach(sc, b, False))


def crowded(sc: dict, gap: float, unit: float = 0.0) -> bool:
    if _close_scene(sc):
        return False
    people = sorted(_standing(sc), key=lambda c: float(c["x"]))
    for i, a in enumerate(people):
        for b in people[i + 1:]:
            if float(b["x"]) - float(a["x"]) < _pair_need(sc, a, b, gap, unit) - 1e-6:
                return True
    return False


def keep_apart(sc: dict, gap: float, lane: tuple[float, float] | None = None, unit: float = 0.0) -> None:
    """People in front are spread apart around where they stood (inside the open floor when it is wide enough, else
    as near it as the frame allows), a body's width plus how far each leans toward the other; a person further back
    moves sideways off anyone in front, because a smaller figure over a bigger one reads as standing on their head
    ("how rare it is" frame, 2026-12-13). `unit` is a person's height as a fraction of the frame width."""
    people = _standing(sc)
    front = sorted((c for c in people if not _is_back(c)), key=lambda c: float(c["x"]))
    moved: dict[str, tuple[float, float]] = {}
    needs = [_pair_need(sc, a, b, gap, unit) for a, b in zip(front, front[1:])]
    if front and any(float(b["x"]) - float(a["x"]) < n for a, b, n in zip(front, front[1:], needs)):
        span = sum(needs)
        if span > 1 - 2 * EDGE:
            needs = [n * (1 - 2 * EDGE) / span for n in needs]
            span = 1 - 2 * EDGE
        xs = [float(c["x"]) for c in front]
        lo, hi = (lane[0] + BODY_HALF, lane[1] - BODY_HALF) if lane and lane[1] - lane[0] - 2 * BODY_HALF >= span \
            else (EDGE, 1 - EDGE)
        mid = _clamp((min(xs) + max(xs)) / 2, lo + span / 2, hi - span / 2)
        x1 = mid - span / 2
        for k, c in enumerate(front):
            x0 = float(c["x"])
            if k:
                x1 += needs[k - 1]
            if round(x1, 4) != x0:
                c["x"] = round(x1, 4)
                moved[c.get("ref")] = (x0, c["x"])
    taken = [float(c["x"]) for c in front]
    for c in sorted((c for c in people if _is_back(c)), key=lambda c: float(c["x"])):
        x = float(c["x"])
        need = gap * 0.75
        if all(abs(x - t) >= need for t in taken):
            taken.append(x)
            continue
        spots = [round(x + d * 0.01 * s, 4) for d in range(1, 90) for s in (1, -1)]
        x1 = next((v for v in spots if EDGE <= v <= 1 - EDGE and all(abs(v - t) >= need for t in taken)), None)
        if x1 is None:
            c["visible"] = False  # no room beside the others: an extra in the back is better left out than on a head
            continue
        c["x"] = x1
        moved[c.get("ref")] = (x, x1)
        taken.append(x1)
    for ev in sc.get("animation_events") or []:
        prm = ev.get("params")
        if ev.get("action") in ("walk_to", "run_to") and isinstance(prm, dict) and ev.get("target") in moved \
                and isinstance(prm.get("x"), (int, float)):
            x0, x1 = moved[ev["target"]]
            prm["x"] = round(_clamp(float(prm["x"]) + (x1 - x0), EDGE, 1 - EDGE), 4)
    shots = list(sc.get("shots") or [])
    if isinstance(sc.get("camera"), dict):
        shots.append(sc["camera"])
    for sh in shots:
        fx = sh.get("focus_x")
        if not isinstance(fx, (int, float)) or float(sh.get("zoom", 1.0) or 1.0) <= 1.15 and sh is not sc.get("camera"):
            continue
        for x0, x1 in moved.values():
            if abs(float(fx) - x0) <= FOLLOW_SHOT:
                sh["focus_x"] = round(_clamp(float(fx) + (x1 - x0), 0.1, 0.9), 4)
                break


def _fit_scene(scene: dict, ground: float, horizon: float, char_h: float,
               aspect: float | None = None) -> tuple[dict, dict | None]:
    gap = people_gap(char_h, 1.0, aspect)
    bg = scene.get("background") if isinstance(scene.get("background"), dict) else {}
    pnt = bg.get("painting") if isinstance(bg.get("painting"), dict) else {}
    fl = pnt.get("floor")
    p = plan(fl, ground, horizon, char_h) if isinstance(fl, dict) else None
    top = _profile(pnt.get("floor_top"))
    if p is None:
        if not top:
            return scene, None
        sc = copy.deepcopy(scene)
        keep_off_furniture(sc, top, ground, horizon, gap)
        return sc, None
    g1, h1, fit = p["ground"], p["horizon"], p["fit"]
    lane = clear_lane(fl)
    if lane:
        p["lane"] = lane
    if abs(g1 - ground) < 0.005 and abs(fit - 1.0) < 0.01 and abs(h1 - horizon) < 0.005 and not lane and not top:
        return scene, p
    sc = copy.deepcopy(scene)
    if lane:
        keep_on_open_floor(sc, lane, people_gap(char_h, fit, aspect))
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
    if top:
        keep_off_furniture(sc, top, g1, h1, people_gap(char_h, fit, aspect))
    return sc, p


def clear_lane(floor: dict) -> tuple[float, float] | None:
    """Where across the picture the open floor is, (left, right) as fractions of the frame width, from the floor
    reading, or None when the reading has no usable range."""
    try:
        lo, hi = float(floor["clear_left"]), float(floor["clear_right"])
    except (KeyError, TypeError, ValueError):
        return None
    lo, hi = max(0.0, lo), min(1.0, hi)
    if hi - lo < LANE_MIN or (lo <= 0.02 and hi >= 0.98):
        return None  # too narrow to trust, or the whole width: nothing to keep people off
    return round(lo, 4), round(hi, 4)


def keep_on_open_floor(sc: dict, lane: tuple[float, float], gap: float = GAP) -> None:
    """2026-12-13, owner's screenshots of "The Supermarket Floor Rule": a man stood on a painted shelf and on the
    checkout counter, because every x across the picture was taken as floor. People, the spots they walk to and things
    standing on the floor stay inside the open floor the reading found; shots aimed at a moved person follow them."""
    lo, hi = lane[0] + BODY_HALF, lane[1] - BODY_HALF
    if hi <= lo:
        lo = hi = (lane[0] + lane[1]) / 2
    moved: dict[str, tuple[float, float]] = {}
    for c in sc.get("characters") or []:
        if c.get("in_vehicle") or not isinstance(c.get("x"), (int, float)) or isinstance(c.get("y"), (int, float)):
            continue
        x0 = float(c["x"])
        x1 = round(_clamp(x0, lo, hi), 4)
        if x1 != x0:
            c["x"] = x1
            moved[c.get("ref")] = (x0, x1)
    people = sorted((c for c in sc.get("characters") or [] if c.get("ref") in moved or c.get("visible", True))
                    , key=lambda c: float(c.get("x", 0.5)))
    people = [c for c in people if not c.get("in_vehicle") and isinstance(c.get("x"), (int, float))
              and not isinstance(c.get("y"), (int, float)) and float(c.get("depth") or 0) < 0.5]
    if moved and len(people) > 1 and any(float(b["x"]) - float(a["x"]) < gap for a, b in zip(people, people[1:])):
        span = gap * (len(people) - 1)
        if span > 1 - 2 * EDGE:
            gap, span = (1 - 2 * EDGE) / (len(people) - 1), 1 - 2 * EDGE
        mid = _clamp((lo + hi) / 2, EDGE + span / 2, 1 - EDGE - span / 2)
        for k, c in enumerate(people):
            x0 = moved.get(c.get("ref"), (float(c["x"]), 0))[0]
            c["x"] = round(mid - span / 2 + k * gap, 4)
            moved[c.get("ref")] = (x0, c["x"])
    for q in sc.get("props") or []:
        if q.get("held_by") or isinstance(q.get("y"), (int, float)) or q.get("layer", "main") != "main" \
                or not isinstance(q.get("x"), (int, float)):
            continue
        q["x"] = round(_clamp(float(q["x"]), lane[0] + 0.03, lane[1] - 0.03), 4)
    for ev in sc.get("animation_events") or []:
        prm = ev.get("params")
        if ev.get("action") in ("walk_to", "run_to") and isinstance(prm, dict) and isinstance(prm.get("x"), (int, float)):
            prm["x"] = round(_clamp(float(prm["x"]), lo, hi), 4)
    shots = list(sc.get("shots") or [])
    cam = sc.get("camera")
    if isinstance(cam, dict):
        shots.append(cam)
    for sh in shots:
        fx = sh.get("focus_x")
        if not isinstance(fx, (int, float)):
            continue
        for x0, x1 in moved.values():
            if abs(float(fx) - x0) <= FOLLOW_SHOT:
                sh["focus_x"] = round(_clamp(float(fx) + (x1 - x0), 0.1, 0.9), 4)
                break


def _profile(v) -> list[float] | None:
    if not isinstance(v, list) or len(v) < 8:
        return None
    try:
        out = [float(x) for x in v]
    except (TypeError, ValueError):
        return None
    return out if all(0.0 <= x <= 1.0 for x in out) else None


def _need(top: list[float], x: float, half: float) -> float:
    """How low feet at `x` must be to stand in front of everything the body covers (fraction of frame height)."""
    n = len(top)
    a = max(0, int((x - half) * n))
    b = min(n, int((x + half) * n) + 1)
    return max(top[a:b] or [0.0]) + MARGIN


def _depth_k(depth) -> float:
    try:
        d = float(depth or 0.0)
    except (TypeError, ValueError):
        d = 0.0
    return max(0.4, 1.0 - 0.6 * max(0.0, min(0.9, d)))  # scene_runtime.depth_place


def _side_spot(top: list[float], x: float, y: float, half: float, taken: list[float], gap: float = GAP) -> float | None:
    """The nearest x where feet at `y` are on open floor and nobody else stands, or None."""
    for step in range(1, int(SIDE_REACH / 0.01) + 1):
        for x1 in (x + step * 0.01, x - step * 0.01):
            if 0.1 <= x1 <= 0.9 and _need(top, x1, half) <= y and all(abs(x1 - t) >= gap for t in taken):
                return round(x1, 4)
    return None


def keep_off_furniture(sc: dict, top: list[float], ground: float, horizon: float, gap: float = GAP) -> None:
    """2026-12-13, owner's screenshots of "The Supermarket Floor Rule": a man stood on a painted shelf and on the
    checkout counter. A figure placed further back (depth) has its feet higher in the frame; when the painted
    furniture's base is lower than those feet, the figure reads as standing on it. Such a person steps forward until
    their feet are in front of it (drawn a little larger, as anyone nearer the camera is), or, when that would take
    too big a step, moves sideways to open floor. `top` is floor_mask.floor_profile of the picture as framed."""
    span = max(1e-3, ground - horizon)
    moved: dict[str, tuple[float, float]] = {}
    chars = [c for c in sc.get("characters") or [] if not c.get("in_vehicle") and isinstance(c.get("x"), (int, float))
             and not isinstance(c.get("y"), (int, float))]
    for c in chars:
        x = float(c["x"])
        k = _depth_k(c.get("depth"))
        y = horizon + span * k
        need = _need(top, x, BODY_HALF)
        if y >= need:
            continue
        k_need = (need - horizon) / span
        if k_need <= 1.0:
            c["depth"] = round((1.0 - k_need) / 0.6, 4)
            if c["depth"] <= 0.001:
                c.pop("depth")
        elif k_need <= K_FORWARD:
            c.pop("depth", None)
            c["y"] = round(need, 4)
            c["scale"] = round(float(c.get("scale", 1.0) or 1.0) * k_need / k, 4)
        else:
            taken = [float(o["x"]) for o in chars if o is not c]
            x1 = _side_spot(top, x, y, BODY_HALF, taken, gap)
            if x1 is not None:
                c["x"] = x1
                moved[c.get("ref")] = (x, x1)
    feet = {c.get("ref"): (float(c["y"]) if isinstance(c.get("y"), (int, float)) else horizon + span * _depth_k(c.get("depth")))
            for c in sc.get("characters") or [] if isinstance(c.get("x"), (int, float))}
    for ev in sc.get("animation_events") or []:
        prm = ev.get("params")
        if ev.get("action") not in ("walk_to", "run_to") or not isinstance(prm, dict) \
                or not isinstance(prm.get("x"), (int, float)) or ev.get("target") not in feet:
            continue
        x = float(prm["x"])
        k = _depth_k(prm["depth"]) if "depth" in prm else None
        y = horizon + span * k if k is not None else feet[ev.get("target")]
        need = _need(top, x, BODY_HALF)
        if y >= need:
            continue
        if k is not None and (need - horizon) / span <= 1.0:
            prm["depth"] = round((1.0 - (need - horizon) / span) / 0.6, 4)
            continue
        x1 = _side_spot(top, x, y, BODY_HALF, [])
        if x1 is not None:
            prm["x"] = x1
    for q in sc.get("props") or []:
        if q.get("held_by") or isinstance(q.get("y"), (int, float)) or q.get("layer", "main") != "main" \
                or not isinstance(q.get("x"), (int, float)):
            continue
        x = float(q["x"])
        if _need(top, x, PROP_HALF) > ground:
            x1 = _side_spot(top, x, ground, PROP_HALF, [])
            if x1 is not None:
                q["x"] = x1
    if moved:
        shots = list(sc.get("shots") or [])
        if isinstance(sc.get("camera"), dict):
            shots.append(sc["camera"])
        for sh in shots:
            fx = sh.get("focus_x")
            if not isinstance(fx, (int, float)):
                continue
            for x0, x1 in moved.values():
                if abs(float(fx) - x0) <= FOLLOW_SHOT:
                    sh["focus_x"] = round(_clamp(float(fx) + (x1 - x0), 0.1, 0.9), 4)
                    break
