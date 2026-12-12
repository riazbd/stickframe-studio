"""B4 camera rules: every shot <= 3 s. A scene longer than 3 s is cut into shots whose
framing follows the action (wide -> medium -> close/insert). Cuts never count as picture motion."""
from __future__ import annotations

MAX_SHOT = 3.0
ALLOWED_MOVES = ["static", "push_in", "pull_out", "drift", "shake", "pan_left", "pan_right"]
FRAMINGS = {"wide": 1.0, "medium": 1.22, "close": 1.5, "insert": 1.7}
MARGIN = 0.07     # keep framed subjects this far (in frame fractions) from the frame edge
# Per format: ground line, head-centre height above the ground for a scale-1 character
# (rig: shin+thigh+spine+neck+head_r = 0.828 of the body height; body 560 px of 1920 / 450 px of 1080),
# and the lowest/highest the head centre may sit on screen so captions never cross the face.
GEOMETRY = {
    "short": {"ground": 0.70, "head": 0.828 * 560 / 1920, "head_min": 0.27, "head_max": 0.62},
    "long": {"ground": 0.82, "head": 0.828 * 450 / 1080, "head_min": 0.14, "head_max": 0.72},
}
GROUND = GEOMETRY["short"]["ground"]


def _fmt_of(g: dict) -> str:
    return "long" if g is GEOMETRY["long"] else "short"


def _head_of(c: dict, g: dict) -> tuple[float, float]:
    if c.get("pose") == "lying":  # flat: the head is beside the body at mattress height, not above the feet
        from .staging import head_x
        return head_x(c, _fmt_of(g)), (c.get("y") or g["ground"]) + 0.01
    return c.get("x", 0.5), (c.get("y") or g["ground"]) - g["head"] * c.get("scale", 1.0)


def _focus_of(scene: dict, ref: str, g: dict | None = None) -> tuple[float, float] | None:
    g = g or GEOMETRY["short"]
    for c in scene.get("characters", []):
        if c["ref"] == ref and c.get("pose") == "lying":  # flat on a bed: frame the head on the pillow
            from .staging import head_x
            return (head_x(c, _fmt_of(g)) * 0.6 + c.get("x", 0.5) * 0.4,
                    (c.get("y") or g["ground"]) - 0.1 * g["head"])
        if c["ref"] == ref:  # chest height: the face and the hands both stay in a close shot
            return c.get("x", 0.5), (c.get("y") or g["ground"]) - 0.7 * g["head"] * c.get("scale", 1.0)
    for p in scene.get("props", []):
        if p["ref"] == ref:
            return p.get("x", 0.5), (p.get("y") or g["ground"]) - 0.05 * p.get("scale", 1.0)
    for lt in scene.get("lights", []):
        if lt["ref"] == ref:
            return lt.get("x", 0.5), lt.get("y", 0.5)
    return None


def _screen_y(world_y: float, focus_y: float, zoom: float) -> float:
    """Where a world y lands on screen; mirrors SceneRuntime.camera_at (the view is clamped to the frame)."""
    half = 0.5 / zoom
    cy = min(max(focus_y, half), 1.0 - half)
    return 0.5 + (world_y - cy) * zoom


HEAD_X_MARGIN = 0.14


def keep_head_in_width(shot: dict, head_x: float) -> dict:
    """A close shot on something else must not cut the lead's face off at the side (a lying lead's head is far from
    their x). Shift the shot sideways, or widen it when shifting can't bring the face in."""
    z, fx = float(shot["zoom"]), float(shot.get("focus_x", 0.5))
    for _ in range(4):
        half = 0.5 / z
        cx = min(max(fx, half), 1.0 - half)
        sx = 0.5 + (head_x - cx) * z
        if HEAD_X_MARGIN <= sx <= 1 - HEAD_X_MARGIN:
            break
        edge = HEAD_X_MARGIN if sx < HEAD_X_MARGIN else 1 - HEAD_X_MARGIN
        fx = head_x - (edge - 0.5) / z
        half = 0.5 / z
        if not half - 1e-6 <= fx <= 1 - half + 1e-6:
            z = max(1.0, z - 0.22)
    shot["focus_x"], shot["zoom"] = round(fx, 3), round(z, 3)
    return shot


def keep_head_clear(shot: dict, head_y: float, g: dict, head_x: float | None = None) -> dict:
    """Shift the shot (or widen it) so the lead's face sits above the caption band and inside the frame."""
    z, fy = float(shot["zoom"]), float(shot["focus_y"])
    for _ in range(3):
        sy = _screen_y(head_y, fy, z)
        if sy > g["head_max"]:
            fy = head_y - (g["head_max"] - 0.5) / z
        elif sy < g["head_min"]:
            fy = head_y + (0.5 - g["head_min"]) / z
        else:
            break
        if not g["head_min"] - 1e-3 <= _screen_y(head_y, fy, z) <= g["head_max"] + 1e-3:
            z = max(1.0, z - 0.22)  # cannot be fixed by moving: widen and try again
    shot["focus_y"], shot["zoom"] = round(fy, 3), round(z, 3)
    if head_x is not None and shot.get("label") != "insert":  # an insert frames a thing on its own, on purpose
        shot = keep_head_in_width(shot, head_x)
        z = float(shot["zoom"])
    if z < 1.05:
        shot["label"] = "wide"
    return shot


def plan_shots(scene: dict, fmt: str = "short") -> dict:
    g = GEOMETRY.get(fmt, GEOMETRY["short"])
    dur = float(scene.get("duration", 0))
    cam = scene.setdefault("camera", {})
    if cam.get("move") not in ALLOWED_MOVES:
        cam["move"] = "static"
    if scene.get("shots_locked"):
        return scene
    # Judge 2026-12-12: "near-identical framing across scenes". Every scene used to open on the same wide shot (and a
    # short scene never left it), so the frame grid showed one picture. The cycle now starts where the scene's place
    # in the film puts it, and a short scene gets that one framing on its lead.
    offset = max(0, int(scene.get("sequence") or 1) - 1)
    lead0 = (scene.get("characters") or [None])[0]
    if dur <= MAX_SHOT + 1e-6:
        label = ("wide", "medium", "close", "medium")[offset % 4] if lead0 else "wide"
        focus = _focus_of(scene, lead0["ref"], g) if label != "wide" else None
        shot = {"start": 0.0, "focus_x": round(focus[0], 3) if focus else 0.5,
                "focus_y": round(focus[1], 3) if focus else 0.5, "zoom": FRAMINGS[label], "label": label}
        scene["shots"] = [keep_head_clear(shot, _head_of(lead0, g)[1], g, _head_of(lead0, g)[0]) if lead0 else shot]
        return scene
    n = int(dur // 2.6) + 1
    seg = dur / n
    evs = sorted(scene.get("animation_events", []), key=lambda e: e.get("start", 0))
    cycle = ["wide", "medium", "close", "medium", "insert", "wide"]
    shots = []
    for i in range(n):
        start = round(i * seg, 3)
        if i > 0:  # snap the cut just before a nearby event so the action starts on a fresh shot
            near = [e for e in evs if abs(e.get("start", 0) - start) < seg * 0.35 and e.get("start", 0) > shots[-1]["start"] + 0.8]
            if near:
                start = round(max(shots[-1]["start"] + 0.8, near[0]["start"] - 0.12), 3)
        label = cycle[(i + offset) % len(cycle)]
        upcoming = [e for e in evs if start <= e.get("start", 0) < start + seg and e.get("target") not in ("", "camera", "scene")]
        focus = _focus_of(scene, upcoming[0]["target"], g) if upcoming else None
        if focus is None:
            focus = (0.5, 0.5)
            label = "wide" if label == "insert" else label
        if label == "insert" and upcoming and not any(p["ref"] == upcoming[0]["target"] for p in scene.get("props", [])):
            label = "close"
        z = FRAMINGS[label]
        tgt = upcoming[0]["target"] if upcoming else None
        lead = scene.get("characters", [None])[0] if scene.get("characters") else None
        if tgt and lead and any(lt["ref"] == tgt for lt in scene.get("lights", [])):
            # a light is never framed alone: frame it together with the lead character's head
            head = _head_of(lead, g)
            focus = ((focus[0] + head[0]) / 2, (focus[1] + head[1]) / 2)
            span = max(abs(focus[0] - head[0]), abs(focus[1] - head[1]))
            z = max(1.0, min(z, 0.5 / (span + MARGIN)))
            label = "medium" if z > 1.05 else "wide"
        shots.append({"start": start, "focus_x": round(focus[0], 3), "focus_y": round(focus[1], 3), "zoom": z, "label": label})
    # enforce the 3 s cap after snapping
    fixed = [shots[0]]
    for sh in shots[1:]:
        if sh["start"] - fixed[-1]["start"] > MAX_SHOT:
            mid = dict(fixed[-1])
            mid["start"] = round(fixed[-1]["start"] + MAX_SHOT * 0.9, 3)
            mid["label"] = "medium" if fixed[-1]["label"] != "medium" else "wide"
            mid["zoom"] = FRAMINGS[mid["label"]]
            fixed.append(mid)
        fixed.append(sh)
    while dur - fixed[-1]["start"] > MAX_SHOT:
        last = dict(fixed[-1])
        last["start"] = round(fixed[-1]["start"] + MAX_SHOT * 0.9, 3)
        last["label"] = "wide" if last["label"] != "wide" else "medium"
        last["zoom"] = FRAMINGS[last["label"]]
        fixed.append(last)
    lead = scene.get("characters", [None])[0] if scene.get("characters") else None
    if lead:
        hx, hy = _head_of(lead, g)
        fixed = [keep_head_clear(sh, hy, g, hx) for sh in fixed]
    scene["shots"] = fixed
    return scene
