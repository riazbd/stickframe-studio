"""B4 characters: original round white-headed figures with compact white gloves.

Grammar (independent of B1): plain circular white head with restrained cel shade, tiny black
oval eyes and a short minimal mouth, single black-line torso and stick limbs (heavier than B1),
compact rounded white cartoon gloves outlined black with a readable thumb, attached at the
wrist, and small dark feet. Roles differ by hair/headwear and posture, not by clothing.
"""
from __future__ import annotations

import math

from ...animation.rig import far_arm_visibility, Pose, RigProportions, apply_hand_ik, make_pose, solve_skeleton
from ...animation.state import CharacterState, FaceState
from ...rendering import sketch
from ...rendering.canvas import Canvas
from .color_palette import CONTOUR, GLOVE_SHADE, GLOVE_WHITE, HEAD_SHADE, HEAD_WHITE, LIMB

CAST: dict[str, dict] = {
    "b4_rowan": {"name": "Rowan", "role": "protagonist", "hair": "messy", "hair_color": "#2b2420", "height": 1.0,
                 "notes": "Short messy dark hair. Default survival-story protagonist."},
    "b4_mara": {"name": "Mara", "role": "companion", "hair": "bob", "hair_color": "#5a2e24", "height": 0.97,
                "notes": "Auburn bob framing the face."},
    "b4_eli": {"name": "Eli", "role": "younger sibling / friend", "hair": "hood", "hair_color": "#5d6577", "height": 0.9,
               "notes": "Grey hood up; smaller build."},
    "b4_officer": {"name": "Officer Hale", "role": "authority figure", "hair": "cap", "hair_color": "#1f2a44", "height": 1.04,
                   "notes": "Navy peaked cap."},
    "b4_stranger": {"name": "The Stranger", "role": "threat / unknown figure", "hair": "hat", "hair_color": "#1a1a1f", "height": 1.12,
                    "notes": "Tall, wide-brim hat shading the eyes. Unsettling stillness; reserved for threat beats."},
    "b4_kid": {"name": "Pell", "role": "child", "hair": "messy", "hair_color": "#6b4a2f", "height": 0.68, "head_scale": 1.2,
               "notes": "Child proportions."},
}

LIMB_W = 0.0105
HEAD_LINE = 0.0095
ARM_HIDE_CLEARANCE = 0.035  # side view: the far arm within this of the torso is behind the body
BASE_HEIGHT = {"short": 560.0, "long": 450.0}


def proportions(character_id: str, fmt: str) -> RigProportions:
    b = CAST.get(character_id, CAST["b4_rowan"])
    hs = b.get("head_scale", 1.0)
    p = RigProportions(height=BASE_HEIGHT.get(fmt, 560.0) * b.get("height", 1.0), head_r=0.125 * hs, neck=0.028,
                       spine=0.27, upper_arm=0.15, forearm=0.145, thigh=0.205, shin=0.2, foot=0.04, hand_r=0.032,
                       shoulder_drop=0.03, shoulder_spread=0.028, hip_spread=0.02)
    if hs > 1.1:
        p.spine, p.thigh, p.shin, p.upper_arm, p.forearm = 0.24, 0.185, 0.18, 0.135, 0.125
    return p


# Restrained, tense B4 pose library (independent from B1).
POSES: dict[str, Pose] = {
    "stand": make_pose(fs=6, fe=10, bs=-6, be=10, fh=2, fk=2, bh=-2, bk=2),
    "idle": make_pose(fs=4, fe=14, bs=-5, be=12, fh=3, fk=3, bh=-3, bk=3, lean=3, head=4),
    "cautious": make_pose(fs=24, fe=40, bs=12, be=36, lean=9, head=6, fh=10, fk=10, bh=-8, bk=8),
    "think": make_pose(fs=26, fe=118, bs=20, be=80, head=-4),
    "point": make_pose(fs=82, fe=2, bs=-8, be=14, lean=3),
    "reach": make_pose(fs=60, fe=10, bs=14, be=26, lean=10, fh=10, fk=6, bh=-10, bk=4),
    "hold": make_pose(fs=36, fe=64, bs=30, be=66, lean=3),
    "aim": make_pose(fs=86, fe=0, bs=56, be=40, lean=4),
    "push": make_pose(fs=78, fe=14, bs=72, be=20, lean=18, fh=18, fk=10, bh=-24, bk=6),
    "pull": make_pose(fs=66, fe=24, bs=60, be=30, lean=-14, fh=18, fk=14, bh=-10, bk=18),
    "wave": make_pose(fs=130, fe=30, bs=-6, be=10),
    "celebrate": make_pose(fs=140, fe=10, bs=150, be=12, head=-6),
    "shrug": make_pose(fs=24, fe=80, bs=22, be=80, head=8),
    "cower": make_pose(fs=110, fe=118, bs=100, be=110, lean=-10, head=14, fh=16, fk=34, bh=0, bk=30, crouch=0.05),
    "freeze": make_pose(fs=14, fe=20, bs=10, be=18, lean=-3, head=-2, fh=2, bh=-2),
    "slump": make_pose(fs=-2, fe=4, bs=4, be=4, lean=18, head=22, fk=6, bk=6),
    "lean_in": make_pose(fs=18, fe=34, bs=6, be=24, lean=14, head=8),
    "react": make_pose(fs=50, fe=56, bs=58, be=44, lean=-12, head=-8, fh=8, fk=4, bh=-14, bk=6),
    "step_back": make_pose(fs=40, fe=50, bs=26, be=40, lean=-10, fh=-6, bh=-26, bk=10),
    "sit": make_pose(fs=28, fe=44, bs=20, be=42, fh=86, fk=88, bh=82, bk=86),
    "crouch": make_pose(fs=46, fe=20, bs=24, be=40, lean=30, head=8, fh=58, fk=106, bh=18, bk=94),
    "hide": make_pose(fs=60, fe=80, bs=40, be=90, lean=26, head=4, fh=70, fk=120, bh=30, bk=110),
    "jump_prep": make_pose(fs=-30, fe=20, bs=-34, be=20, lean=18, fh=40, fk=74, bh=36, bk=72, sx=1.04, sy=0.94),
    "jump_air": make_pose(fs=130, fe=20, bs=120, be=24, fh=28, fk=60, bh=-10, bk=40, sx=0.97, sy=1.04),
    "land": make_pose(fs=34, fe=34, bs=26, be=34, lean=14, fh=40, fk=72, bh=36, bk=70, sx=1.05, sy=0.92),
    "fall": make_pose(fs=110, fe=24, bs=134, be=24, lean=-52, head=-16, fh=46, fk=12, bh=26, bk=22),
    "lying": make_pose(fs=176, fe=4, bs=184, be=6, lean=-90, fh=90, fk=0, bh=86, bk=4),  # arms along the body, on the bed
    "embrace": make_pose(fs=70, fe=74, bs=76, be=76, lean=6, head=6),
    "talk": make_pose(fs=24, fe=50, bs=-4, be=12),
    "determined": make_pose(fs=20, fe=96, bs=-16, be=20, lean=5),
    "give": make_pose(fs=66, fe=10, bs=-6, be=12, lean=6),
}

GAIT = {
    "walk": {"hip": 20, "knee": 26, "arm": 18, "elbow": 24, "lean": 5, "bob": 0.008, "stride": 0.28},
    "run": {"hip": 40, "knee": 72, "arm": 46, "elbow": 80, "lean": 18, "bob": 0.026, "stride": 0.52},
}


def _limb(a, b, c, n: int = 8):
    p1 = sketch.lerp_pt(a, b, 0.86)
    p2 = sketch.lerp_pt(b, c, 0.14)
    return [a] + sketch.quad(p1, b, p2, n) + [c]


# Phone-size readability: eyes and gloves were too small next to the large head.
EYE_W, EYE_H = 0.082, 0.125
GLOVE_R = 0.04


def _glove(cv: Canvas, hand, elbow, H: float, facing: float, op: float, closed: bool = False) -> None:
    """Compact rounded white glove oriented along the forearm, thumb on the top side."""
    ang = math.degrees(math.atan2(hand[1] - elbow[1], hand[0] - elbow[0]))
    r = H * GLOVE_R
    cx, cy = hand[0] + math.cos(math.radians(ang)) * r * 0.55, hand[1] + math.sin(math.radians(ang)) * r * 0.55
    palm = sketch.rotate(sketch.ellipse_pts(cx, cy, r * 1.05, r * (0.8 if closed else 0.88), 22), ang, (cx, cy))
    side = -1 if facing >= 0 else 1
    thumb_a = math.radians(ang + side * 70)
    tcx, tcy = cx + math.cos(thumb_a) * r * 0.78, cy + math.sin(thumb_a) * r * 0.78
    thumb = sketch.rotate(sketch.ellipse_pts(tcx, tcy, r * 0.42, r * 0.3, 14), ang + side * 55, (tcx, tcy))
    lw = H * 0.0055
    cv.polygon(thumb, fill=GLOVE_WHITE, stroke=CONTOUR, width=lw, opacity=op)
    cv.polygon(palm, fill=GLOVE_WHITE, stroke=CONTOUR, width=lw, opacity=op)
    # restrained shade on the lower half + cuff
    shade = sketch.rotate(sketch.arc(cx, cy, r * 0.9, r * 0.7, 20, 160, 10), ang, (cx, cy))
    cv.polygon(shade + [shade[0]], fill=GLOVE_SHADE, opacity=op * 0.6)
    ca = math.radians(ang)
    wx, wy = hand[0] - math.cos(ca) * r * 0.1, hand[1] - math.sin(ca) * r * 0.1
    nx, ny = -math.sin(ca) * r * 0.55, math.cos(ca) * r * 0.55
    cv.ink([(wx - nx, wy - ny), (wx + nx, wy + ny)], CONTOUR, lw * 1.1, opacity=op, taper=0.0)
    if not closed:
        for k in (-0.3, 0.05, 0.4):
            fx = cx + math.cos(ca) * r * 0.55 + nx * k * 0.9
            fy = cy + math.sin(ca) * r * 0.55 + ny * k * 0.9
            cv.ink([(fx, fy), (fx + math.cos(ca) * r * 0.28, fy + math.sin(ca) * r * 0.28)], CONTOUR, lw * 0.55, opacity=op * 0.8, taper=0.3)


def draw_grip(cv: Canvas, st: CharacterState, limb: str, fmt: str) -> None:
    """Closed glove drawn over a held prop's handle so the grip reads (thumb wraps the object)."""
    prop = proportions(st.character_id, fmt)
    sk = solve_skeleton(st.pose, prop, st.x, st.y, st.scale, st.facing, st.grounded)
    for lb, (target, w) in st.ik.items():
        apply_hand_ik(sk, prop, lb, target, w)
    j = sk.joints
    _glove(cv, j[f"{limb}_hand"], j[f"{limb}_elbow"], prop.height * st.scale, sk.facing, st.opacity, closed=True)


def draw(cv: Canvas, st: CharacterState, fmt: str, light_dir: float = -1.0) -> None:
    b = CAST.get(st.character_id, CAST["b4_rowan"])
    prop = proportions(st.character_id, fmt)
    sk = solve_skeleton(st.pose, prop, st.x, st.y, st.scale, st.facing, st.grounded)
    for limb, (target, w) in st.ik.items():
        apply_hand_ik(sk, prop, limb, target, w)
    H = prop.height * st.scale
    lw = H * LIMB_W
    op = st.opacity
    j = sk.joints
    f = sk.facing
    side = abs(f)

    if st.grounded and st.shadow:
        gx = (j["f_foot"][0] + j["b_foot"][0]) / 2
        gy = max(j["f_foot"][1], j["b_foot"][1]) + H * 0.01
        lift = st.pose.get("lift", 0)
        cv.ellipse(gx, gy, H * 0.11 * (1 - lift), H * 0.016, fill="#05060a", opacity=0.38 * op * (1 - lift))

    def arm(limb: str, o: float = 1.0):
        cv.ink(_limb(j[f"{limb}_shoulder"], j[f"{limb}_elbow"], j[f"{limb}_hand"]), LIMB, lw, opacity=op * o, taper=0.0)
        _glove(cv, j[f"{limb}_hand"], j[f"{limb}_elbow"], H, f, op * o, closed=st.pose.get(f"{limb}e", 0) > 100)

    def leg(limb: str, o: float = 1.0):
        cv.ink(_limb(j[f"{limb}_hip"], j[f"{limb}_knee"], j[f"{limb}_foot"]), LIMB, lw, opacity=op * o, taper=0.0)
        fx, fy = j[f"{limb}_foot"]
        tx, ty = j[f"{limb}_toe"]
        cv.ellipse((fx + tx) / 2, (fy + ty) / 2 - H * 0.004, max(prop.foot * H * 0.7, H * 0.024), H * 0.014, fill=LIMB, opacity=op)

    front_view = side < 0.35
    if b.get("hair") == "hood":
        hx, hy = j["head"]
        r = prop.head_r * H
        cv.ellipse(hx - f * r * 0.12, hy - r * 0.05, r * 1.28, r * 1.26, fill=b["hair_color"], stroke=CONTOUR, width=H * HEAD_LINE, opacity=op)
    if not front_view:
        vis = far_arm_visibility(sk, "b", H * ARM_HIDE_CLEARANCE) if side > 0.6 else 1.0
        if vis > 0.02:
            arm("b", 0.95 * vis)
        leg("b", 0.95)
    else:
        leg("b")
    cv.ink([j["pelvis"], j["chest"]], LIMB, lw * 1.05, opacity=op, taper=0.0)
    leg("f")
    if front_view:
        arm("b")

    hx, hy = j["head"]
    r = prop.head_r * H
    # the neck: without it the head floated above the body as a separate ball (owner: "figures looking weird")
    cv.ink([j["chest"], (hx, hy)], LIMB, lw * 1.05, opacity=op, taper=0.0)
    head = sketch.ellipse_pts(hx, hy, r, r, 44)
    cv.polygon(head, fill=HEAD_WHITE, opacity=op)
    # restrained cel-shade crescent on the side away from the key light
    sd = 1.0 if (-light_dir if light_dir else -f) >= 0 else -1.0  # +1: shade on the right side
    a_start, a_end = (-50, 130) if sd > 0 else (50, 230)
    shade_outer = sketch.arc(hx, hy, r * 0.98, r * 0.98, a_start, a_end, 16)
    inner = [(x - sd * r * 0.22, y - r * 0.08) for x, y in reversed(shade_outer)]
    cv.polygon(shade_outer + inner, fill=HEAD_SHADE, opacity=op * 0.75)
    cv.ellipse(hx, hy, r, r, stroke=CONTOUR, width=H * HEAD_LINE, opacity=op)
    _headwear(cv, b, hx, hy, r, f, H, op)
    _face(cv, st.face, hx, hy, r, f, H, op, st.talking, b)
    arm("f")


def _headwear(cv: Canvas, b: dict, hx, hy, r, f, H, op):
    hair = b.get("hair")
    col = b.get("hair_color", "#2b2420")
    lw = H * HEAD_LINE * 0.9
    if hair == "messy":
        # one hair cap with a ragged fringe (four separate spikes read as a crown of horns)
        ox = hx - f * r * 0.06
        outer = sketch.arc(ox, hy - r * 0.02, r * 1.05, r * 1.05, 198, 342, 26)
        x0, y0 = outer[-1]
        x1, y1 = outer[0]
        fringe = []
        n = 7
        for i in range(1, n):
            u = i / n
            x = x0 + (x1 - x0) * u
            low = 0.28 + 0.2 * (u if f < 0 else 1 - u)  # the fringe dips toward the side the face looks to
            y = hy - r * (low if i % 2 else low + 0.22)
            fringe.append((x, y))
        cv.polygon(outer + fringe, fill=col, stroke=CONTOUR, width=lw * 0.7, opacity=op)
    elif hair == "bob":
        outer = sketch.arc(hx, hy - r * 0.04, r * 1.12, r * 1.12, 160, 380, 26)
        inner = sketch.arc(hx + f * r * 0.15, hy + r * 0.1, r * 0.85, r * 0.75, 380, 160, 20)
        cv.polygon(outer + [(hx + r * 1.1, hy + r * 0.45)] + inner + [(hx - r * 1.1, hy + r * 0.45)], fill=col, stroke=CONTOUR, width=lw * 0.8, opacity=op)
    elif hair == "cap":
        crown = sketch.arc(hx, hy - r * 0.25, r * 1.02, r * 0.78, 180, 360, 18)
        cv.polygon(crown + [(hx + r * 1.02, hy - r * 0.25)], fill=col, stroke=CONTOUR, width=lw, opacity=op)
        vis = [(hx + f * r * 0.2, hy - r * 0.32), (hx + f * r * 1.35, hy - r * 0.22), (hx + f * r * 1.25, hy - r * 0.12), (hx, hy - r * 0.2)]
        cv.polygon(vis, fill="#11141d", stroke=CONTOUR, width=lw * 0.8, opacity=op)
        cv.ellipse(hx, hy - r * 0.7, r * 0.16, r * 0.1, fill="#d9b24c", opacity=op)
    elif hair == "hat":
        cv.polygon(sketch.ellipse_pts(hx, hy - r * 0.05, r * 1.0, r * 0.98, 30)[18:33] + [(hx + r, hy - r * 0.2)], fill="#000000", opacity=op * 0.35)
        brim = sketch.ellipse_pts(hx, hy - r * 0.42, r * 1.75, r * 0.26, 30)
        cv.polygon(brim, fill=col, stroke=CONTOUR, width=lw, opacity=op)
        crown = [(hx - r * 0.85, hy - r * 0.45), (hx - r * 0.72, hy - r * 1.35), (hx + r * 0.72, hy - r * 1.35), (hx + r * 0.85, hy - r * 0.45)]
        cv.polygon(crown, fill=col, stroke=CONTOUR, width=lw, opacity=op)
        cv.polygon([(hx - r * 0.83, hy - r * 0.62), (hx + r * 0.83, hy - r * 0.62), (hx + r * 0.84, hy - r * 0.5), (hx - r * 0.84, hy - r * 0.5)], fill="#7a2a24", opacity=op)


def _face(cv: Canvas, fc: FaceState, hx, hy, r, f, H, op, talking: float, b: dict) -> None:
    side = abs(f)
    cx = hx + f * r * 0.3
    sp = r * 0.4 * (1 - 0.3 * side)
    ey = hy - r * 0.03 + (r * 0.08 if b.get("hair") == "hat" else 0)
    ew = r * EYE_W * fc.eye_scale
    eh = r * EYE_H * fc.eye_scale * max(0.1, fc.eye_open) * (1 - 0.5 * fc.happy_eyes)
    gx, gy = fc.pupil_dx * r * 0.06, fc.pupil_dy * r * 0.05
    lw = H * 0.0055
    for ex in (cx - sp / 2, cx + sp / 2):
        if fc.eye_open < 0.2:
            cv.ink([(ex - ew * 1.4, ey), (ex + ew * 1.4, ey)], CONTOUR, lw, opacity=op, taper=0.2)
        else:
            cv.ellipse(ex + gx, ey + gy, ew, eh, fill=CONTOUR, opacity=op)
            # a small catch-light keeps the eyes alive at phone size
            cv.ellipse(ex + gx - ew * 0.3, ey + gy - eh * 0.35, ew * 0.32, ew * 0.32, fill="#f4f1ea", opacity=op * 0.9)
    if abs(fc.brow_l) > 6 or fc.brow_y > 0.18:
        by = ey - r * 0.2 - fc.brow_y * r * 0.08
        bl = r * 0.1
        for ex, ang, inner in ((cx - sp / 2, fc.brow_l, 1), (cx + sp / 2, fc.brow_r, -1)):
            a = math.radians(ang)
            cv.ink([(ex - inner * math.cos(a) * bl, by - math.sin(a) * bl), (ex + inner * math.cos(a) * bl, by + math.sin(a) * bl)],
                   CONTOUR, lw * 0.75, opacity=op * 0.9, taper=0.3)
    mo = max(fc.mouth_open, talking * 0.4)
    mx, my = cx + f * r * 0.02, hy + r * 0.36
    w = r * 0.27 * fc.mouth_width
    c = fc.mouth_curve
    if mo > 0.1:
        cv.ellipse(mx, my + r * 0.02, w * 0.45, r * 0.05 + mo * r * 0.1, fill="#2a1d1f", stroke=CONTOUR, width=lw * 0.6, opacity=op)
    else:
        pts = sketch.rotate(sketch.quad((mx - w / 2, my - c * r * 0.03), (mx, my + c * r * 0.1), (mx + w / 2, my - c * r * 0.03), 8),
                            fc.mouth_skew * 10, (mx, my))
        cv.ink(pts, CONTOUR, lw * 0.9, opacity=op, taper=0.3)
    if "sweat" in fc.extras:
        sx = hx + (r * 0.95 if f <= 0 else -r * 0.95) if side > 0.3 else hx + r * 0.95
        cv.ellipse(sx, hy - r * 0.42, r * 0.06, r * 0.1, fill="#9cc8e6", stroke=CONTOUR, width=lw * 0.5, opacity=op * 0.9)
