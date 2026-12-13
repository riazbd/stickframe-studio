"""Check every scene's layout before its frames are drawn, and repair what can be repaired.

2026-12-13, the owner: "Will you fix these issues again and again for every video, video by video forever?" Until
now a fault (a person standing in the air, a woman beside her chair, a campfire on a bedroom floor) was found only
after the video was made, by the visual judge or by eye. This check measures the scene the way it will be drawn
(the animation runtime, after the scene is fitted to its painted floor) and looks for those faults by number:

  person_in_air    a standing person's feet above the painted floor's far edge (the horizon)
  person_cut_off   feet below the bottom of the frame
  off_the_seat     a seated person whose chair is not under them, or who has no chair
  thing_in_air     a thing that stands on the floor drawn above the floor
  wrong_place      a campfire or a tree in a room, a bed or a TV outdoors

Each fault has a repair; the scene is repaired and checked again, and whatever is left is reported with the render.
"""
from __future__ import annotations

import copy

CODES = ("person_in_air", "person_cut_off", "off_the_seat", "thing_in_air", "wrong_place")
SEAT_DX = 0.05      # a chair's centre at most this far from the sitter, as a fraction of the frame width
SEAT_DY = 0.015     # and its feet line at most this far from the sitter's, as a fraction of the frame height
AIR_SLACK = 0.005   # feet this far above the horizon still count as on the floor (rounding)
SAMPLES = (0.05, 0.5, 0.95)


def _runtime(scene: dict, style, fmt: str, w: int, h: int):
    from ..animation.scene_runtime import SceneRuntime
    return SceneRuntime(scene, style, fmt, w, h, 24, 0.0)


def _floor_things() -> set[str]:
    """Props that stand on the floor: not symbols over a head, not things hung on a wall."""
    from ..assets.prop_geometry import PROPS
    from ..storyboard.builder import WALL_BOARDS, WALL_PROPS
    from ..styles.cartoon.staging import SYMBOLS
    return set(PROPS) - set(SYMBOLS) - set(WALL_PROPS) - set(WALL_BOARDS) - AIRBORNE


AIRBORNE = {"eye", "arrow", "footprints", "window", "door", "balloon", "paper_plane", "rocket", "shadow_figure"}


def _seats() -> tuple[str, ...]:
    from ..styles.cartoon.staging import SEAT_PROPS
    return SEAT_PROPS


def _wrong_place(scene: dict) -> list[str]:
    from ..storyboard.builder import GARAGE_KEEPS, HOUSE_ONLY, INDOOR_TEMPLATES, OUTSIDE_ONLY
    tmpl = str((scene.get("background") or {}).get("template") or "")
    if not tmpl:
        return []
    wrong = (OUTSIDE_ONLY - (GARAGE_KEEPS if tmpl == "parking" else set())) if tmpl in INDOOR_TEMPLATES else HOUSE_ONLY
    return [q.get("ref") for q in scene.get("props") or [] if q.get("prop_id") in wrong and not q.get("held_by")]


def check(scene: dict, style, fmt: str, w: int, h: int) -> list[dict]:
    """The faults in one scene, each {"code", "ref", "message"}."""
    sid = scene.get("scene_id", "?")
    out: list[dict] = []

    def add(code: str, ref, msg: str) -> None:
        if not any(i["code"] == code and i["ref"] == ref for i in out):
            out.append({"code": code, "ref": ref, "message": f"{sid}: {msg}"})

    for ref in _wrong_place(scene):
        add("wrong_place", ref, f"{ref} does not belong in a {(scene.get('background') or {}).get('template')}")
    specs = {c.get("ref"): c for c in scene.get("characters") or []}
    pspecs = {q.get("ref"): q for q in scene.get("props") or []}
    floor_things, seats = _floor_things(), _seats()
    moving = {e.get("target") for e in scene.get("animation_events") or []
              if e.get("action") not in ("prop_reveal", "prop_hide", "prop_state", "prop_shake", "light_on", "light_off")}
    rt = _runtime(scene, style, fmt, w, h)
    sitters = {r for r, c in specs.items() if c.get("pose") == "sit" and not c.get("in_vehicle") and c.get("visible", True)}
    dur = float(scene.get("duration", 1.0) or 1.0)
    for k in SAMPLES:
        fs = rt.frame(k * dur)
        horizon = rt.horizon * h
        props = {p.ref: p for p in fs.props}
        for c in fs.characters:
            spec = specs.get(c.ref) or {}
            if c.opacity < 0.5 or spec.get("in_vehicle") or spec.get("pose") == "lying" or not c.grounded:
                continue
            if c.y < horizon - AIR_SLACK * h:
                add("person_in_air", c.ref, f"{c.ref}'s feet are above the floor ({c.y / h:.2f} of the frame, floor from {rt.horizon:.2f})")
            if c.y > h * 0.995:
                add("person_cut_off", c.ref, f"{c.ref}'s feet are below the frame")
        for p in fs.props:
            spec = pspecs.get(p.ref) or {}
            if p.opacity < 0.5 or p.held_by or spec.get("held_by") or p.layer != "main" or p.prop_id not in floor_things \
                    or p.ref in moving:
                continue
            if p.y < horizon - AIR_SLACK * h:
                add("thing_in_air", p.ref, f"the {p.prop_id} stands above the floor")
        if k != 0.5:
            continue  # a sitter is checked mid-scene: someone may sit down or stand up at the ends
        for c in fs.characters:
            if c.ref not in sitters or c.opacity < 0.5:
                continue
            near = [p for p in props.values() if p.prop_id in seats and not p.held_by and p.opacity >= 0.5]
            if not near:
                add("off_the_seat", c.ref, f"{c.ref} sits with no chair")
                continue
            p = min(near, key=lambda p: abs(p.x - c.x))
            if abs(p.x - c.x) > SEAT_DX * w or abs(p.y - c.y) > SEAT_DY * h:
                add("off_the_seat", c.ref, f"{c.ref}'s {p.prop_id} is not under them "
                    f"({abs(p.x - c.x) / w:.2f} across, {abs(p.y - c.y) / h:.2f} down)")
    return out


def _repair(scene: dict, issues: list[dict], fmt: str) -> list[str]:
    from ..storyboard.builder import indoor_things_inside
    from ..styles.cartoon.staging import stage_sitting
    done: list[str] = []
    codes = {i["code"] for i in issues}
    refs = {(i["code"], i["ref"]) for i in issues}
    if "wrong_place" in codes:
        indoor_things_inside([scene])
        done.append("wrong_place")
    for c in scene.get("characters") or []:
        if (("person_in_air", c.get("ref")) in refs or ("person_cut_off", c.get("ref")) in refs) \
                and isinstance(c.get("y"), (int, float)):
            c["y"] = None  # back onto the scene's feet line, which the floor fitting puts on the painted floor
            c.pop("depth", None)
            done.append("person_on_floor")
    for q in scene.get("props") or []:
        if ("thing_in_air", q.get("ref")) in refs:
            q["y"] = None
            done.append("thing_on_floor")
    if "off_the_seat" in codes:
        stage_sitting(scene, fmt)
        done.append("seat_under_sitter")
    return done


def repair(scene: dict, style, fmt: str, w: int, h: int, rounds: int = 2) -> tuple[dict, list[str], list[dict]]:
    """(scene, repairs made, faults left). The scene is a repaired copy when anything was repaired."""
    try:
        issues = check(scene, style, fmt, w, h)
    except Exception as e:  # noqa: BLE001 - a check that cannot run never stops a render
        return scene, [], [{"code": "unchecked", "ref": None, "message": f"{scene.get('scene_id')}: {type(e).__name__}: {e}"[:200]}]
    made: list[str] = []
    sc = scene
    for _ in range(rounds):
        if not issues:
            break
        sc = copy.deepcopy(sc)
        did = _repair(sc, issues, fmt)
        if not did:
            break
        made += did
        issues = check(sc, style, fmt, w, h)
    return sc, made, issues
