"""Staging: a figure lying down lies on a bed, not on the bare floor.

Judge 2026-12-12 on "The Pillow Tag Rule": the voice said "you lie frozen" over a figure standing next to the bed. The
lying pose draws the figure flat with the head about 40 rig units behind its x, so the bed is placed under the body
with the pillow under the head, and the figure is lifted onto the mattress. Only head-and-face actions are kept for a
lying figure: a step, a turn or a full-body pose would stand it up off the bed (or flip it head to foot)."""
from __future__ import annotations

from ...config.settings import FORMATS
from .character_system import BASE_HEIGHT

LYING = "lying"
HEAD_BEHIND_U = 40.0    # the lying pose's head sits this many rig units behind x (rig unit = BASE_HEIGHT / 100)
BED_SHIFT_U = 4.0       # bed centre this far ahead of x, so the pillow (bed's -52..-28 units) is under the head
MATTRESS_U = 29.0       # body line above the ground line: on top of the mattress, not sunk into it
LYING_SAFE = {"expression", "tremble", "nod", "shake_head", "talk"}


def _unit(fmt: str) -> tuple[float, float]:
    spec = FORMATS.get(fmt) or FORMATS["short"]
    u = BASE_HEIGHT.get(fmt, 560.0) / 100.0
    return u / spec.width, u / spec.height


def head_x(c: dict, fmt: str) -> float:
    """Where a lying figure's head is (fraction of frame width)."""
    ux, _ = _unit(fmt)
    behind = -1.0 if c.get("facing", "right") != "left" else 1.0
    return float(c.get("x", 0.5)) + behind * HEAD_BEHIND_U * ux * float(c.get("scale", 1.0) or 1.0)


def stage_lying(scene: dict, ground_y: float, fmt: str) -> bool:
    """Put a bed under each visible lying figure. Returns True if the scene was changed."""
    ux, uy = _unit(fmt)
    changed = False
    props = scene.setdefault("props", [])
    for c in scene.get("characters", []):
        if not c.get("visible", True) or c.get("pose") != LYING:
            continue
        s = float(c.get("scale", 1.0) or 1.0)
        left = c.get("facing", "right") == "left"
        x = min(max(float(c.get("x", 0.5)), 0.5 - 0.06), 0.5 + 0.06)  # keep the head and the feet in frame
        c["x"] = round(x, 3)
        c["y"] = round(ground_y - MATTRESS_U * uy * s, 4)
        ref = f"bed_{c['ref']}"
        bed = next((p for p in props if p.get("prop_id") == "bed"), None)
        if bed is None:
            bed = {"ref": ref, "prop_id": "bed", "visible": True, "layer": "main"}
            props.insert(0, bed)
        bed.update(x=round(x + (-BED_SHIFT_U if left else BED_SHIFT_U) * ux * s, 3), y=None, scale=s, flip=left, visible=True)
        bed.pop("held_by", None)
        # "eyes open in the fabric": a watching eye in a bed scene opens on the blanket, not on the floor
        for p in props:
            if p.get("prop_id") == "eye" and not p.get("held_by"):
                p.update(x=round(bed["x"] + (-1 if left else 1) * 18 * ux * s, 3), y=round(ground_y - 19 * uy * s, 4))  # on the blanket, below the arms
        evs = scene.get("animation_events", []) or []
        keep = [e for e in evs if e.get("target") != c["ref"] or e.get("action") in LYING_SAFE]
        # nothing may hide or move the bed out from under the figure
        keep = [e for e in keep if e.get("target") != bed["ref"] or e.get("action") in ("prop_shake",)]
        scene["animation_events"] = keep
        changed = True
    return changed


# Judge 2026-12-12: "a giant brain lying on the hallway floor", "floating heart icons without clear meaning". An idea
# symbol is a thought, not an object: it pops up just above the head of the person it belongs to, at icon size.
SYMBOLS = {"brain", "heart", "exclamation", "question_mark", "star", "bulb"}
SYMBOL_GAP_U = 4.0      # rig units above the top of the head


def float_symbols(scene: dict, ground_y: float, fmt: str) -> int:
    chars = [c for c in scene.get("characters", []) or [] if c.get("visible", True) and c.get("pose") != LYING]
    if not chars:
        return 0
    ux, uy = _unit(fmt)
    n = 0
    taken: dict[str, int] = {}
    for q in scene.get("props", []) or []:
        if q.get("prop_id") not in SYMBOLS or q.get("held_by"):
            continue
        qx = float(q.get("x", 0.5) or 0.5)
        c = min(chars, key=lambda c: abs(float(c.get("x", 0.5) or 0.5) - qx))
        k = float(c.get("scale", 1.0) or 1.0) * (1.0 - 0.45 * float(c.get("depth", 0.0) or 0.0))
        cy = float(c["y"]) if isinstance(c.get("y"), (int, float)) else ground_y - 0.12 * float(c.get("depth", 0.0) or 0.0)
        i = taken.get(c.get("ref", ""), 0)
        taken[c.get("ref", "")] = i + 1
        side = 1.0 if c.get("facing", "right") != "left" else -1.0
        q["x"] = round(float(c.get("x", 0.5) or 0.5) + side * (8 + 26 * i) * ux * k, 4)
        q["y"] = round(cy - (100.0 + SYMBOL_GAP_U) * uy * k, 4)
        q["scale"] = round(min(float(q.get("scale", 1.0) or 1.0), 1.1) * k, 3)
        q["layer"] = "foreground"
        n += 1
    return n


# Judge and frames 2026-12-12, "Rule of the Napkin Dispenser": a cartoon door stood in the middle of a painted diner,
# a table prop sat on top of the painted tables, a box and a paper plane were stacked on one spot in five scenes, and
# three scenes showed only a box on an empty street. Every place is a painting that already holds its doors,
# furniture, trees and cars, so those drawn props are clutter on top of it.
SCENERY = {"door", "window", "tree", "house", "car", "streetlight", "phone_booth", "bank", "table", "chair", "bed",
           "lamp", "mirror", "crates", "bus", "sofa", "couch", "desk", "bench", "stool", "rocket"}
SEATS = {"chair", "bench", "stool", "sofa", "couch", "bed"}
SIT_POSES = {"sit", "sitting", "lying"}
FLYING = {"paper_plane"}         # never lies on the floor: in a hand or gone
EMPTY_KEEP = {"sign", "shadow_figure", "footprints", "tv"}  # a scene with nobody in it keeps only what tells the story
PROP_GAP = 0.14                  # two floor props closer than this share one spot
PERSON_CLEAR = 0.13              # a floor prop closer than this to a person's x is drawn through the body


def tidy_set(scene: dict) -> list[str]:
    """Clear drawn props that fight the painted place. Returns notes of what changed."""
    props = scene.get("props", []) or []
    if not props:
        return []
    cast = [c for c in scene.get("characters", []) or [] if c.get("visible", True)]
    sitting = any(str(c.get("pose") or "") in SIT_POSES for c in cast) or any(
        e.get("action") in SIT_POSES for e in scene.get("animation_events", []) or [])
    drop: set[str] = set()
    notes = []
    for q in props:
        pid = q.get("prop_id")
        if q.get("held_by"):
            continue
        if pid in SCENERY and not (sitting and pid in SEATS):
            drop.add(q.get("ref"))
        elif pid in FLYING:
            busy = {str(p.get("held_by") or "").split(".")[0] for p in props if p.get("held_by")}
            lead = next((c for c in cast if c.get("ref") not in busy and str(c.get("pose") or "stand") in
                         ("stand", "idle", "hold", "think", "look", "point", "cautious")), None)
            if lead is None:
                drop.add(q.get("ref"))
            else:
                q.update(held_by=f"{lead['ref']}.f", x=float(lead.get("x", 0.5)), y=None, scale=min(float(q.get("scale", 1.0) or 1.0), 1.1))
                notes.append(f"{pid} into {lead['ref']}'s hand")
    if not cast:
        # a scene with nobody in it is an insert shot of one story thing; the QC needs something in it that moves
        # (a camera move does not count), so an empty scene keeps its last prop, unless that is a drawn door or
        # tree standing in a painted field (silo Short 2026-12-12): the gap filler then moves the light instead
        rest = [q for q in props if q.get("ref") not in drop and q.get("prop_id") not in SYMBOLS]
        lead = next((q for q in rest if q.get("prop_id") in EMPTY_KEEP), rest[0] if rest else None)
        if lead is None and any(q.get("prop_id") not in SCENERY for q in props):
            drop = {q.get("ref") for q in props if q.get("prop_id") in SCENERY}
        elif lead is not None:
            drop |= {q.get("ref") for q in rest if q is not lead and q.get("prop_id") not in EMPTY_KEEP}
    if drop:
        notes.append("dropped " + ", ".join(sorted(str(q.get("prop_id")) for q in props if q.get("ref") in drop)))
        scene["props"] = [q for q in props if q.get("ref") not in drop]
        scene["animation_events"] = [e for e in scene.get("animation_events", []) or [] if e.get("target") not in drop]
    # frames 2026-12-12: a campfire drawn on the spot where the person stood, flames through the legs. A floor prop
    # (not a seat or a bed, which belong under the body) moves beside the nearest person.
    for q in scene.get("props", []) or []:
        if q.get("held_by") or q.get("y") is not None or q.get("prop_id") in SYMBOLS or q.get("prop_id") in SEATS \
                or q.get("prop_id") == "bed" or q.get("layer", "main") != "main" or not cast:
            continue
        qx = float(q.get("x", 0.5) or 0.5)
        c = min(cast, key=lambda c: abs(float(c.get("x", 0.5) or 0.5) - qx))
        cx = float(c.get("x", 0.5) or 0.5)
        if abs(cx - qx) < PERSON_CLEAR:
            ahead = 1.0 if c.get("facing", "right") != "left" else -1.0
            nx = cx + ahead * PERSON_CLEAR * 1.4
            if not 0.12 <= nx <= 0.88:
                nx = cx - ahead * PERSON_CLEAR * 1.4
            q["x"] = round(min(0.88, max(0.12, nx)), 3)
            notes.append(f"{q.get('prop_id')} moved off {c.get('ref')}")
    # props stacked on one spot: spread them apart, away from the people
    floor = sorted((q for q in scene.get("props", []) if not q.get("held_by") and q.get("y") is None
                    and q.get("prop_id") not in SYMBOLS and q.get("layer", "main") == "main"),
                   key=lambda q: float(q.get("x", 0.5) or 0.5))
    people = [float(c.get("x", 0.5) or 0.5) for c in cast]
    placed: list[float] = []
    for q in floor:
        x = float(q.get("x", 0.5) or 0.5)
        if all(abs(x - p) >= PROP_GAP for p in placed):
            placed.append(x)
            continue
        spots = [v for d in (PROP_GAP, 2 * PROP_GAP, 3 * PROP_GAP) for v in (x + d, x - d) if 0.15 <= v <= 0.85]
        free = [v for v in spots if all(abs(v - p) >= PROP_GAP for p in placed)]
        if not free:
            continue
        nx = max(free[:3] or free, key=lambda v: min([abs(v - t) for t in people] or [1.0]))
        q["x"] = round(nx, 3)
        placed.append(nx)
        notes.append(f"{q.get('prop_id')} moved off a stack")
    return notes


# Frames 2026-12-12: the "sit" pose drew a person sitting on thin air in a painted street, which the judge read as
# "floating". A sitting person sits on a seat: the scene's own seat moves under the hips, else a chair is set there.
SIT = "sit"
SEAT_PROPS = ("chair", "stool", "bench", "sofa", "couch")
SEAT_SHIFT_U = -2.0     # seat centre this far behind x: the chair's 24-unit seat under the hips, the back behind the back


def _x_when_sitting(scene: dict, c: dict, ev: dict) -> tuple[float, bool]:
    """Where a figure is, and which way it faces, when its "sit" event starts: its own x moved by the
    walks and entrances before that event (a walk "to" something stops just short of it)."""
    x = float(c.get("x", 0.5))
    left = c.get("facing", "right") == "left"
    t_sit = float(ev.get("start", 0) or 0)
    where = {str(o.get("ref")): float(o.get("x", 0.5) or 0.5) for o in (scene.get("props", []) or []) + (scene.get("characters", []) or [])}
    for e in sorted(scene.get("animation_events", []) or [], key=lambda e: float(e.get("start", 0) or 0)):
        if e.get("target") != c.get("ref") or float(e.get("start", 0) or 0) >= t_sit:
            continue
        p = e.get("params") or {}
        if e.get("action") in ("walk_to", "run_to", "enter"):
            x0 = x
            if e.get("action") != "enter" and p.get("to") in where:
                tx = where[p["to"]]
                x = tx - 0.08 * (1 if tx > x0 else -1)
            elif isinstance(p.get("x"), (int, float)):
                x = float(p["x"])
            if x != x0:
                left = x < x0
        elif e.get("action") == "turn" and p.get("facing") in ("left", "right"):
            left = p["facing"] == "left"
    return x, left


def stage_sitting(scene: dict, fmt: str) -> bool:
    ux, _ = _unit(fmt)
    props = scene.setdefault("props", [])
    used: set[str] = set()
    changed = False
    sitters: list[tuple[dict, float, bool]] = []
    for c in scene.get("characters", []) or []:
        if not c.get("visible", True) and not any(e.get("target") == c.get("ref") and e.get("action") == "enter"
                                                  for e in scene.get("animation_events", []) or []):
            continue
        if c.get("pose") == SIT:
            sitters.append((c, float(c.get("x", 0.5)), c.get("facing", "right") == "left"))
            continue
        # judge 2026-12-12 on "The midnight barber": a customer who sat down partway through a scene sat on air
        ev = next((e for e in scene.get("animation_events", []) or [] if e.get("target") == c.get("ref") and e.get("action") == SIT), None)
        if ev is not None:
            x, left = _x_when_sitting(scene, c, ev)
            sitters.append((c, x, left))
    for c, x, left in sitters:
        s = float(c.get("scale", 1.0) or 1.0)
        seat = next((p for p in props if p.get("prop_id") in SEAT_PROPS and not p.get("held_by") and p.get("ref") not in used), None)
        if seat is None:
            seat = {"ref": f"seat_{c['ref']}", "prop_id": "chair", "visible": True, "layer": "main"}
            props.insert(0, seat)
        k = 1.0 - 0.6 * min(0.9, float(c.get("depth") or 0.0)) if c.get("y") is None else 1.0  # runtime depth_place
        seat.update(x=round(x + (-SEAT_SHIFT_U if left else SEAT_SHIFT_U) * ux * s * k, 4), y=c.get("y"), scale=s,
                    depth=float(c.get("depth") or 0.0) if c.get("y") is None else 0.0, flip=left, visible=True)
        used.add(seat["ref"])
        scene["animation_events"] = [e for e in scene.get("animation_events", []) or []
                                     if e.get("target") != seat["ref"] or e.get("action") in ("prop_shake",)]
        changed = True
    return changed


HAND_SIZE_U = 24.0       # a handheld prop no bigger than this (rig units) is a hand-sized thing
HAND_SCALE_MAX = 0.75    # drawn sizes run large; at this scale a letter, phone or cup is the size of a real one
FACE_HANDS = {"think", "cower", "hide"}  # poses that bring the front hand up to the face


def stage_holding(scene: dict) -> bool:
    """Hand-sized things are real size, and a held thing never covers the holder's face.

    Judge 2026-12-12 on "The Midnight Bus Stop Rule": an envelope held at scale 1.4 was as big as the man's chest
    and, in a hand raised to the chin, hid his whole face. Small handheld props are capped at a real size, and a
    figure that holds something keeps it at chest height: a pose that would bring that hand to the face becomes a
    still, tense stand instead."""
    from ...assets.prop_geometry import PROPS
    changed = False
    holders: set[str] = set()
    for p in scene.get("props", []) or []:
        pdef = PROPS.get(p.get("prop_id") or "")
        if p.get("held_by"):
            holders.add(str(p["held_by"]).split(".")[0])  # anything held, a big map too, stays off the face
        if not pdef or not pdef.handheld or max(pdef.size) > HAND_SIZE_U:
            continue
        s = float(p.get("scale", 1.0) or 1.0)
        if s > HAND_SCALE_MAX:
            p["scale"] = HAND_SCALE_MAX
            changed = True
    for e in scene.get("animation_events", []) or []:
        if e.get("action") in ("pick_up", "hold"):
            holders.add(str(e.get("target") or ""))
    for c in scene.get("characters", []) or []:
        if c.get("ref") in holders and c.get("pose") in FACE_HANDS:
            c["pose"] = "hold"
            changed = True
    for e in scene.get("animation_events", []) or []:
        if e.get("target") in holders and e.get("action") in FACE_HANDS:
            e["action"] = "freeze"
            changed = True
    return changed


PEOPLE_GAP = 0.14   # fraction of frame width between two people's centres: side by side, never one inside the other
CLOSE_ACTIONS = {"embrace", "give"}


def space_people(scene: dict) -> bool:
    """Judge 2026-12-12 on "The midnight barber": two people were placed at nearly the same x and drawn one inside
    the other. People on the main layer start at least PEOPLE_GAP apart, unless the scene has them touch."""
    evs = scene.get("animation_events", []) or []
    if any(e.get("action") in CLOSE_ACTIONS for e in evs):
        return False
    cast = sorted((c for c in scene.get("characters", []) or [] if c.get("visible", True) and c.get("layer", "main") == "main"
                   and c.get("pose") != "lying"), key=lambda c: float(c.get("x", 0.5)))
    changed = False
    for a, b in zip(cast, cast[1:]):
        xa, xb = float(a.get("x", 0.5)), float(b.get("x", 0.5))
        if xb - xa >= PEOPLE_GAP:
            continue
        mid = min(max((xa + xb) / 2, 0.12 + PEOPLE_GAP / 2), 0.88 - PEOPLE_GAP / 2)
        a["x"], b["x"] = round(mid - PEOPLE_GAP / 2, 3), round(mid + PEOPLE_GAP / 2, 3)
        changed = True
    # Tip Short 2026-12-13: the guest "walked to x 0.6" and ended inside the host standing at 0.7, which the judge saw
    # as a hug. A walk to a spot ends at least PEOPLE_GAP short of anyone already standing there.
    where = {c.get("ref"): float(c.get("x", 0.5)) for c in cast}
    for e in sorted(evs, key=lambda e: float(e.get("start", 0) or 0)):
        p = e.get("params") or {}
        if e.get("action") not in ("walk_to", "run_to") or e.get("target") not in where or not isinstance(p.get("x"), (int, float)):
            continue
        x0, x = where[e["target"]], float(p["x"])
        for ref, ox in where.items():
            if ref == e["target"] or abs(x - ox) >= PEOPLE_GAP:
                continue
            side = -1 if x0 < ox else 1
            nx = ox + side * PEOPLE_GAP
            if not 0.08 <= nx <= 0.92:
                nx = ox - side * PEOPLE_GAP
            p["x"] = x = round(nx, 3)
            changed = True
        where[e["target"]] = x
    return changed
