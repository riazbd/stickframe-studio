"""B1 characters: original slender line-art stick figures.

Grammar (independent of B4): modest round paper-filled head, single thin inked torso and
limbs, small oval hands and feet, ~4.3 heads tall, close-set vertical oval eyes,
expressive brows and a strongly shaped mouth. Identity comes from hair and one accent.
"""
from __future__ import annotations

import math

from ...animation.rig import far_arm_visibility, Pose, RigProportions, apply_hand_ik, make_pose, solve_skeleton
from ...animation.state import CharacterState, FaceState
from ...rendering import sketch
from ...rendering.canvas import Canvas, mix
from .color_palette import BLUSH, INK, MARKER, PAPER, SWEAT

CAST: dict[str, dict] = {
    "b1_pip": {"name": "Pip", "role": "curious everyday hero", "hair": "cowlick", "accessory": None,
               "accent": MARKER["red"], "height": 1.0, "head_scale": 1.0,
               "notes": "Single curled cowlick. Default protagonist for what-if stories."},
    "b1_juno": {"name": "Juno", "role": "quick-thinking friend", "hair": "ponytail", "accessory": "scarf",
                "accent": MARKER["yellow"], "height": 0.96, "head_scale": 1.0,
                "notes": "High ponytail with follow-through sway, yellow scarf."},
    "b1_theo": {"name": "Theo", "role": "skeptic / scientist", "hair": "spiky", "accessory": "glasses",
                "accent": MARKER["blue"], "height": 1.04, "head_scale": 0.98,
                "notes": "Spiky hair and round glasses."},
    "b1_ada": {"name": "Ada", "role": "mentor / expert", "hair": "bun", "accessory": "tie",
               "accent": MARKER["green"], "height": 1.0, "head_scale": 1.0,
               "notes": "Top bun and a green tie."},
    "b1_kit": {"name": "Kit", "role": "child", "hair": "tuft", "accessory": None,
               "accent": MARKER["orange"], "height": 0.68, "head_scale": 1.25,
               "notes": "Child proportions: shorter body, larger head."},
}

LINE_W = 0.0058       # limb ink width as fraction of height
HEAD_LINE_W = 0.0052
ARM_HIDE_CLEARANCE = 0.035  # side view: the far arm within this of the torso is behind the body
BASE_HEIGHT = {"short": 600.0, "long": 540.0}  # = TRAITS.char_height


def proportions(character_id: str, fmt: str) -> RigProportions:
    bible = CAST.get(character_id, CAST["b1_pip"])
    hs = bible.get("head_scale", 1.0)
    p = RigProportions(height=BASE_HEIGHT.get(fmt, 600.0) * bible.get("height", 1.0),
                       head_r=0.118 * hs, neck=0.03, spine=0.28, upper_arm=0.155, forearm=0.15,
                       thigh=0.21, shin=0.21, foot=0.045, hand_r=0.02, shoulder_drop=0.035,
                       shoulder_spread=0.03, hip_spread=0.022)
    if hs > 1.1:  # child: shorter limbs relative to head
        p.spine, p.thigh, p.shin, p.upper_arm, p.forearm = 0.25, 0.19, 0.19, 0.14, 0.13
    return p


# Exaggerated B1 pose library (independent from B4's restrained library).
POSES: dict[str, Pose] = {
    "stand": make_pose(fs=10, fe=8, bs=-10, be=8, fh=3, fk=2, bh=-3, bk=2),
    "idle": make_pose(fs=6, fe=12, bs=-8, be=10, fh=4, fk=3, bh=-4, bk=2, head=-3),
    "think": make_pose(fs=32, fe=128, bs=26, be=92, head=-10, lean=-4),
    "point": make_pose(fs=88, fe=0, bs=-14, be=16, lean=5, fh=8, bh=-6),
    "reach": make_pose(fs=72, fe=6, bs=28, be=24, lean=14, fh=14, fk=6, bh=-16, bk=4),
    "hold": make_pose(fs=46, fe=62, bs=40, be=66, lean=2),
    "push": make_pose(fs=82, fe=12, bs=76, be=18, lean=22, fh=22, fk=12, bh=-28, bk=6),
    "pull": make_pose(fs=72, fe=22, bs=66, be=28, lean=-20, fh=24, fk=18, bh=-12, bk=22),
    "wave": make_pose(fs=152, fe=24, bs=-10, be=10, head=-4),
    "celebrate": make_pose(fs=160, fe=-8, bs=196, be=8, head=-12, lean=-6),
    "shrug": make_pose(fs=36, fe=96, bs=34, be=96, head=12),
    "cower": make_pose(fs=122, fe=112, bs=112, be=104, lean=-14, head=12, fh=12, fk=26, bh=-4, bk=24, crouch=0.04),
    "slump": make_pose(fs=-4, fe=2, bs=6, be=2, lean=24, head=28, fk=6, bk=6),
    "lean_in": make_pose(fs=20, fe=30, bs=-6, be=12, lean=16, head=10),
    "react": make_pose(fs=64, fe=46, bs=78, be=34, lean=-18, head=-12, fh=12, fk=4, bh=-20, bk=6),
    "sit": make_pose(fs=34, fe=42, bs=24, be=40, fh=88, fk=88, bh=84, bk=86),
    "crouch": make_pose(fs=56, fe=4, bs=20, be=30, lean=38, head=10, fh=62, fk=112, bh=20, bk=96),
    "jump_prep": make_pose(fs=-42, fe=22, bs=-48, be=22, lean=22, fh=48, fk=84, bh=42, bk=82, sx=1.06, sy=0.92),
    "jump_air": make_pose(fs=162, fe=12, bs=150, be=14, lean=-4, fh=32, fk=72, bh=-12, bk=44, sx=0.95, sy=1.07),
    "land": make_pose(fs=40, fe=30, bs=30, be=30, lean=18, fh=44, fk=78, bh=40, bk=76, sx=1.08, sy=0.88),
    "fall": make_pose(fs=128, fe=20, bs=150, be=24, lean=-58, head=-20, fh=52, fk=10, bh=30, bk=24),
    "lying": make_pose(fs=150, fe=10, bs=170, be=10, lean=-90, head=0, fh=90, fk=0, bh=84, bk=6),
    "embrace": make_pose(fs=76, fe=72, bs=82, be=78, lean=8, head=6),
    "talk": make_pose(fs=34, fe=58, bs=-6, be=12, head=-4),
    "determined": make_pose(fs=28, fe=118, bs=-22, be=22, lean=6, fh=10, bh=-12),
    "give": make_pose(fs=74, fe=8, bs=-10, be=12, lean=8),
    "freeze": make_pose(fs=40, fe=50, bs=36, be=44, lean=-6, head=-6),
    "step_back": make_pose(fs=50, fe=40, bs=30, be=30, lean=-12, fh=-10, bh=-30, bk=10),
}

# Walk/run gait amplitudes (B1: bouncy, expressive).
GAIT = {
    "walk": {"hip": 26, "knee": 34, "arm": 30, "elbow": 22, "lean": 4, "bob": 0.012, "stride": 0.32},
    "run": {"hip": 44, "knee": 78, "arm": 58, "elbow": 82, "lean": 16, "bob": 0.03, "stride": 0.55},
}


def _limb(a, b, c, n: int = 10) -> list[tuple[float, float]]:
    """Joint with a small rounded bend (hand-drawn limbs never have hard corners)."""
    p1 = sketch.lerp_pt(a, b, 0.82)
    p2 = sketch.lerp_pt(b, c, 0.18)
    return [a] + sketch.quad(p1, b, p2, n) + [c]


def _ink(cv: Canvas, pts, w, seed, boil, amp, opacity=1.0, color=INK):
    cv.ink(sketch.wobble(pts, amp, seed, boil), color, w, opacity=opacity, taper=0.18, pressure=0.12, pressure_seed=seed % 7)


def draw(cv: Canvas, st: CharacterState, boil: int, fmt: str) -> None:
    bible = CAST.get(st.character_id, CAST["b1_pip"])
    prop = proportions(st.character_id, fmt)
    sk = solve_skeleton(st.pose, prop, st.x, st.y, st.scale, st.facing, st.grounded)
    for limb, (target, w) in st.ik.items():
        apply_hand_ik(sk, prop, limb, target, w)
    H = prop.height * st.scale
    lw = H * LINE_W
    amp = H * 0.0016
    seed = sketch.seed_of(st.ref, st.character_id)
    op = st.opacity
    j = sk.joints
    f = sk.facing
    side = abs(f)

    # ground contact mark (tiny hand-drawn line), only when standing on the ground
    if st.grounded and st.shadow and st.pose.get("lift", 0) < 0.02:
        gx = (j["f_foot"][0] + j["b_foot"][0]) / 2
        gy = max(j["f_foot"][1], j["b_foot"][1]) + H * 0.012
        cv.ink(sketch.wobble([(gx - H * 0.07, gy), (gx + H * 0.07, gy)], amp, seed + 99, boil), INK, lw * 0.6, opacity=0.35 * op, taper=0.6)

    def arm(limb: str, o: float = 1.0):
        pts = _limb(j[f"{limb}_shoulder"], j[f"{limb}_elbow"], j[f"{limb}_hand"])
        _ink(cv, pts, lw, seed + (1 if limb == "f" else 2), boil, amp, op * o)
        hx, hy = j[f"{limb}_hand"]
        r = prop.hand_r * H
        cv.ellipse(hx, hy, r, r * 0.86, fill=PAPER, stroke=INK, width=lw * 0.85, opacity=op * o)

    def leg(limb: str, o: float = 1.0):
        pts = _limb(j[f"{limb}_hip"], j[f"{limb}_knee"], j[f"{limb}_foot"])
        _ink(cv, pts, lw, seed + (3 if limb == "f" else 4), boil, amp, op * o)
        fx, fy = j[f"{limb}_foot"]
        tx, ty = j[f"{limb}_toe"]
        cx, cy = (fx + tx) / 2, (fy + ty) / 2
        rx = max(prop.foot * H * 0.55, prop.hand_r * H * 1.1)
        cv.ellipse(cx, cy - H * 0.004, rx, prop.hand_r * H * 0.72, fill=INK, opacity=op)

    front_view = side < 0.35
    if not front_view:
        vis = far_arm_visibility(sk, "b", H * ARM_HIDE_CLEARANCE) if side > 0.6 else 1.0
        if vis > 0.02:
            arm("b", 0.92 * vis)
        leg("b", 0.92)
    else:
        leg("b")
    # torso
    torso = [j["pelvis"], sketch.lerp_pt(j["pelvis"], j["chest"], 0.5), j["chest"]]
    _ink(cv, torso, lw * 1.05, seed + 5, boil, amp, op)
    acc = bible.get("accessory")
    if acc == "tie":
        cx, cy = j["chest"]
        px, py = j["pelvis"]
        mid = sketch.lerp_pt((cx, cy), (px, py), 0.35)
        w = H * 0.018
        cv.polygon([(cx - w * 0.6, cy + H * 0.01), (cx + w * 0.6, cy + H * 0.01), (mid[0] + w, mid[1]), (mid[0], mid[1] + w * 2), (mid[0] - w, mid[1])],
                   fill=bible["accent"], stroke=INK, width=lw * 0.6, opacity=op)
    leg("f")
    if front_view:
        arm("b")

    # head
    hx, hy = j["head"]
    r = prop.head_r * H
    head_pts = sketch.wobble(sketch.ellipse_pts(hx, hy, r, r * 1.02, 40), amp * 1.2, seed + 6, boil)
    cv.polygon(head_pts, fill=PAPER, opacity=op)
    cv.ink(head_pts, INK, H * HEAD_LINE_W, opacity=op, taper=0.0)
    _hair(cv, bible, hx, hy, r, f, lw, seed, boil, amp, op, st)
    if acc == "scarf":
        nx, ny = j["chest"]
        cv.polygon(sketch.round_rect_pts(nx - r * 0.55, ny - r * 0.12, r * 1.1, r * 0.32, r * 0.14), fill=bible["accent"], stroke=INK, width=lw * 0.6, opacity=op)
        tail = [(nx - f * r * 0.2, ny + r * 0.15), (nx - f * r * 0.45, ny + r * 0.75)]
        cv.ink(tail, bible["accent"], r * 0.18, opacity=op, taper=0.4)
    _face(cv, st.face, hx, hy, r, f, lw, op, st.talking, bible)
    arm("f")


def _hair(cv, bible, hx, hy, r, f, lw, seed, boil, amp, op, st):
    hair = bible.get("hair")
    top = (hx, hy - r)
    if hair == "cowlick":
        pts = sketch.cubic((hx - r * 0.12, hy - r * 0.98), (hx - r * 0.1, hy - r * 1.42), (hx + r * 0.45, hy - r * 1.45), (hx + r * 0.28, hy - r * 1.16), 14)
        _ink(cv, pts, lw * 0.95, seed + 10, boil, amp, op)
    elif hair == "tuft":
        for i, dx in enumerate((-0.18, 0.05, 0.25)):
            pts = sketch.quad((hx + dx * r, hy - r * 0.97), (hx + (dx - 0.05) * r, hy - r * 1.25), (hx + (dx + 0.12) * r, hy - r * 1.3), 6)
            _ink(cv, pts, lw * 0.85, seed + 10 + i, boil, amp, op)
    elif hair == "spiky":
        for i in range(5):
            a = math.radians(-150 + i * 30)
            b0 = (hx + math.cos(a) * r * 0.98, hy + math.sin(a) * r * 0.98)
            b1 = (hx + math.cos(a) * r * 1.32, hy + math.sin(a) * r * 1.32)
            _ink(cv, [b0, b1], lw * 0.9, seed + 10 + i, boil, amp * 0.5, op)
    elif hair == "bun":
        cv.ellipse(hx - f * r * 0.25, hy - r * 1.12, r * 0.3, r * 0.26, fill=INK, opacity=op)
        _ink(cv, sketch.arc(hx, hy, r, r, 200, 340, 14), lw * 1.3, seed + 11, boil, amp, op)
    elif hair == "ponytail":
        _ink(cv, sketch.arc(hx, hy, r * 1.0, r * 1.02, 190, 350, 16), lw * 1.4, seed + 12, boil, amp, op)
        sway = math.sin(st.x * 0.02) * 0.15 - st.pose.get("lean", 0) * 0.01
        base = (hx - f * r * 0.85, hy - r * 0.55)
        tail = sketch.cubic(base, (base[0] - f * r * 0.5, base[1] - r * 0.1), (base[0] - f * r * (0.7 + sway), base[1] + r * 0.6),
                            (base[0] - f * r * (0.45 + sway), base[1] + r * 1.05), 12)
        _ink(cv, tail, lw * 1.6, seed + 13, boil, amp, op)
    if bible.get("accessory") == "glasses":
        eye_cx = hx + f * r * 0.22
        sp = r * 0.34 * (1 - 0.3 * abs(f))
        for ex in (eye_cx - sp / 2, eye_cx + sp / 2):
            cv.ellipse(ex, hy - r * 0.04, r * 0.2, r * 0.2, stroke=INK, width=lw * 0.6, opacity=op)
        cv.line([(eye_cx - sp / 2 + r * 0.2, hy - r * 0.06), (eye_cx + sp / 2 - r * 0.2, hy - r * 0.06)], INK, lw * 0.5, op)


def _face(cv: Canvas, fc: FaceState, hx, hy, r, f, lw, op, talking: float, bible) -> None:
    side = abs(f)
    # Face a little off-centre toward the facing side, eyes large enough to read on a phone (they were 4 px dots at
    # 1080p and pushed to the head's edge, so faces looked blank and lopsided).
    cx = hx + f * r * 0.22
    sp = r * 0.34 * (1 - 0.3 * side)
    ey = hy - r * 0.04
    ew = r * 0.095 * fc.eye_scale
    eh = r * 0.18 * fc.eye_scale * max(0.08, fc.eye_open) * (1 - 0.6 * fc.happy_eyes)
    gx, gy = fc.pupil_dx * r * 0.06, fc.pupil_dy * r * 0.05
    for i, ex in enumerate((cx - sp / 2, cx + sp / 2)):
        ew_i = ew * (0.78 if (side > 0.6 and ((i == 0 and f > 0) or (i == 1 and f < 0))) else 1.0)
        if fc.happy_eyes > 0.5:
            cv.ink(sketch.arc(ex, ey + r * 0.04, ew * 1.5, ew * 1.4, 200, 340, 8), INK, lw * 0.85, opacity=op, taper=0.2)
        elif fc.eye_open < 0.18:
            cv.ink([(ex - ew * 1.3, ey), (ex + ew * 1.3, ey)], INK, lw * 0.85, opacity=op, taper=0.2)
        else:
            cv.ellipse(ex + gx, ey + gy, ew_i, eh, fill=INK, opacity=op)
    # brows: positive angle pushes the inner end down (anger), negative lifts it (worry)
    by = ey - r * 0.26 - fc.brow_y * r * 0.13
    bl = r * 0.13
    for ex, ang, inner in ((cx - sp / 2, fc.brow_l, 1), (cx + sp / 2, fc.brow_r, -1)):
        a = math.radians(ang)
        dx, dy = math.cos(a) * bl, math.sin(a) * bl
        p_in = (ex + inner * dx, by + dy)
        p_out = (ex - inner * dx, by - dy)
        cv.ink([p_out, p_in], INK, lw * 0.8, opacity=op, taper=0.3)
    # mouth (single parametric shape: smooth transitions, never doubled)
    mo = max(fc.mouth_open, talking * 0.55)
    mx, my = cx + f * r * 0.04, hy + r * 0.42
    w = r * 0.36 * fc.mouth_width
    c = fc.mouth_curve
    L = (mx - w / 2, my - c * r * 0.05)
    R = (mx + w / 2, my - c * r * 0.05)
    skew = fc.mouth_skew * 12
    if mo > 0.08:
        up = sketch.quad(L, (mx, my + c * r * 0.12 - mo * r * 0.04), R, 10)
        lo = sketch.quad(R, (mx, my + c * r * 0.12 + mo * r * 0.36), L, 10)
        shape = sketch.rotate(up + lo, skew, (mx, my))
        cv.polygon(shape, fill="#3a2a2e", stroke=INK, width=lw * 0.7, opacity=op)
        if mo > 0.5:
            tongue_c = (mx, my + c * r * 0.08 + mo * r * 0.2)
            cv.ellipse(tongue_c[0], tongue_c[1], w * 0.22, mo * r * 0.06, fill="#e86a6a", opacity=op * 0.9)
    else:
        pts = sketch.rotate(sketch.quad(L, (mx, my + c * r * 0.16), R, 10), skew, (mx, my))
        cv.ink(pts, INK, lw * 0.85, opacity=op, taper=0.35)
    ex_set = set(fc.extras)
    if "blush" in ex_set:
        for ex in (cx - sp / 2 - r * 0.06, cx + sp / 2 + r * 0.06):
            cv.ellipse(ex, hy + r * 0.2, r * 0.12, r * 0.06, fill=BLUSH, opacity=op * 0.55)
    if "sweat" in ex_set:
        sx = hx - f * r * 0.85 if side > 0.3 else hx + r * 0.9
        drop = sketch.cubic((sx, hy - r * 0.62), (sx - r * 0.12, hy - r * 0.38), (sx - r * 0.1, hy - r * 0.25), (sx, hy - r * 0.25), 6) + \
            sketch.cubic((sx, hy - r * 0.25), (sx + r * 0.1, hy - r * 0.25), (sx + r * 0.12, hy - r * 0.38), (sx, hy - r * 0.62), 6)
        cv.polygon(drop, fill=SWEAT, stroke=INK, width=lw * 0.45, opacity=op)
    if "tears" in ex_set:
        for ex in (cx - sp / 2, cx + sp / 2):
            cv.ink([(ex, ey + r * 0.1), (ex - r * 0.02, ey + r * 0.32)], SWEAT, lw * 1.1, opacity=op * 0.9, taper=0.5)
    if "anger" in ex_set:
        ax, ay = hx + r * 0.55 * (1 if f >= 0 else -1), hy - r * 0.62
        for a in (0, 90, 180, 270):
            p = sketch.arc(ax, ay, r * 0.1, r * 0.1, a + 20, a + 70, 4)
            cv.ink(p, MARKER["red"], lw * 0.8, opacity=op)
    if "shock_lines" in ex_set:
        for a in (-140, -90, -40):
            ra = math.radians(a)
            cv.ink([(hx + math.cos(ra) * r * 1.25, hy + math.sin(ra) * r * 1.25), (hx + math.cos(ra) * r * 1.55, hy + math.sin(ra) * r * 1.55)],
                   INK, lw * 0.8, opacity=op, taper=0.4)
    if "question" in ex_set:
        qx, qy = hx + r * 1.25 * (1 if f >= 0 else -1), hy - r * 1.15
        cv.ink(sketch.cubic((qx - r * 0.18, qy - r * 0.1), (qx - r * 0.2, qy - r * 0.45), (qx + r * 0.25, qy - r * 0.45), (qx + r * 0.18, qy - r * 0.1), 8)
               + sketch.quad((qx + r * 0.18, qy - r * 0.1), (qx, qy + r * 0.02), (qx, qy + r * 0.2), 5), MARKER["blue"], lw * 1.1, opacity=op, taper=0.2)
        cv.disc(qx, qy + r * 0.36, lw * 0.9, MARKER["blue"], op)
