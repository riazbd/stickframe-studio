"""Camera rules: every shot <= 3 s. A scene longer than 3 s is cut into shots whose
framing follows the action (wide -> medium -> close/insert). Cuts never count as picture motion."""
from __future__ import annotations

MAX_SHOT = 3.0
ALLOWED_MOVES = ["static", "push_in", "pull_out", "drift", "shake", "pan_left", "pan_right"]
FRAMINGS = {"wide": 1.0, "medium": 1.32, "close": 1.9, "insert": 2.0}
MARGIN = 0.07     # keep framed subjects this far (in frame fractions) from the frame edge
# Per format: ground line, head-centre height above the ground for a scale-1 character (rig: shin+thigh+spine+neck+
# head_r of the body height, times the body height over the frame height), and the lowest/highest the head centre may
# sit on screen so captions never cross the face.
from .character_system import BASE_HEIGHT as _BH, proportions as _prop

_P = _prop("b4_rowan", "short")
_HEAD = _P.shin + _P.thigh + _P.spine + _P.neck + _P.head_r
GEOMETRY = {
    "short": {"ground": 0.70, "head": _HEAD * _BH["short"] / 1920, "head_min": 0.27, "head_max": 0.62},
    "long": {"ground": 0.82, "head": _HEAD * _BH["long"] / 1080, "head_min": 0.14, "head_max": 0.72},
}
GROUND = GEOMETRY["short"]["ground"]


def _fmt_of(g: dict) -> str:
    return g.get("fmt") or ("long" if g is GEOMETRY["long"] else "short")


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


def _screen_x(world_x: float, focus_x: float, zoom: float) -> float:
    half = 0.5 / zoom
    cx = min(max(focus_x, half), 1.0 - half)
    return 0.5 + (world_x - cx) * zoom


BODY_HALF = 0.18  # stage units either side of a figure x that a crouch, a lean or a turn can reach, head included
EDGE_PAD = 0.03


def no_half_face(shot: dict, head_x: float) -> dict:
    """An insert may leave the lead out, but never cuts them in half at the edge (seen on a window insert, 2026-12-12).
    The figure is taken as everything within BODY_HALF of its x, because a crouched lead's head sits well off x and
    flips side when they turn. Slide the frame so that span is fully in, or else fully out, keeping the framed thing
    well inside the shot; widen a little when neither works."""
    z0, fx = float(shot["zoom"]), float(shot.get("focus_x", 0.5))

    def span(f, z):
        return _screen_x(head_x - BODY_HALF, f, z), _screen_x(head_x + BODY_HALF, f, z)

    lo, hi = span(fx, z0)
    if (lo >= EDGE_PAD and hi <= 1 - EDGE_PAD) or hi <= 0 or lo >= 1:
        return shot
    left = (lo + hi) / 2 < 0.5
    z = z0
    while z >= INSERT_MIN_ZOOM - 1e-6:
        half = 0.5 / z
        tries = ([head_x - BODY_HALF - (EDGE_PAD - 0.5) / z, head_x + BODY_HALF + 0.01 + half] if left else
                 [head_x + BODY_HALF - (1 - EDGE_PAD - 0.5) / z, head_x - BODY_HALF - 0.01 - half])
        for nfx in tries:
            nfx = min(max(nfx, half), 1.0 - half)
            lo, hi = span(nfx, z)
            whole = (lo >= EDGE_PAD - 1e-3 and hi <= 1 - EDGE_PAD + 1e-3) or hi <= 1e-3 or lo >= 1 - 1e-3
            if whole and 0.12 <= _screen_x(fx, nfx, z) <= 0.88:
                shot["focus_x"], shot["zoom"] = round(nfx, 3), round(z, 3)
                return shot
        z -= 0.1
    return shot


INSERT_MIN_ZOOM = 1.3


def keep_head_clear(shot: dict, head_y: float, g: dict, head_x: float | None = None, lying: bool = False) -> dict:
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
    # an insert frames a thing on its own, on purpose; but a lead lying in bed stretches across it, and an insert that
    # dropped their head showed a headless body on the mattress (2026-12-12), so that face stays in
    if head_x is not None and (shot.get("label") != "insert" or lying):
        shot = keep_head_in_width(shot, head_x)
        z = float(shot["zoom"])
    elif head_x is not None:
        shot = no_half_face(shot, head_x)
    if z < 1.05:
        shot["label"] = "wide"
    return shot


TEXT_HALF_H = 0.05   # half a two-line on-screen text block, in frame heights
TEXT_HEAD_GAP = 0.07  # head centre this far below the text so the hair clears it


def _with_texts(scene: dict, g: dict) -> dict:
    """Judge 2026-12-12: words written across a face in close-ups. On-screen texts sit in screen space while the
    camera frames the lead; the head is kept below the lowest text in the upper half of the frame."""
    low = [float(t.get("y", 0.5)) for t in scene.get("texts", []) or [] if float(t.get("y", 0.5)) < 0.5]
    if not low:
        return g
    floor = max(low) + TEXT_HALF_H + TEXT_HEAD_GAP
    if floor <= g["head_min"] or floor > g["head_max"] - 0.06:
        return g
    return {**g, "head_min": round(floor, 3), "fmt": _fmt_of(g)}


def plan_shots(scene: dict, fmt: str = "short") -> dict:
    g = _with_texts(scene, GEOMETRY.get(fmt, GEOMETRY["short"]))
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
    if fmt == "short" and offset == 0 and lead0:
        # judge on two Shorts 2026-12-13: "the hook is a static wide shot, too slow for a Short". The first scene
        # opens waist-up on the lead (cycle position 3 is "medium") and only then shows the whole place.
        offset = 3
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
        if upcoming and upcoming[0]["target"] in moving_props(scene):
            focus, label = (0.5, 0.5), "wide"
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
            mid["start"] = round((fixed[-1]["start"] + sh["start"]) / 2, 3)  # halve the gap: no 0.5 s sliver
            mid["label"] = "medium" if fixed[-1]["label"] != "medium" else "wide"
            mid["zoom"] = FRAMINGS[mid["label"]]
            fixed.append(mid)
        fixed.append(sh)
    while dur - fixed[-1]["start"] > MAX_SHOT:
        last = dict(fixed[-1])
        rest = dur - fixed[-1]["start"]
        last["start"] = round(fixed[-1]["start"] + rest / (int(rest // MAX_SHOT) + 1), 3)
        last["label"] = "wide" if last["label"] != "wide" else "medium"
        last["zoom"] = FRAMINGS[last["label"]]
        fixed.append(last)
    fixed = add_insert(scene, fixed, dur, g)
    lead = scene.get("characters", [None])[0] if scene.get("characters") else None
    if lead:
        hx, hy = _head_of(lead, g)
        fixed = [keep_head_clear(sh, hy, g, hx, lying=lead.get("pose") == "lying") for sh in fixed]
    scene["shots"] = vary_scale(scene, fixed, g)
    return scene


# Judge 2026-12-12: "near-identical framing" / "low visual variety". 60% of cuts moved between two shot sizes that
# differ by less than a quarter (wide 1.0 -> wide 1.0, medium 1.22 -> close 1.5 squeezed by the head rule): a cut
# that barely changes the picture reads as a jump, not as a new shot. Every cut must change scale by this much.
MIN_SCALE_STEP = 1.25


def _ratio(a: dict, b: dict) -> float:
    za, zb = float(a["zoom"]), float(b["zoom"])
    return max(za, zb) / max(1e-6, min(za, zb))


def _candidates(shot: dict, scene: dict, g: dict) -> list[dict]:
    out = [{**shot, "label": "wide", "zoom": FRAMINGS["wide"], "focus_x": 0.5, "focus_y": 0.5}]
    lead = next((c for c in scene.get("characters", []) if c.get("visible", True)), None)
    focus = _focus_of(scene, lead["ref"], g) if lead else None
    if focus:
        hx, hy = _head_of(lead, g)
        close = {**shot, "label": "close", "zoom": FRAMINGS["close"], "focus_x": round(focus[0], 3), "focus_y": round(focus[1], 3)}
        out.append(keep_head_clear(close, hy, g, hx, lying=lead.get("pose") == "lying"))
    return out


def _separate(seq: list[dict], owners: list[dict | None], g: dict) -> list[dict]:
    """Reframe shots so each cut changes shot size by at least MIN_SCALE_STEP. owners[k] is the scene that shot k
    belongs to, or None when it may not change. An insert keeps its framing; the shot beside it moves instead, and
    when one neighbour cannot satisfy both of its cuts the shot on the far side of the insert gets a try too."""
    seq = [dict(s) for s in seq]

    def score(k, sh):
        nb = [seq[m] for m in (k - 1, k + 1) if 0 <= m < len(seq)]
        return min((_ratio(sh, n) for n in nb), default=9.0)

    def fix(k):
        if not (0 <= k < len(seq)) or owners[k] is None or seq[k].get("label") == "insert":
            return
        best = max(_candidates(seq[k], owners[k], g), key=lambda sh: score(k, sh))
        if score(k, best) > score(k, seq[k]):
            seq[k] = best

    def local(lo, hi):
        return min((_ratio(seq[m - 1], seq[m]) for m in range(max(1, lo), min(len(seq), hi + 1))), default=9.0)

    def relieve(k, ins):
        """Shot k sits between an insert and a shot that wants the opposite size: give k the size that suits the
        insert, then let the shot on k's other side move away from it. Kept only if the worst nearby cut improves."""
        o = k - 1 if ins > k else k + 1
        if owners[k] is None or not (0 <= o < len(seq)) or owners[o] is None or seq[o].get("label") == "insert":
            return
        lo, hi = min(k, o) - 1, max(k, o) + 1
        before, saved = local(lo, hi + 1), (seq[k], seq[o])
        for c in _candidates(seq[k], owners[k], g):
            if _ratio(c, seq[ins]) < MIN_SCALE_STEP:
                continue
            seq[k] = c
            fix(o)
            if local(lo, hi + 1) > before:
                return
            seq[k], seq[o] = saved

    for _ in range(2):
        for i in range(1, len(seq)):
            if _ratio(seq[i - 1], seq[i]) >= MIN_SCALE_STEP:
                continue
            if seq[i].get("label") == "insert":
                fix(i - 1)
                if _ratio(seq[i - 1], seq[i]) < MIN_SCALE_STEP:
                    relieve(i - 1, i)
            elif seq[i - 1].get("label") == "insert":
                fix(i)
                if _ratio(seq[i - 1], seq[i]) < MIN_SCALE_STEP:
                    relieve(i, i - 1)
            else:
                fix(i)
                if _ratio(seq[i - 1], seq[i]) < MIN_SCALE_STEP:
                    fix(i - 1)
    return seq


def vary_scale(scene: dict, shots: list[dict], g: dict) -> list[dict]:
    """Every cut inside the scene changes shot size by at least MIN_SCALE_STEP."""
    return _separate(shots, [scene] * len(shots), g)


def vary_film(scenes: list[dict], fmt: str = "short") -> None:
    """The cut between two scenes in the same place is a cut too: shots on either side of it change scale."""
    g = GEOMETRY.get(fmt, GEOMETRY["short"])
    for a, b in zip(scenes, scenes[1:]):
        if not a.get("shots") or not b.get("shots"):
            continue
        pa, pb = a.get("background") or {}, b.get("background") or {}
        if (pa.get("template"), pa.get("location")) != (pb.get("template"), pb.get("location")):
            continue
        na = len(a["shots"])
        owners = [None if a.get("shots_locked") else a] * na + [None if b.get("shots_locked") else b] * len(b["shots"])
        seq = _separate(a["shots"] + b["shots"], owners, g)
        a["shots"], b["shots"] = seq[:na], seq[na:]


INSERT_MIN_SHOT = 0.8     # neither side of a cut may be shorter than this
INSERT_HOLD = 1.6         # how long the insert stays before the scene cuts back
INSERT_SKIP = {"bed"}     # furniture the lead lies on: the close shot already frames it


def moving_props(scene: dict) -> set:
    """Sandcastle Short 2026-12-13: a crab scuttled from 0.7 to 0.1 and the insert stayed framed on 0.7, so the
    frame held an empty patch of beach. A shot is framed once, so a prop that moves is never its subject."""
    return {e.get("target") for e in scene.get("animation_events", []) or [] if e.get("action") == "prop_move"}


def _insert_subject(scene: dict) -> tuple[dict, float | None] | None:
    """The thing the scene is about: a prop the story reveals first, else the first prop standing in the scene."""
    moving = moving_props(scene)
    props = [p for p in scene.get("props", []) or []
             if not p.get("held_by") and p.get("layer") != "background" and p.get("prop_id") not in INSERT_SKIP
             and p.get("ref") not in moving]
    reveals = {e.get("target"): float(e.get("start", 0)) for e in scene.get("animation_events", []) or []
               if e.get("action") == "prop_reveal"}
    for p in props:
        if p.get("ref") in reveals:
            return p, reveals[p["ref"]]
    for p in props:
        if p.get("visible", True):
            return p, None
    return None


def add_insert(scene: dict, shots: list[dict], dur: float, g: dict) -> list[dict]:
    """Judge 2026-12-12: "lacks close-ups of key objects (the pillow tag, the smashing glass)". The shot cycle only
    reached an insert when an event on a prop happened to fall on that slot, so most scenes never showed the thing
    the voice was talking about. Give every multi-shot scene one insert on its prop: cut to it as it is revealed
    (or a little before the middle when it is there from the start), hold it, then cut back."""
    if any(sh.get("label") == "insert" for sh in shots):
        return shots
    found = _insert_subject(scene)
    if not found:
        return shots
    prop, reveal = found
    focus = _focus_of(scene, prop["ref"], g)
    if focus is None:
        return shots
    t = reveal if reveal is not None else dur * 0.45
    cut = round(max(0.0, t - 0.1), 3)
    i = max(k for k, sh in enumerate(shots) if sh["start"] <= cut + 1e-6)
    nxt = shots[i + 1]["start"] if i + 1 < len(shots) else dur
    ins = {"start": cut, "focus_x": round(focus[0], 3), "focus_y": round(focus[1], 3), "zoom": FRAMINGS["insert"],
           "label": "insert"}
    if cut - shots[i]["start"] >= INSERT_MIN_SHOT and nxt - cut >= INSERT_MIN_SHOT:
        out = shots[:i + 1] + [ins]
    else:  # no room for a new cut: reframe the existing shot that starts nearest, as long as the thing is there by then
        near = [k for k in range(1, len(shots)) if abs(shots[k]["start"] - cut) <= 1.0
                and (reveal is None or shots[k]["start"] >= reveal - 0.3)]
        if not near:
            return shots
        i = min(near, key=lambda k: abs(shots[k]["start"] - cut))
        nxt = shots[i + 1]["start"] if i + 1 < len(shots) else dur
        ins["start"] = shots[i]["start"]
        out = shots[:i] + [ins]
    back = round(ins["start"] + INSERT_HOLD, 3)
    if nxt - back >= INSERT_MIN_SHOT:
        ret = dict(shots[i])
        ret["start"] = back
        if ret.get("label") == "insert":
            ret.update({"label": "medium", "zoom": FRAMINGS["medium"]})
        out.append(ret)
    return out + shots[i + 1:]
