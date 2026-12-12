"""B9 characters: round-headed whiteboard stick figures, drawn by the pen one path at a time.

A figure is a fixed, ordered list of pen paths (head loop, hair, eyes, brows, mouth, body, arms, legs, accessory).
The order and count never change for a character, so the pen schedule can refer to "path 7 of this figure" while
the figure keeps acting: each frame rebuilds the paths from the current skeleton and inks as much of each path as
the pen has travelled.
"""
from __future__ import annotations

import math

from ...animation.rig import Pose, RigProportions, apply_hand_ik, make_pose, solve_skeleton
from ...animation.state import CharacterState, FaceState
from ...rendering import sketch
from ..kit import pen
from ..kit.pen import Stroke
from .color_palette import INK, RED

CAST: dict[str, dict] = {
    "b9_ben": {"name": "Ben", "role": "everyday learner (default lead)", "hair": None, "accessory": None, "height": 1.0,
               "notes": "Bare round head: the plainest figure, used for 'you' in explanations."},
    "b9_lena": {"name": "Lena", "role": "explainer / guide", "hair": "bob", "accessory": None, "height": 0.97,
                "notes": "One-stroke bob haircut framing the head."},
    "b9_omar": {"name": "Omar", "role": "skeptic / expert", "hair": "flat", "accessory": "glasses", "height": 1.03,
                "notes": "Flat fringe and round glasses."},
    "b9_tia": {"name": "Tia", "role": "child / beginner", "hair": "tuft", "accessory": None, "height": 0.7, "head_scale": 1.2,
               "notes": "Child proportions with a small hair tuft."},
    "b9_boss": {"name": "Ms. Vance", "role": "boss / authority", "hair": "bun", "accessory": "tie", "height": 1.02,
                "notes": "Top bun and a red tie (the only colour on a figure)."},
}

LINE_W = 0.0072       # pen width as a fraction of figure height
FACE_W = 0.85         # face paths relative to body paths
BASE_HEIGHT = {"short": 600.0, "long": 580.0}  # = TRAITS.char_height


def proportions(character_id: str, fmt: str) -> RigProportions:
    bible = CAST.get(character_id, CAST["b9_ben"])
    hs = bible.get("head_scale", 1.0)
    p = RigProportions(height=BASE_HEIGHT.get(fmt, 520.0) * bible.get("height", 1.0),
                       head_r=0.15 * hs, neck=0.02, spine=0.26, upper_arm=0.15, forearm=0.14,
                       thigh=0.2, shin=0.2, foot=0.04, hand_r=0.018, shoulder_drop=0.03,
                       shoulder_spread=0.03, hip_spread=0.022)
    if hs > 1.1:
        p.spine, p.thigh, p.shin, p.upper_arm, p.forearm = 0.24, 0.18, 0.18, 0.13, 0.12
    return p


# B9 pose library: clear silhouettes, calmer than a cartoon, readable as diagram figures.
STANCE = {"fh": 5, "fk": 2, "bh": -5, "bk": 2}  # a pose that leaves the legs alone stands on two legs, not one line


def _pose(**kw: float) -> Pose:
    if "fh" not in kw and "bh" not in kw:
        kw = {**STANCE, **kw}
    return make_pose(**kw)


POSES: dict[str, Pose] = {
    "stand": _pose(fs=16, fe=10, bs=-16, be=10, fh=5, fk=2, bh=-5, bk=2),
    "idle": _pose(fs=14, fe=14, bs=-14, be=10, fh=5, fk=3, bh=-5, bk=2, head=-2),
    "think": _pose(fs=30, fe=130, bs=22, be=88, head=-8, lean=-3),
    "point": _pose(fs=86, fe=0, bs=-18, be=14, lean=4, fh=6, bh=-5),
    "reach": _pose(fs=70, fe=6, bs=26, be=22, lean=12, fh=12, fk=5, bh=-14, bk=4),
    "hold": _pose(fs=44, fe=60, bs=38, be=64, lean=2),
    "push": _pose(fs=80, fe=12, bs=74, be=18, lean=20, fh=20, fk=10, bh=-26, bk=6),
    "pull": _pose(fs=70, fe=22, bs=64, be=28, lean=-18, fh=22, fk=16, bh=-12, bk=20),
    "wave": _pose(fs=122, fe=38, bs=-8, be=8, head=-3),
    "celebrate": _pose(fs=128, fe=-10, bs=118, be=14, head=-8, lean=-4),  # arms up and forward: clear of the big head
    "shrug": _pose(fs=34, fe=94, bs=32, be=94, head=10),
    "cower": _pose(fs=118, fe=110, bs=108, be=100, lean=-12, head=10, fh=10, fk=24, bh=-4, bk=22, crouch=0.04),
    "slump": _pose(fs=-4, fe=2, bs=6, be=2, lean=22, head=26, fk=6, bk=6),
    "lean_in": _pose(fs=18, fe=28, bs=-14, be=12, lean=14, head=8),
    "react": _pose(fs=60, fe=44, bs=74, be=32, lean=-16, head=-10, fh=10, fk=4, bh=-18, bk=6),
    "sit": _pose(fs=32, fe=40, bs=22, be=38, fh=88, fk=88, bh=84, bk=86),
    "crouch": _pose(fs=54, fe=4, bs=18, be=28, lean=36, head=10, fh=60, fk=110, bh=18, bk=94),
    "jump_prep": _pose(fs=-40, fe=20, bs=-46, be=20, lean=20, fh=46, fk=82, bh=40, bk=80, sx=1.04, sy=0.94),
    "jump_air": _pose(fs=126, fe=12, bs=116, be=14, lean=-4, fh=30, fk=70, bh=-12, bk=42, sx=0.97, sy=1.04),
    "land": _pose(fs=38, fe=28, bs=28, be=28, lean=16, fh=42, fk=76, bh=38, bk=74, sx=1.05, sy=0.92),
    "fall": _pose(fs=124, fe=20, bs=146, be=22, lean=-56, head=-18, fh=50, fk=10, bh=28, bk=22),
    "lying": _pose(fs=150, fe=10, bs=170, be=10, lean=-90, head=0, fh=90, fk=0, bh=84, bk=6),
    "embrace": _pose(fs=74, fe=70, bs=80, be=76, lean=8, head=6),
    "talk": _pose(fs=32, fe=56, bs=-16, be=12, head=-3),
    "determined": _pose(fs=26, fe=116, bs=-20, be=20, lean=5, fh=9, bh=-11),
    "give": _pose(fs=72, fe=8, bs=-16, be=12, lean=7),
    "freeze": _pose(fs=38, fe=48, bs=34, be=42, lean=-5, head=-5),
    "step_back": _pose(fs=48, fe=38, bs=28, be=28, lean=-10, fh=-10, bh=-28, bk=10),
}

GAIT = {
    "walk": {"hip": 22, "knee": 28, "arm": 24, "elbow": 18, "lean": 3, "bob": 0.008, "stride": 0.3},
    "run": {"hip": 40, "knee": 70, "arm": 50, "elbow": 76, "lean": 14, "bob": 0.022, "stride": 0.5},
}


def path_names(character_id: str) -> list[str]:
    """The figure's pen paths, in drawing order (fixed per character)."""
    b = CAST.get(character_id, CAST["b9_ben"])
    names = ["head"]
    if b.get("hair"):
        names.append("hair")
    names += ["eye_f", "eye_b", "brow_f", "brow_b", "mouth", "body", "arm_b", "arm_f", "leg_b", "leg_f"]
    if b.get("accessory") == "glasses":
        names += ["glasses_f", "glasses_b"]
    elif b.get("accessory") == "tie":
        names.append("tie")
    return names


def _limb(a, b, c, n: int = 8) -> list[tuple[float, float]]:
    p1 = sketch.lerp_pt(a, b, 0.84)
    p2 = sketch.lerp_pt(b, c, 0.16)
    return [a] + sketch.quad(p1, b, p2, n) + [c]


def strokes(st: CharacterState, fmt: str) -> list[Stroke]:
    """The figure's paths for its current state (design units), in `path_names` order."""
    bible = CAST.get(st.character_id, CAST["b9_ben"])
    prop = proportions(st.character_id, fmt)
    sk = solve_skeleton(st.pose, prop, st.x, st.y, st.scale, st.facing, st.grounded)
    for limb, (target, w) in st.ik.items():
        apply_hand_ik(sk, prop, limb, target, w)
    H = prop.height * st.scale
    lw = H * LINE_W
    amp = H * 0.0018
    step = max(3.0, H * 0.012)
    seed = sketch.seed_of(st.ref, st.character_id)
    j = sk.joints
    f = sk.facing
    gid = st.ref
    out: dict[str, Stroke] = {}

    def add(name: str, pts, width: float = lw, color: str = INK, pace: float = 1.0, kind: str = "line") -> None:
        out[name] = Stroke(gid, list(pts), width, color, kind, pace, meta={"seed": seed + len(out) * 17})

    hx, hy = j["head"]
    r = prop.head_r * H
    add("head", pen.loop(hx, hy, r, r * 1.02, seed + 1, amp * 1.4, start_deg=-110), pace=1.15)
    hair = bible.get("hair")
    if hair == "bob":
        add("hair", pen.organic(sketch.arc(hx, hy - r * 0.05, r * 1.12, r * 1.1, 160, 380, 22), seed + 2, amp, step))
    elif hair == "flat":
        add("hair", pen.organic([(hx - r * 0.95, hy - r * 0.35), (hx - r * 0.2, hy - r * 0.62), (hx + f * r * 0.5, hy - r * 0.5),
                                 (hx + r * 0.95, hy - r * 0.32)], seed + 2, amp, step))
    elif hair == "tuft":
        add("hair", pen.organic(sketch.quad((hx - r * 0.1, hy - r * 0.98), (hx - r * 0.2, hy - r * 1.4), (hx + r * 0.3, hy - r * 1.32), 10),
                                seed + 2, amp * 0.6, step * 0.6))
    elif hair == "bun":
        add("hair", pen.loop(hx - f * r * 0.15, hy - r * 1.18, r * 0.3, r * 0.24, seed + 2, amp * 0.6, start_deg=90))

    _face(add, st.face, hx, hy, r, f, lw * FACE_W, amp)

    # the body starts just under the head loop, on the line towards the chest
    cx, cy = j["chest"]
    dd = math.hypot(cx - hx, cy - hy) or 1.0
    neck = (hx + (cx - hx) / dd * r * 1.06, hy + (cy - hy) / dd * r * 1.06)
    add("body", pen.organic([neck, sketch.lerp_pt(neck, j["pelvis"], 0.5), j["pelvis"]], seed + 5, amp, step))
    for limb in ("b", "f"):
        add(f"arm_{limb}", pen.organic(_limb(j[f"{limb}_shoulder"], j[f"{limb}_elbow"], j[f"{limb}_hand"]), seed + 6 + (limb == "f"),
                                      amp, step), pace=0.9)
    for limb in ("b", "f"):
        foot = j[f"{limb}_foot"]
        toe = j[f"{limb}_toe"]
        toe = sketch.lerp_pt(foot, toe, 0.8)
        add(f"leg_{limb}", pen.organic(_limb(j[f"{limb}_hip"], j[f"{limb}_knee"], foot) + [toe], seed + 8 + (limb == "f"),
                                      amp, step), pace=0.9)
    acc = bible.get("accessory")
    if acc == "glasses":
        cx = hx + f * r * 0.3
        sp = r * 0.34 * (1 - 0.35 * abs(f))
        for name, ex in (("glasses_f", cx + sp / 2), ("glasses_b", cx - sp / 2)):
            add(name, pen.loop(ex, hy - r * 0.06, r * 0.19, r * 0.18, seed + 12 + len(name), amp * 0.4, start_deg=-80, step=3.0),
                width=lw * 0.75)
    elif acc == "tie":
        cx, cy = j["chest"]
        px, py = j["pelvis"]
        mid = sketch.lerp_pt((cx, cy), (px, py), 0.38)
        w = H * 0.02
        add("tie", pen.organic([(cx - w * 0.5, cy + H * 0.012), (mid[0] - w, mid[1]), (mid[0], mid[1] + w * 2),
                                (mid[0] + w, mid[1]), (cx + w * 0.5, cy + H * 0.012)], seed + 14, amp * 0.5, step * 0.5),
            width=lw * 0.85, color=RED)
    names = path_names(st.character_id)
    return [out[n] for n in names if n in out]


def _face(add, fc: FaceState, hx: float, hy: float, r: float, f: float, lw: float, amp: float) -> None:
    side = abs(f)
    cx = hx + f * r * 0.3
    sp = r * 0.34 * (1 - 0.35 * side)
    ey = hy - r * 0.02
    eh = r * 0.13 * max(0.1, fc.eye_open) * (1 - 0.6 * fc.happy_eyes)
    gx, gy = fc.pupil_dx * r * 0.06, fc.pupil_dy * r * 0.05
    for name, ex in (("eye_f", cx + sp / 2), ("eye_b", cx - sp / 2)):
        if fc.happy_eyes > 0.5:
            add(name, sketch.arc(ex, ey + r * 0.05, r * 0.1, r * 0.09, 200, 340, 8), lw, kind="mark")
        elif fc.eye_open < 0.2:
            add(name, [(ex - r * 0.09, ey), (ex + r * 0.09, ey)], lw, kind="mark")
        else:
            # a dot eye: a tiny vertical pen tick, thick enough to read as a dot
            add(name, [(ex + gx, ey + gy - eh / 2), (ex + gx + r * 0.008, ey + gy + eh / 2)], lw * 2.3, kind="mark")
    by = ey - r * 0.36 - fc.brow_y * r * 0.12
    bl = r * 0.085
    for name, ex, ang, inner in (("brow_f", cx + sp / 2, fc.brow_r, -1), ("brow_b", cx - sp / 2, fc.brow_l, 1)):
        a = math.radians(ang)
        dx, dy = math.cos(a) * bl, math.sin(a) * bl
        # a short arc: the middle sits a little higher, so a calm brow reads as a brow, not a dash
        mid = (ex, by - r * 0.025)
        add(name, sketch.quad((ex - inner * dx, by - dy), mid, (ex + inner * dx, by + dy), 6), lw * 0.85, kind="mark")
    mo = fc.mouth_open
    mx, my = cx + f * r * 0.04, hy + r * 0.42
    w = r * 0.32 * fc.mouth_width
    c = fc.mouth_curve
    L = (mx - w / 2, my - c * r * 0.05)
    R = (mx + w / 2, my - c * r * 0.05)
    skew = fc.mouth_skew * 12
    if mo > 0.08:
        up = sketch.quad(L, (mx, my + c * r * 0.1 - mo * r * 0.04), R, 8)
        lo = sketch.quad(R, (mx, my + c * r * 0.1 + mo * r * 0.32), L, 8)
        add("mouth", sketch.rotate(up + lo[1:], skew, (mx, my)), lw, kind="mark")
    else:
        add("mouth", sketch.rotate(sketch.quad(L, (mx, my + c * r * 0.16), R, 9), skew, (mx, my)), lw, kind="mark")
