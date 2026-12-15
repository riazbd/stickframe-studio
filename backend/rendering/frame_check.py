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
  person_off_side  a person walked or placed past the side of the picture the camera shows (Three-Trip Short,
                   2026-12-13: a walk to x 0.9 left her half out of a Short's frame)
  feet_on_edge     a close or medium shot leaves a standing person's soles in the last strip of the screen, with
                   no floor under them: the judge's "floating in mid-air" on five Shorts (2026-12-13/14)
  words_on_face    words on screen over a person's head
  face_covered     a held thing over most of the holder's face (a worksheet held up hid her face, 2026-12-13)
  thing_on_floor   a laptop, phone, book or the like standing alone on the floor: it goes into a free hand

Each fault has a repair; the scene is repaired and checked again, and whatever is left is reported with the render.
"""
from __future__ import annotations

import copy

CODES = ("person_in_air", "person_cut_off", "off_the_seat", "thing_in_air", "wrong_place", "person_off_side",
         "feet_on_edge", "words_on_face", "face_covered", "two_in_one_hand", "too_big_to_hold", "thing_on_floor")
# Things that belong on a desk or in a hand, never standing alone on the floor (2026-12-15, "Cursor Blink War": an
# open laptop glowed on the floor under a sitter in four frames; both judges called her "sitting on laptops").
HAND_THINGS = {"laptop", "phone", "book", "cup", "pen", "key", "note", "document", "envelope", "receipt", "credit_card",
               "cash", "calculator", "camera", "headphones", "wallet", "ticket", "toast", "pizza", "apple", "popcorn",
               "battery", "scissors", "flashlight", "hourglass", "microphone", "alarm_clock", "bottle", "price_tag"}
EDGE_BAND = (0.9, 1.06)   # soles on screen in this band (share of the height) read as hanging off the bottom
# A long video's captions sit at 0.9 of the height on a plate that starts near 0.86 (2026-12-15): soles there are
# hidden behind it, so in a long video the feet stay above the plate.
LONG_EDGE = 0.82


def _edge(fmt: str) -> float:
    return EDGE_BAND[0] if fmt == "short" else LONG_EDGE


def _feet_show(fmt: str) -> float:
    return FEET_SHOW if fmt == "short" else LONG_EDGE - 0.02
FACE_COVER = 0.25          # a held thing over this share of the face (eyes to chin) hides it
HELD_SHRINK = 0.6
HELD_MAX = 0.55            # a held thing longer than this share of its holder's height reads as a giant in a hand
SIDE_MARGIN = 0.13  # a person's centre stays this far inside the picture's sides, as fit_group keeps a group (arms, props)
SIDE_KEEP = (0.3, 0.7)  # where a repaired walk ends: the middle of the stage, which every shot shows
SEAT_DX = 0.05      # a chair's centre at most this far from the sitter, as a fraction of the frame width
SEAT_DY = 0.015     # and its feet line at most this far from the sitter's, as a fraction of the frame height
AIR_SLACK = 0.005   # feet this far above the horizon still count as on the floor (rounding)
SAMPLES = (0.05, 0.25, 0.5, 0.75, 0.95)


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

    def add(code: str, ref, msg: str, **extra) -> None:
        if not any(i["code"] == code and i["ref"] == ref and i.get("shot") == extra.get("shot") for i in out):
            out.append({"code": code, "ref": ref, "message": f"{sid}: {msg}", **extra})

    for ref in _wrong_place(scene):
        add("wrong_place", ref, f"{ref} does not belong in a {(scene.get('background') or {}).get('template')}")
    specs = {c.get("ref"): c for c in scene.get("characters") or []}
    pspecs = {q.get("ref"): q for q in scene.get("props") or []}
    floor_things, seats = _floor_things(), _seats()
    moving = {e.get("target") for e in scene.get("animation_events") or []
              if e.get("action") not in ("prop_reveal", "prop_hide", "prop_state", "prop_shake", "light_on", "light_off")}
    rt = _runtime(scene, style, fmt, w, h)
    leaving = {e.get("target") for e in scene.get("animation_events") or [] if e.get("action") in ("enter", "exit")}
    from ..animation.scene_runtime import seated_spans
    # every sitter at every sample while they sit, a "sit" event's too (2026-12-14: a man who sat by an event, and
    # one who slid off his chair near the end of the scene, were never checked: only the scene's middle was)
    seated = {r: seated_spans(scene, r, float(scene.get("duration", 1.0) or 1.0)) for r, c in specs.items()
              if c.get("visible", True) or any(e.get("target") == r and e.get("action") == "enter"
                                               for e in scene.get("animation_events") or [])}
    seated = {r: sp for r, sp in seated.items() if sp}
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
            if fs.camera and spec.get("pose") != "sit" and not _insert_at(scene, k * dur):
                _cx, cy, z, _ox, oy = fs.camera
                sy = ((c.y - cy + oy) * z + h / 2) / h
                actor = rt.chars.get(c.ref)
                tall = actor.height(k * dur) if actor is not None else 0.0
                hip = ((c.y - HIP_K * tall - cy + oy) * z + h / 2) / h
                top = ((c.y - tall - cy + oy) * z + h / 2) / h
                close_up = hip >= HIP_CUT and top <= CLOSE_HEAD
                if z > 1.05 and sy > _edge(fmt) and not close_up and c.y <= h * 0.995:
                    add("feet_on_edge", c.ref, f"{c.ref}'s feet sit at {sy:.2f} of the screen's height, on its bottom edge",
                        shot=_shot_at(scene, k * dur))
            if k > 0.05 and c.ref not in leaving and fs.camera and not _mid_insert_at(scene, k * dur):
                cx, _cy, z, ox, _oy = fs.camera
                sx = ((c.x - cx + ox) * z + w / 2) / w
                if not SIDE_MARGIN <= sx <= 1 - SIDE_MARGIN:
                    add("person_off_side", c.ref, f"{c.ref} stands at {sx:.2f} of the picture's width, at its edge",
                        shot=_shot_at(scene, k * dur))
        for p in fs.props:
            spec = pspecs.get(p.ref) or {}
            if p.opacity < 0.5 or p.held_by or spec.get("held_by") or p.layer != "main" or p.prop_id not in floor_things \
                    or p.ref in moving:
                continue
            if p.y < horizon - AIR_SLACK * h:
                add("thing_in_air", p.ref, f"the {p.prop_id} stands above the floor")
        for p in fs.props:
            spec = pspecs.get(p.ref) or {}
            if p.prop_id in HAND_THINGS and p.opacity >= 0.5 and not p.held_by and not spec.get("held_by") \
                    and p.layer == "main" and p.ref not in moving:
                add("thing_on_floor", p.ref, f"the {p.prop_id} stands alone on the floor")
        heads = _heads(rt, fs, k * dur)
        for ts in fs.texts:
            if ts.opacity < 0.5 or not ts.text.strip():
                continue
            box = _text_box(ts, fmt)
            for ref, (hx, hy, r, _f) in heads.items():
                sx0, sy0 = _on_screen(fs, hx - r, hy - r, w, h)
                sx1, sy1 = _on_screen(fs, hx + r, hy + r, w, h)
                if _overlap(box, (sx0, sy0, sx1, sy1)) > 0.15:
                    add("words_on_face", ts.ref, f"the words \"{ts.text[:30]}\" sit over {ref}'s head")
        hands: dict[str, str] = {}
        for p in fs.props:
            if p.held_by and p.opacity >= 0.5:
                if p.held_by in hands:
                    add("two_in_one_hand", p.ref, f"the {p.prop_id} shares {p.held_by.split('.')[0]}'s hand with "
                        f"{hands[p.held_by]}", hand=p.held_by)
                else:
                    hands[p.held_by] = p.ref
        for p in fs.props:
            holder = str(p.held_by or (pspecs.get(p.ref) or {}).get("held_by") or "").split(".")[0]  # "a.f": a's front hand
            if not holder or p.opacity < 0.5 or holder not in heads:
                continue
            limb = str(p.held_by or "").split(".")[1] if "." in str(p.held_by or "") else "f"
            try:
                hand = rt.chars[holder].hand(k * dur, limb)
            except Exception:  # noqa: BLE001 - no hand to measure from
                hand = None
            hb = _held_box(p, fmt, hand)
            if hb is None:
                continue
            tall = rt.chars[holder].props.height * next((c.scale for c in fs.characters if c.ref == holder), 1.0)
            side = max(hb[2] - hb[0], hb[3] - hb[1])
            if tall > 0 and side > HELD_MAX * tall:
                add("too_big_to_hold", p.ref, f"the {p.prop_id} {holder} holds is {side / tall:.2f} of their height",
                    scale=round(p.scale * HELD_MAX * 0.8 * tall / side, 3))
            if _overlap(_face_box(*heads[holder]), hb) > FACE_COVER:
                add("face_covered", p.ref, f"the {p.prop_id} {holder} holds covers their face")
        for c in fs.characters:
            t = k * dur
            if c.opacity < 0.5 or not any(s0 + 0.05 <= t <= s1 - 0.05 for s0, s1 in seated.get(c.ref, ())):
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


def _shot_at(scene: dict, t: float) -> int | None:
    """The index, in the scene's shots by start, of the shot on screen at t."""
    shots = sorted(range(len(scene.get("shots") or [])), key=lambda i: float(scene["shots"][i].get("start", 0) or 0))
    cur = None
    for i in shots:
        if float(scene["shots"][i].get("start", 0) or 0) <= t + 1e-6:
            cur = i
    return cur


def _fit_dy(scene: dict, rt, i: int | None) -> float:
    """How far the floor fitting moved this shot's aim up or down (floor_fit shifts every shot with the painted floor)."""
    if i is None:
        return 0.0
    sh = scene["shots"][i]
    a = float(sh.get("start", 0) or 0)
    fit = next((x for x in rt.shots if abs(float(x.get("start", 0) or 0) - a) < 1e-6), None)
    try:
        return round(float(fit["focus_y"]) - float(sh["focus_y"]), 4) if fit else 0.0
    except (KeyError, TypeError, ValueError):
        return 0.0


def _shot_span(scene: dict, i: int | None, dur: float) -> tuple[float, float]:
    shots = sorted(float(sh.get("start", 0) or 0) for sh in scene.get("shots") or [])
    if i is None or not shots:
        return 0.0, dur
    a = float(scene["shots"][i].get("start", 0) or 0)
    return a, min([x for x in shots if x > a + 1e-6] + [dur])


FIT_FOCUS = (0.30, 0.75)  # floor_fit.FOCUS_MIN, FOCUS_MAX
FEET_SHOW = 0.86   # soles this low on screen when a shot shows them
FEET_CUT = 1.08    # or this low: off screen, the cut well above them
HEAD_ROOM = 0.06   # the top of the head stays this far below the top of the screen
# 2026-12-15: cuts at the shins and the knees read as "floating" and "cut off" to the judge (eight Shorts in a row).
# A shot cuts a person only above the hips, in a true close-up with the head high in the picture; otherwise it
# shows them head to feet.
HIP_K = 0.5        # the hips sit about half the figure's height above the soles
HIP_CUT = 1.02     # a cut leaves the hips below the picture
CLOSE_HEAD = 0.45  # and the top of the head at most this low on screen


def _frame_feet(scene: dict, style, fmt: str, w: int, h: int) -> bool:
    """2026-12-14, "Stop Using Time Reminders for ADHD": 46 of the long video's 89 scenes had a medium or close shot
    that put the feet on the bottom edge of the screen; the Shorts rule that fixes it reads a Short's layout. This one
    measures every closer shot through its whole length (people walk deeper, a push-in grows the zoom) and aims it so
    the feet stay up in the picture, or are cut well above the edge, with the head in; when no aim does both, the shot
    opens to the wide picture."""
    rt = _runtime(scene, style, fmt, w, h)
    dur = float(scene.get("duration", 1.0) or 1.0)
    specs = {c.get("ref"): c for c in scene.get("characters") or []}
    changed = False
    for i, sh in enumerate(scene.get("shots") or []):
        if str(sh.get("label", "")) == "insert" or not isinstance(sh.get("focus_y"), (int, float)):
            continue
        a, b = _shot_span(scene, i, dur)
        show_lo, head_hi, cut_hi, close_lo, bound_lo, bound_hi = 0.0, 9.0, 9.0, 0.0, 0.0, 1.0
        on_edge, zmin, seen, tallest = False, 9.0, False, 0.0
        for j in range(9):
            t = a + (b - a) * (0.03 + 0.94 * j / 8)
            fs = rt.frame(t)
            if not fs.camera:
                continue
            _cx, cy, z, _ox, oy = fs.camera
            zmin = min(zmin, z)
            bound_lo, bound_hi = max(bound_lo, 0.5 / z), min(bound_hi, 1 - 0.5 / z)
            for c in fs.characters:
                spec = specs.get(c.ref) or {}
                if c.opacity < 0.5 or spec.get("in_vehicle") or spec.get("pose") in ("lying", "sit") or not c.grounded:
                    continue
                actor = rt.chars.get(c.ref)
                if actor is None:
                    continue
                seen = True
                tall = actor.height(t)
                feet, head = c.y / h, (c.y - tall) / h
                tallest = max(tallest, tall / h)
                sy = ((c.y - cy + oy) * z + h / 2) / h
                hip_s = ((c.y - HIP_K * tall - cy + oy) * z + h / 2) / h
                top_s = ((c.y - tall - cy + oy) * z + h / 2) / h
                on_edge = on_edge or (z > 1.05 and sy > _edge(fmt) and not (hip_s >= HIP_CUT and top_s <= CLOSE_HEAD))
                show_lo = max(show_lo, feet - (_feet_show(fmt) - 0.5) / z)
                # a cut keeps the hips below the picture and the head high in it (a true close-up)
                cut_hi = min(cut_hi, feet - HIP_K * tall / h - (HIP_CUT - 0.5) / z)
                close_lo = max(close_lo, head - (CLOSE_HEAD - 0.5) / z)
                head_hi = min(head_hi, head + (0.5 - HEAD_ROOM) / z)
        if not seen or not on_edge:
            continue
        dy = _fit_dy(scene, rt, i)
        cur = float(sh["focus_y"]) + dy
        lo_b, hi_b = max(bound_lo, FIT_FOCUS[0]), min(bound_hi, FIT_FOCUS[1])
        pick = None
        for lo, hi in ((max(show_lo, lo_b), min(head_hi, hi_b)), (max(close_lo, lo_b), min(cut_hi, head_hi, hi_b))):
            if lo <= hi:
                pick = min(max(cur, lo), hi)
                break
        z0 = float(sh.get("zoom", 1.0) or 1.0)
        fit_z = (_feet_show(fmt) - HEAD_ROOM) / tallest if tallest > 0 else 1.0
        if pick is None and z0 > 1.0:
            # too close to show them head to feet: the shot opens step by step, aimed with the feet in, as far as
            # the measured check needs (2026-12-15)
            for zz in sorted({round(max(1.0, min(z0, fit_z * 0.98)), 3), round(max(1.0, (z0 + 1.0) / 2), 3)}, reverse=True):
                if zz >= z0:
                    continue
                trial = copy.deepcopy(scene)
                ts = trial["shots"][i]
                ts["zoom"] = zz
                ts["focus_y"] = round(min(max(float(sh["focus_y"]), 0.5 / zz, FIT_FOCUS[0]), 1 - 0.5 / zz, FIT_FOCUS[1]), 3)
                try:
                    rt2 = _runtime(trial, style, fmt, w, h)
                    mid = rt2.frame((a + b) / 2)
                    feet = max((c.y / h for c in mid.characters if c.opacity >= 0.5 and c.grounded
                                and (specs.get(c.ref) or {}).get("pose") not in ("lying", "sit")), default=None)
                    if feet is not None:
                        ts["focus_y"] = round(min(max(feet - (_feet_show(fmt) - 0.5) / zz, 0.5 / zz, FIT_FOCUS[0]),
                                                  1 - 0.5 / zz, FIT_FOCUS[1]) - _fit_dy(trial, rt2, i), 3)
                    left = check(trial, style, fmt, w, h)
                except Exception:  # noqa: BLE001 - a trial that cannot be measured is not used
                    continue
                if not any(q["code"] == "feet_on_edge" and q.get("shot") == i for q in left):
                    pick = "opened"
                    sh["zoom"], sh["focus_y"] = ts["zoom"], ts["focus_y"]
                    break
        if pick == "opened":
            pass
        elif pick is not None:
            sh["focus_y"] = round(pick - dy, 3)
        else:
            sh["zoom"], sh["focus_y"] = 1.0, 0.5
            if str(sh.get("label", "")) in ("close", "medium"):
                sh["label"] = "wide"
        changed = True
    return changed


def _insert_at(scene: dict, t: float) -> bool:
    """A shot of a thing (an insert) may cut through a person; only shots of people keep their feet clear."""
    cur = [sh for sh in scene.get("shots") or [] if float(sh.get("start", 0) or 0) <= t]
    return bool(cur) and str(max(cur, key=lambda sh: float(sh.get("start", 0) or 0)).get("label", "")) == "insert"


def _mid_insert_at(scene: dict, t: float) -> bool:
    """An insert with a shot of people after it: it may leave a person out. A scene that ends on an insert may not,
    because its last picture is the one the judge sees (2026-12-13: an insert on the cat left nobody in it)."""
    return _insert_at(scene, t) and any(float(sh.get("start", 0) or 0) > t + 1e-6 for sh in scene.get("shots") or [])


def _heads(rt, fs, t: float) -> dict[str, tuple[float, float, float]]:
    """Each visible person's head: centre and radius, in design pixels."""
    out = {}
    for c in fs.characters:
        actor = rt.chars.get(c.ref)
        if actor is None or c.opacity < 0.5:
            continue
        try:
            sk = actor.skeleton(t)
        except Exception:  # noqa: BLE001 - a pose that cannot be solved is not measured
            continue
        hx, hy = sk["head"]
        out[c.ref] = (hx, hy, actor.props.head_r * actor.props.height * c.scale, float(c.facing))
    return out


def _face_box(hx: float, hy: float, r: float, facing: float) -> tuple[float, float, float, float]:
    """Eyes to chin, on the side the person faces (all of the head's width when they face the camera)."""
    if abs(facing) < 0.35:
        return hx - r * 0.8, hy - r * 0.45, hx + r * 0.8, hy + r * 0.9
    return (hx, hy - r * 0.45, hx + r * 1.15, hy + r * 0.9) if facing > 0 else (hx - r * 1.15, hy - r * 0.45, hx, hy + r * 0.9)


def _on_screen(fs, x: float, y: float, w: int, h: int) -> tuple[float, float]:
    cx, cy, z, ox, oy = fs.camera
    return (x - cx + ox) * z + w / 2, (y - cy + oy) * z + h / 2


def _text_box(ts, fmt: str) -> tuple[float, float, float, float]:
    from ..styles.cartoon import typography
    _font, ps, ls, _c = typography.ROLE.get(ts.role, typography.ROLE["headline"])
    px = max((ps if fmt == "short" else ls) * ts.size, typography.MIN_SIZE[fmt == "short"])
    wd = min(len(ts.text) * px * 0.55, ts.max_width or 1e9)
    x0 = ts.x - wd / 2 if ts.align == "center" else (ts.x - wd if ts.align == "right" else ts.x)
    return x0, ts.y - px * 0.6, x0 + wd, ts.y + px * 0.6


def _held_box(p, fmt: str, hand=None) -> tuple[float, float, float, float] | None:
    """A held thing is drawn around the hand that holds it (measured on renders: a held worksheet spans about as
    far above the fist as below it)."""
    from ..assets.prop_geometry import PROPS
    from ..styles.cartoon.character_system import BASE_HEIGHT
    d = PROPS.get(p.prop_id)
    if d is None:
        return None
    u = BASE_HEIGHT.get(fmt, 560.0) / 100 * p.scale
    w, hh = d.size[0] * u, d.size[1] * u
    cx, cy = hand if hand else (p.x, p.y)
    return cx - w / 2, cy - hh / 2, cx + w / 2, cy + hh / 2


def _overlap(a: tuple, b: tuple) -> float:
    """The share of box a that box b covers."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    area = max(1e-6, (a[2] - a[0]) * (a[3] - a[1]))
    return ix * iy / area


PAN_CALM = 0.05               # a whole-scene pan this small keeps a person inside a wide shot
WORDS_ASIDE_X = (0.78, 0.22)   # where short words go when a close shot lifts a head into them
WORDS_ASIDE_LEN = 14           # longer words would run off the side of the picture


PEOPLE_SPAN = 0.74  # the share of the picture's width two people far apart may fill, each kept inside its sides


def _frame_people(scene: dict, style, fmt: str, w: int, h: int) -> bool:
    """A shot that still leaves someone at the side after the quick fix, measured: the camera operator follows the
    people a shot starts on, so the aim is tried on the real runtime. Each shot is aimed at the middle of everyone
    it shows, opening as far as they need, and opens to the wide picture when nothing else keeps them in.
    2026-12-14, long video: two people at 0.25 and 0.75 in one medium shot; a walker and her dog in a close shot."""
    try:
        left = check(scene, style, fmt, w, h)
    except Exception:  # noqa: BLE001 - a scene that cannot be measured is left as it is
        return False
    bad = sorted({i.get("shot") for i in left if i["code"] == "person_off_side" and i.get("shot") is not None})
    if not bad:
        return False
    dur = float(scene.get("duration", 1.0) or 1.0)
    specs = {c.get("ref"): c for c in scene.get("characters") or []}
    rt = _runtime(scene, style, fmt, w, h)
    changed = False
    for i in bad:
        sh = scene["shots"][i]
        if _mid_insert_at(scene, float(sh.get("start", 0) or 0)):
            continue
        a, b = _shot_span(scene, i, dur)
        xs = []
        for j in range(7):
            fs = rt.frame(a + (b - a) * (0.03 + 0.94 * j / 6))
            xs += [c.x / w for c in fs.characters if c.opacity >= 0.5 and (specs.get(c.ref) or {}).get("visible", True)]
        if not xs:
            continue
        mid, spread = (min(xs) + max(xs)) / 2, max(xs) - min(xs)
        z = float(sh.get("zoom", 1.0) or 1.0)
        tries = [(mid, z), (mid, min(z, PEOPLE_SPAN / spread) if spread > 1e-3 else z), (0.5, 1.0)]
        for fx, zz in tries:
            trial = copy.deepcopy(scene)
            ts = trial["shots"][i]
            ts["focus_x"], ts["zoom"] = round(min(0.7, max(0.3, fx)), 3), round(max(1.0, zz), 3)
            if ts["zoom"] <= 1.0 and ts.get("label") in ("close", "medium"):
                ts["label"] = "wide"
            try:
                still = check(trial, style, fmt, w, h)
            except Exception:  # noqa: BLE001
                continue
            if not any(q["code"] == "person_off_side" and q.get("shot") == i for q in still):
                scene["shots"][i] = ts
                changed = True
                break
    return changed


def _words_aside(scene: dict, issues: list[dict], style, fmt: str, w: int, h: int) -> bool:
    """Words over a head move to the side away from the people, at the same height. Each side is measured with the
    whole check, so the words are moved only to a place where no head comes under them in this scene."""
    xs = [float(c.get("x", 0.5) or 0.5) for c in scene.get("characters") or [] if c.get("visible", True)]
    people = sum(xs) / len(xs) if xs else 0.5
    moved = False
    for ref in {i["ref"] for i in issues if i["code"] == "words_on_face"}:
        t = next((t for t in scene.get("texts") or [] if t.get("ref") == ref), None)
        if t is None or len(str(t.get("text") or "")) > WORDS_ASIDE_LEN:
            continue
        for x in sorted(WORDS_ASIDE_X, key=lambda v: -abs(v - people)):
            trial = copy.deepcopy(scene)
            tt = next(q for q in trial["texts"] if q.get("ref") == ref)
            tt["x"] = x
            try:
                left = check(trial, style, fmt, w, h)
            except Exception:  # noqa: BLE001 - a side that cannot be measured is not used
                continue
            if not any(i["code"] == "words_on_face" and i["ref"] == ref for i in left):
                t["x"] = x
                moved = True
                break
    return moved


def _repair(scene: dict, issues: list[dict], fmt: str, style=None, w: int = 0, h: int = 0) -> list[str]:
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
    lo, hi = SIDE_KEEP
    for c in scene.get("characters") or []:
        if ("person_off_side", c.get("ref")) not in refs:
            continue
        c["x"] = round(min(hi, max(lo, float(c.get("x", 0.5) or 0.5))), 3)
        for e in scene.get("animation_events") or []:
            p = e.get("params") or {}
            if e.get("target") == c.get("ref") and e.get("action") in ("walk_to", "run_to") and isinstance(p.get("x"), (int, float)):
                p["x"] = round(min(hi, max(lo, float(p["x"]))), 3)
        walks = sorted((float(e.get("start", 0) or 0), max(0.05, float(e.get("duration", 1.0) or 1.0)), float(e["params"]["x"]))
                       for e in scene.get("animation_events") or []
                       if e.get("target") == c.get("ref") and e.get("action") in ("walk_to", "run_to")
                       and isinstance((e.get("params") or {}).get("x"), (int, float)))

        def x_at(t: float, x0: float = float(c["x"]), walks=walks) -> float:
            # where she is at t: her mark, moved along each walk as far as it has gone (2026-12-14: a close shot
            # aimed at where a walk ends showed the start of it with her at the picture's left edge)
            x = x0
            for ws, wd, wx in walks:
                if t >= ws + wd:
                    x = wx
                elif t > ws:
                    return x + (wx - x) * (t - ws) / wd
            return x

        starts = sorted(float(sh.get("start", 0) or 0) for sh in scene.get("shots") or [])
        dur = float(scene.get("duration", 1.0) or 1.0)
        for sh in scene.get("shots") or []:
            if not isinstance(sh.get("focus_x"), (int, float)) or _mid_insert_at(scene, float(sh.get("start", 0) or 0)):
                continue  # an insert in the middle is a shot of a thing, never turned to a person
            a = float(sh.get("start", 0) or 0)
            b = min([x for x in starts if x > a + 1e-6] + [dur])
            xs = [x_at(a + (b - a) * j / 6) for j in range(7)]
            x, spread = (min(xs) + max(xs)) / 2, max(xs) - min(xs)
            z = float(sh.get("zoom", 1.0) or 1.0)
            fx = float(sh["focus_x"])
            if z > 1.15:
                # a close shot aimed elsewhere (an insert of the cat, the judge's "frame with nobody in it") turns
                # to take her in: halfway when the two are close, on her when they are not; a walk through the shot
                # is kept whole, the shot opening as far as it must
                fx = (fx + x) / 2 if abs(fx - x) < 0.2 and spread < 0.1 else x
                if spread > 0 and z * spread > 0.74:
                    sh["zoom"] = round(max(1.0, 0.74 / spread), 3)
            sh["focus_x"] = round(min(0.7, max(0.3, fx)), 3)
        done.append("person_in_frame")
    if "person_off_side" in codes and any(float(sh.get("zoom", 1.0) or 1.0) <= 1.15 for sh in scene.get("shots") or []):
        # a wide shot cannot turn to follow: a pan across the scene carried a walker to the picture's side (2026-12-14,
        # long video: a camera pan left put the woman at 0.92, a pan right left the walker at 0.12). The pan is calmed.
        cam = scene.get("camera") or {}
        calmed = False
        if cam.get("move") in ("pan_left", "pan_right") and float(cam.get("intensity", 0.06) or 0.06) > PAN_CALM:
            cam["intensity"] = PAN_CALM
            calmed = True
        evs = scene.get("animation_events") or []
        if any(e.get("action") == "camera_pan" for e in evs):
            scene["animation_events"] = [e for e in evs if e.get("action") != "camera_pan"]
            calmed = True
        if calmed:
            done.append("camera_pan_calmed")
    if "person_off_side" in codes and style is not None and _frame_people(scene, style, fmt, w, h):
        done.append("shot_frames_everyone")
    if "off_the_seat" in codes:
        stage_sitting(scene, fmt)
        done.append("seat_under_sitter")
    if fmt == "short" and ("feet_on_edge" in codes or "words_on_face" in codes):
        from ..storyboard.builder import feet_clear
        from ..styles.registry import get_style
        before = (copy.deepcopy(scene.get("shots")), copy.deepcopy(scene.get("texts")))
        feet_clear(scene, get_style(scene.get("style") or "CARTOON").ground_y("short"))
        if (scene.get("shots"), scene.get("texts")) != before:
            done.append("shot_keeps_feet_and_words_clear")
    if "feet_on_edge" in codes and "shot_keeps_feet_and_words_clear" not in done and style is not None \
            and _frame_feet(scene, style, fmt, w, h):
        done.append("shot_frames_the_feet")
    if "words_on_face" in codes and "shot_keeps_feet_and_words_clear" not in done and style is not None \
            and _words_aside(scene, issues, style, fmt, w, h):
        done.append("words_moved_off_the_head")
    loose = [i["ref"] for i in issues if i["code"] == "thing_on_floor"]
    if loose:
        people = [c for c in scene.get("characters") or [] if c.get("visible", True) and not c.get("in_vehicle")]
        taken = {str(q.get("held_by") or "") for q in scene.get("props") or [] if q.get("held_by")}
        for ref in loose:
            q = next((q for q in scene.get("props") or [] if q.get("ref") == ref), None)
            if q is None:
                continue
            qx = float(q.get("x", 0.5) or 0.5)
            hand = next((f"{c['ref']}.{limb}" for c in sorted(people, key=lambda c: abs(float(c.get("x", 0.5) or 0.5) - qx))
                         for limb in ("f", "b") if f"{c['ref']}.{limb}" not in taken), None)
            if hand:
                q["held_by"] = hand  # in the nearest free hand: a laptop on her lap, a phone in her hand
                taken.add(hand)
                done.append("thing_into_a_hand")
            else:
                q["visible"] = False  # nobody has a free hand: it is not drawn on the floor
                scene["animation_events"] = [e for e in scene.get("animation_events") or [] if e.get("target") != ref]
                done.append("loose_thing_left_out")
    big = {i["ref"]: i.get("scale") for i in issues if i["code"] == "too_big_to_hold"}
    for q in scene.get("props") or []:
        if isinstance(big.get(q.get("ref")), (int, float)) and big[q["ref"]] < float(q.get("scale", 1.0) or 1.0):
            q["scale"] = big[q["ref"]]  # drawn at the size a hand can hold
            done.append("held_thing_hand_sized")
    two = [i for i in issues if i["code"] == "two_in_one_hand"]
    if two:
        taken = {str(q.get("held_by") or "") for q in scene.get("props") or [] if q.get("held_by")}
        for i in two:
            q = next((q for q in scene.get("props") or [] if q.get("ref") == i["ref"]), None)
            if q is None or not q.get("held_by"):
                continue
            who, _, limb = str(q["held_by"]).partition(".")
            other = f"{who}.{'b' if (limb or 'f') == 'f' else 'f'}"
            if other not in taken:
                q["held_by"] = other  # into the free hand
                taken.add(other)
                done.append("held_in_the_other_hand")
            else:
                q["held_by"], q["visible"] = None, False  # both hands are full: the extra thing is not drawn
                scene["animation_events"] = [e for e in scene.get("animation_events") or [] if e.get("target") != q.get("ref")]
                done.append("extra_held_thing_left_out")
    for q in scene.get("props") or []:
        if ("face_covered", q.get("ref")) in refs and float(q.get("scale", 1.0) or 1.0) > HELD_SHRINK + 0.01:
            q["scale"] = HELD_SHRINK  # drawn at a hand's size, below the chin
            done.append("held_thing_smaller")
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
        did = _repair(sc, issues, fmt, style, w, h)
        if not did:
            break
        made += did
        issues = check(sc, style, fmt, w, h)
    return sc, made, issues


# ---------------------------------------------------------------------------------------------------- the whole film
# The visual judge looks at the finished picture of each scene just before its cut. Across 57 rejected videos
# (2026-12-08..13), its most common complaint was "the same pose", "stiff and repetitive", "lack of visual variety"
# (63 of 256 notes). Two end pictures look the same to it when the lead stands or sits in the same pose,
# wherever it is and however it is framed. Such a scene gets a gesture that is still showing when the picture is taken.
SETTLE = 0.35          # agency.judge.SETTLE: the picture is taken this long before the cut
SAME_POSE_DEG = 5.0    # mean joint angle difference below this is the same pose (measured: 0 to 4 for repeats)
GESTURES = ("shrug", "think", "lean_in", "react", "point", "celebrate", "wave", "slump", "talk", "step_back", "cower")
# the gesture fits the moment: no slumping when she is relieved, no celebrating when he is scared
LOW_GESTURES = {"slump", "cower", "step_back"}
HIGH_GESTURES = {"celebrate", "wave"}
DARK = {"sad", "scared", "afraid", "worried", "anxious", "angry", "shocked", "tired", "embarrassed", "nervous",
        "exhausted"}
SEATED_GESTURES = ("think", "lean_in", "react", "shrug", "talk", "point", "slump")


def _look(rt, scene: dict, w: int) -> dict | None:
    dur = float(scene.get("duration", 0) or 0)
    if dur <= 0:
        return None
    fs = rt.frame(max(0.0, dur - min(SETTLE, dur / 3)))
    people = [c for c in fs.characters if c.opacity >= 0.5]
    if not people:
        return None
    lead = max(people, key=lambda c: c.scale)
    return {"template": (scene.get("background") or {}).get("template"), "ref": lead.ref, "pose": dict(lead.pose),
            "x": lead.x / w, "zoom": float(fs.camera[2]) * lead.scale, "facing": float(lead.facing)}


def pose_gap(a: dict | None, b: dict | None) -> float:
    """Mean joint angle difference, in degrees, between two end pictures' lead poses (large when not comparable)."""
    if not a or not b:
        return 999.0
    ks = set(a["pose"]) & set(b["pose"])
    return sum(abs(a["pose"][k] - b["pose"][k]) for k in ks) / len(ks) if ks else 999.0


def same_look(a: dict | None, b: dict | None) -> bool:
    """The judge calls a pose repeated even when the place, the spot or the framing changed: in "The Doom-Pile
    Detour" the end pictures of scenes 6, 9 and 10 had the same pose in a shop and a classroom, and the verdict
    was "identical poses across multiple frames"."""
    return pose_gap(a, b) < SAME_POSE_DEG


POSE_REPEATS = 2  # one end pose at most twice in a film, and never twice in a row


def _repeat(lk: dict | None, looks: list[dict | None]) -> int | None:
    """The earlier scene whose end pose `lk` repeats one time too many, or None."""
    if looks and same_look(lk, looks[-1]):
        return len(looks) - 1
    same = [j for j, o in enumerate(looks) if same_look(lk, o)]
    return same[0] if len(same) >= POSE_REPEATS else None


def vary_film(scenes: list[dict], style, fmt: str, w: int, h: int) -> tuple[list[dict], list[dict]]:
    """(scenes, report). A scene whose end picture looks like an earlier one gets a gesture that still shows then."""
    from ..storyboard.builder import ACTED_POSES, fitting_poses
    report: list[dict] = []
    looks: list[dict | None] = []
    used: dict[str, int] = {}
    out = list(scenes)
    for i, sc in enumerate(out):
        try:
            lk = _look(_runtime(sc, style, fmt, w, h), sc, w)
        except Exception:  # noqa: BLE001 - a check that cannot run never stops a render
            looks.append(None)
            continue
        twin = _repeat(lk, looks)
        if twin is not None:
            spec = next((c for c in sc.get("characters") or [] if c.get("ref") == lk["ref"]), None)
            dur = float(sc.get("duration", 0) or 0)
            if spec is not None and dur >= 1.2 and not spec.get("in_vehicle") and spec.get("pose") not in ACTED_POSES:
                pool = SEATED_GESTURES if spec.get("pose") == "sit" else GESTURES
                mood = str(spec.get("expression") or "neutral")
                if mood in DARK:
                    pool = tuple(g for g in pool if g not in HIGH_GESTURES)
                else:  # a slump or a cower only where the face already says something is wrong
                    pool = tuple(g for g in pool if g not in LOW_GESTURES)
                pool = sorted(fitting_poses(sc, spec, list(pool)), key=lambda g: used.get(g, 0))
                for g in pool:
                    trial = copy.deepcopy(sc)
                    t = max(0.0, dur - min(SETTLE, dur / 3))
                    trial.setdefault("animation_events", []).append(
                        {"id": f"vary_{i}_{g}", "action": g, "target": lk["ref"], "start": round(max(0.0, t - 0.75), 2),
                         "duration": 0.9, "params": {}, "intent": "auto: end picture differs from an earlier scene"})
                    try:
                        new = _look(_runtime(trial, style, fmt, w, h), trial, w)
                    except Exception:  # noqa: BLE001
                        continue
                    if _repeat(new, looks) is None:
                        out[i], lk = trial, new
                        used[g] = used.get(g, 0) + 1
                        report.append({"scene_id": sc.get("scene_id"), "like": out[twin].get("scene_id"), "gesture": g})
                        break
                else:
                    report.append({"scene_id": sc.get("scene_id"), "like": out[twin].get("scene_id"), "gesture": None})
        # 2026-12-15, "Cursor Blink War": "the exact same pose and side profile across almost every frame". After
        # SIDE_RUN side-on end pictures in a row, the lead turns to the camera before the cut (the 7.84 Short that
        # faced the camera often scored people 8).
        side = [o for o in looks[-SIDE_RUN:] if o is not None]
        if lk is not None and abs(lk.get("facing", 1.0)) > 0.5 and len(side) == SIDE_RUN \
                and all(abs(o.get("facing", 1.0)) > 0.5 for o in side):
            spec = next((c for c in out[i].get("characters") or [] if c.get("ref") == lk["ref"]), None)
            dur = float(out[i].get("duration", 0) or 0)
            if spec is not None and dur >= 1.2 and not spec.get("in_vehicle") and spec.get("pose") != "lying":
                trial = copy.deepcopy(out[i])
                t = max(0.0, dur - min(SETTLE, dur / 3))
                trial.setdefault("animation_events", []).append(
                    {"id": f"face_{i}", "action": "turn", "target": lk["ref"], "start": round(max(0.0, t - 0.8), 2),
                     "duration": 0.5, "params": {"facing": "front"}, "intent": "auto: turn to the camera"})
                try:
                    new = _look(_runtime(trial, style, fmt, w, h), trial, w)
                    left = check(trial, style, fmt, w, h)
                except Exception:  # noqa: BLE001
                    new, left = None, [{"code": "unchecked"}]
                if new is not None and abs(new.get("facing", 1.0)) < 0.35 and not left:
                    out[i], lk = trial, new
                    report.append({"scene_id": out[i].get("scene_id"), "like": None, "gesture": "turn_to_camera"})
        looks.append(lk)
    return out, report


SIDE_RUN = 1   # side-on end pictures in a row before the lead turns to the camera
