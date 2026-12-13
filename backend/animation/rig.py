"""2D character rig: forward kinematics, ground contact and two-bone IK.

Shared engine only. Proportions, poses and drawing are defined independently by
each style's character_system (B1 and B4 never share character geometry).

Angle conventions (degrees), in the character's facing direction d (+1 right, -1 left):
  shoulder/hip angle: 0 = hanging straight down, +90 = pointing forward, 180 = up.
  elbow: forearm rotation relative to upper arm, + bends forward/up.
  knee:  + bends the shin backward (natural knee bend).
  lean:  torso lean, + forward.  head: head tilt, + forward (nod).
Limbs are "f" (front/near) and "b" (back/far).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

POSE_KEYS = ("lean", "head", "fs", "fe", "bs", "be", "fh", "fk", "bh", "bk", "crouch", "lift", "sx", "sy", "fpt", "chin")
POSE_DEFAULTS = {"lean": 0.0, "head": 0.0, "fs": 8.0, "fe": 6.0, "bs": -8.0, "be": 6.0,
                 "fh": 2.0, "fk": 2.0, "bh": -2.0, "bk": 2.0, "crouch": 0.0, "lift": 0.0, "sx": 1.0, "sy": 1.0,
                 "fpt": 0.0, "chin": 0.0}
# fpt: the near hand points its index finger (0..1); chin: the near hand rests under the chin (thinking), by IK

Pose = dict[str, float]


def make_pose(**kw: float) -> Pose:
    p = dict(POSE_DEFAULTS)
    p.update({k: float(v) for k, v in kw.items() if k in POSE_DEFAULTS})
    return p


def blend_poses(a: Pose, b: Pose, u: float) -> Pose:
    return {k: a.get(k, POSE_DEFAULTS[k]) + (b.get(k, POSE_DEFAULTS[k]) - a.get(k, POSE_DEFAULTS[k])) * u for k in POSE_DEFAULTS}


def add_pose(base: Pose, delta: dict[str, float], weight: float = 1.0) -> Pose:
    out = dict(base)
    for k, v in delta.items():
        if k in ("sx", "sy"):
            out[k] = out.get(k, 1.0) * (1 + (v - 1) * weight)
        else:
            out[k] = out.get(k, 0.0) + v * weight
    return out


@dataclass
class RigProportions:
    """Lengths are fractions of total standing height; `height` is design units at scale 1."""
    height: float = 600.0
    head_r: float = 0.11
    neck: float = 0.035
    spine: float = 0.29
    upper_arm: float = 0.16
    forearm: float = 0.15
    thigh: float = 0.215
    shin: float = 0.215
    foot: float = 0.05
    hand_r: float = 0.022
    shoulder_drop: float = 0.03
    shoulder_spread: float = 0.035  # front-view shoulder half-width
    hip_spread: float = 0.025

    def px(self, frac: float, scale: float) -> float:
        return frac * self.height * scale


@dataclass
class Skeleton:
    """Joint positions in screen space (design units)."""
    joints: dict[str, tuple[float, float]] = field(default_factory=dict)
    facing: float = 1.0
    head_angle: float = 0.0  # absolute radians of the neck->head axis
    scale: float = 1.0
    sx: float = 1.0
    sy: float = 1.0

    def __getitem__(self, k: str) -> tuple[float, float]:
        return self.joints[k]


def _dir(theta_deg: float, xdir: float) -> tuple[float, float]:
    t = math.radians(theta_deg)
    return (xdir * math.sin(t), math.cos(t))


def solve_skeleton(pose: Pose, prop: RigProportions, x: float, ground_y: float, scale: float,
                   facing: float, grounded: bool = True) -> Skeleton:
    """Forward kinematics. (x, ground_y) is the contact point between the feet."""
    f = max(-1.0, min(1.0, facing))
    d = 1.0 if f >= 0 else -1.0
    side = abs(f)  # 1 = profile, 0 = front view
    H = prop.height * scale

    def L(frac: float) -> float:
        return frac * H

    def limb_x(outward: float) -> float:
        # Continuous turn: profile uses facing dir, front view spreads limbs outward.
        return outward + (d - outward) * side

    pelvis = (0.0, 0.0)
    lean = pose["lean"]
    spine_dir = (d * math.sin(math.radians(lean)) * max(side, 0.35), -math.cos(math.radians(lean)))
    chest = (pelvis[0] + spine_dir[0] * L(prop.spine), pelvis[1] + spine_dir[1] * L(prop.spine))
    neck_len = L(prop.neck) + L(prop.head_r)
    head_tilt = lean + pose["head"]
    head_dir = (d * math.sin(math.radians(head_tilt)) * max(side, 0.35), -math.cos(math.radians(head_tilt)))
    head_c = (chest[0] + head_dir[0] * neck_len, chest[1] + head_dir[1] * neck_len)
    shoulder_base = (chest[0] - spine_dir[0] * L(prop.shoulder_drop), chest[1] - spine_dir[1] * L(prop.shoulder_drop))

    j: dict[str, tuple[float, float]] = {"pelvis": pelvis, "chest": chest, "head": head_c, "neck": chest}
    spread_s = L(prop.shoulder_spread) * (1 - side)
    spread_h = L(prop.hip_spread) * (1 - side)
    for limb, outward in (("f", 1.0), ("b", -1.0)):
        xd = limb_x(outward)
        # shoulders: arm angles are relative to the torso (lean carried through)
        sh = (shoulder_base[0] + outward * spread_s, shoulder_base[1])
        a = pose[f"{limb}s"] + lean
        e = a + pose[f"{limb}e"]
        ua = _dir(a, xd)
        elbow = (sh[0] + ua[0] * L(prop.upper_arm), sh[1] + ua[1] * L(prop.upper_arm))
        fa = _dir(e, xd)
        hand = (elbow[0] + fa[0] * L(prop.forearm), elbow[1] + fa[1] * L(prop.forearm))
        j[f"{limb}_shoulder"], j[f"{limb}_elbow"], j[f"{limb}_hand"] = sh, elbow, hand
        hp = (pelvis[0] + outward * spread_h, pelvis[1])
        h = pose[f"{limb}h"]
        k = h - pose[f"{limb}k"]
        th = _dir(h, xd)
        knee = (hp[0] + th[0] * L(prop.thigh), hp[1] + th[1] * L(prop.thigh))
        sd = _dir(k, xd)
        foot = (knee[0] + sd[0] * L(prop.shin), knee[1] + sd[1] * L(prop.shin))
        toe = (foot[0] + xd * L(prop.foot), foot[1])
        j[f"{limb}_hip"], j[f"{limb}_knee"], j[f"{limb}_foot"], j[f"{limb}_toe"] = hp, knee, foot, toe

    # Squash & stretch about the feet, then place on the ground.
    sx, sy = pose.get("sx", 1.0), pose.get("sy", 1.0)
    lowest = max(j["f_foot"][1], j["b_foot"][1])
    crouch_px = pose["crouch"] * H
    lift_px = pose["lift"] * H
    out: dict[str, tuple[float, float]] = {}
    for name, (px, py) in j.items():
        rel_y = py - lowest  # <= 0
        if grounded:
            gy = ground_y + rel_y * sy - lift_px
        else:
            gy = ground_y + rel_y * sy - lift_px + crouch_px
        out[name] = (x + px * sx, gy)
    sk = Skeleton(out, f, math.atan2(head_dir[1], head_dir[0]), scale, sx, sy)
    return sk


def solve_two_bone(root: tuple[float, float], target: tuple[float, float], l1: float, l2: float,
                   bend: float = 1.0) -> tuple[tuple[float, float], tuple[float, float], bool]:
    """Two-bone IK. Returns (elbow, end, reached). `bend` picks the elbow side (+1/-1)."""
    dx, dy = target[0] - root[0], target[1] - root[1]
    dist = math.hypot(dx, dy)
    reach = l1 + l2
    reached = dist <= reach * 0.999
    if dist < 1e-6:
        dist = 1e-6
    dist_c = min(dist, reach * 0.999)
    dist_c = max(dist_c, abs(l1 - l2) + 1e-3)
    base = math.atan2(dy, dx)
    cos_a = (l1 * l1 + dist_c * dist_c - l2 * l2) / (2 * l1 * dist_c)
    cos_a = max(-1.0, min(1.0, cos_a))
    a = math.acos(cos_a)
    ang = base + bend * a
    elbow = (root[0] + math.cos(ang) * l1, root[1] + math.sin(ang) * l1)
    ex, ey = target[0] - elbow[0], target[1] - elbow[1]
    el = math.hypot(ex, ey) or 1e-6
    end = (elbow[0] + ex / el * l2, elbow[1] + ey / el * l2)
    return elbow, end, reached


def apply_hand_ik(sk: Skeleton, prop: RigProportions, limb: str, target: tuple[float, float], weight: float = 1.0) -> bool:
    """Move a hand toward a target with IK, blended by weight. Returns whether contact is reachable."""
    if weight <= 0:
        return True
    H = prop.height * sk.scale
    root = sk.joints[f"{limb}_shoulder"]
    # elbow stays below the shoulder->target line (natural, never inverted)
    bend = 1.0 if sk.facing >= 0 else -1.0
    elbow, end, reached = solve_two_bone(root, target, prop.upper_arm * H, prop.forearm * H, bend)
    e0, h0 = sk.joints[f"{limb}_elbow"], sk.joints[f"{limb}_hand"]
    w = max(0.0, min(1.0, weight))
    sk.joints[f"{limb}_elbow"] = (e0[0] + (elbow[0] - e0[0]) * w, e0[1] + (elbow[1] - e0[1]) * w)
    sk.joints[f"{limb}_hand"] = (h0[0] + (end[0] - h0[0]) * w, h0[1] + (end[1] - h0[1]) * w)
    return reached


def feet_free(pose: dict, grounded: bool = True, steps: dict | None = None) -> bool:
    """Feet are left where the pose puts them: in the air, sitting, kneeling, crouching or kicking."""
    if not grounded or pose.get("lift", 0.0) > 0.025 or pose.get("crouch", 0.0) > 0.02:
        return True
    return steps is None and max(abs(pose.get("fh", 0.0)), abs(pose.get("bh", 0.0))) > 35


def plant_feet(sk: Skeleton, prop: RigProportions, steps: dict | None = None, lifted: bool = False) -> None:
    """Feet on the floor.

    Without steps (standing): a foot that floats a little above the floor because its knee is bent is put down on the
    floor, the knee taking the bend, so a weight-shift pose never hovers. A foot raised on purpose (more than 0.14 of
    the figure's height, a kick or a step up) is left alone, and nothing is planted while the figure is in the air.

    With steps (walking): {"f": (dx, up), "b": (dx, up)} gives each foot's place in figure heights relative to where
    it stands at rest, dx along the screen's x and up above the floor. The stance foot's dx is worked out by the caller
    so that it stays still on the floor while the body passes over it (no sliding); the swing foot travels in an arc.
    When the hips are too high for a foot to reach, the whole body sinks (the dip of a real stride)."""
    H = prop.height * sk.scale
    j = sk.joints
    if lifted:
        return
    floor = max(j["f_foot"][1], j["b_foot"][1])
    reach = (prop.thigh + prop.shin) * H * 0.995
    d = 1.0 if sk.facing >= 0 else -1.0
    targets: dict[str, tuple[float, float]] = {}
    if steps:
        for limb in ("f", "b"):
            dx, up = steps.get(limb, (0.0, 0.0))
            rest = j[f"{limb}_foot"]
            targets[limb] = (rest[0] + dx * H, floor - up * H)
        sink = 0.0
        for limb, (tx, ty) in targets.items():
            hx, hy = j[f"{limb}_hip"]
            ddx, ddy = tx - hx, ty - hy
            if abs(ddx) < reach:
                need = ddy - math.sqrt(reach * reach - ddx * ddx)
                sink = max(sink, need)
        if sink > 0:
            for k in list(j):
                if not k.endswith(("_foot", "_toe")):
                    j[k] = (j[k][0], j[k][1] + sink)
    else:
        for limb in ("f", "b"):
            fx, fy = j[f"{limb}_foot"]
            gap = floor - fy
            if 0.5 < gap < 0.14 * H:
                targets[limb] = (fx, floor)
    for limb, tgt in targets.items():
        toe_v = (j[f"{limb}_toe"][0] - j[f"{limb}_foot"][0], j[f"{limb}_toe"][1] - j[f"{limb}_foot"][1])
        knee, foot, _ = solve_two_bone(j[f"{limb}_hip"], tgt, prop.thigh * H, prop.shin * H, -d)
        # in front view the knee bends out to the side, never across the other leg
        if abs(sk.facing) < 0.3:
            out = 1.0 if limb == "f" else -1.0
            kx = j[f"{limb}_hip"][0] + (foot[0] - j[f"{limb}_hip"][0]) * 0.5
            knee = (kx + (knee[0] - kx) * abs(sk.facing) / 0.3 + out * (1 - abs(sk.facing) / 0.3) * abs(knee[0] - kx), knee[1])
        j[f"{limb}_knee"], j[f"{limb}_foot"] = knee, foot
        j[f"{limb}_toe"] = (foot[0] + toe_v[0], foot[1] + toe_v[1])


def chin_point(sk: Skeleton, prop: RigProportions) -> tuple[float, float]:
    """Where a fist rests under the chin: just below the jaw, a little toward the face."""
    hx, hy = sk.joints["head"]
    r = prop.head_r * prop.height * sk.scale
    return hx + sk.facing * r * 0.38, hy + r * 1.18


def _reach_low_elbow(sk: Skeleton, prop: RigProportions, limb: str, target: tuple[float, float], weight: float,
                     low: bool = False) -> None:
    """IK that picks the natural one of the two ways an arm can bend to a point: seen from the front the lower
    elbow, turned the elbow forward, so a hand raised to the face never flings its elbow up or back."""
    H = prop.height * sk.scale
    root = sk.joints[f"{limb}_shoulder"]
    best, best_score = None, -1e18
    for bend in (1.0, -1.0):
        elbow, end, _ = solve_two_bone(root, target, prop.upper_arm * H, prop.forearm * H, bend)
        # turned: the elbow comes forward, in front of the chest; seen from the front: the lower elbow
        score = (elbow[0] - root[0]) * sk.facing if abs(sk.facing) >= 0.3 and not low else elbow[1]
        if score > best_score:
            best, best_score = (elbow, end), score
    elbow, end = best
    w = max(0.0, min(1.0, weight))
    e0, h0 = sk.joints[f"{limb}_elbow"], sk.joints[f"{limb}_hand"]
    sk.joints[f"{limb}_elbow"] = (e0[0] + (elbow[0] - e0[0]) * w, e0[1] + (elbow[1] - e0[1]) * w)
    sk.joints[f"{limb}_hand"] = (h0[0] + (end[0] - h0[0]) * w, h0[1] + (end[1] - h0[1]) * w)


def hand_to_chin(sk: Skeleton, prop: RigProportions, weight: float) -> None:
    """The thinking gesture, in any facing: the near hand comes up under the chin with the elbow down, and the
    other forearm folds across the body to hold that elbow."""
    if weight <= 0.01:
        return
    H = prop.height * sk.scale
    chin = chin_point(sk, prop)
    if 0.3 <= abs(sk.facing) <= 0.8:
        # three-quarter view: the elbow points toward the camera, so the upper arm is seen end-on (foreshortened)
        # and the forearm stands up from the elbow to the chin
        w = max(0.0, min(1.0, weight))
        elbow = (chin[0] + sk.facing * H * 0.02, chin[1] + prop.forearm * H * 0.94)
        e0, h0 = sk.joints["f_elbow"], sk.joints["f_hand"]
        sk.joints["f_elbow"] = (e0[0] + (elbow[0] - e0[0]) * w, e0[1] + (elbow[1] - e0[1]) * w)
        sk.joints["f_hand"] = (h0[0] + (chin[0] - h0[0]) * w, h0[1] + (chin[1] - h0[1]) * w)
    else:
        # Tip Short 2026-12-13: side-on, the elbow-forward bend held the upper arm out level with the chest and laid the
        # forearm across the mouth, which read as an arm thrown over the face; the chin rests on a fist, elbow down
        _reach_low_elbow(sk, prop, "f", chin, weight, low=True)
    ex, ey = sk.joints["f_elbow"]
    _reach_low_elbow(sk, prop, "b", (ex - sk.facing * H * 0.01, ey + H * 0.018), weight)


def bone_lengths_ok(sk: Skeleton, prop: RigProportions, tol: float = 0.02) -> bool:
    """Continuity check: arm segments never stretch (B4 anatomy rule)."""
    if sk.sx != 1.0 or sk.sy != 1.0:
        return True  # squash/stretch intentionally deforms
    H = prop.height * sk.scale
    for limb in ("f", "b"):
        s, e, h = sk.joints[f"{limb}_shoulder"], sk.joints[f"{limb}_elbow"], sk.joints[f"{limb}_hand"]
        if abs(math.dist(s, e) - prop.upper_arm * H) > max(tol * H, 1.5):
            return False
        if abs(math.dist(e, h) - prop.forearm * H) > max(tol * H, 1.5):
            return False
    return True


def _seg_dist(p, a, b) -> float:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))


def arm_hidden_by_torso(sk: Skeleton, limb: str, clearance: float) -> bool:
    """True when an arm lies along the body: elbow and hand both within `clearance` (pixels) of the torso or a thigh.
    Seen side-on, the far arm then hides behind the body; drawn anyway it doubles the torso line and puts the hand
    on the belly like a button (the 'weird figure' look the owner pointed out, 2026-12-11)."""
    return far_arm_visibility(sk, limb, clearance) <= 0.0


def far_arm_visibility(sk: Skeleton, limb: str, clearance: float) -> float:
    """0 when the arm lies along the body (see arm_hidden_by_torso), 1 when it is clearly away from it, a smooth ramp
    between, so an arm swinging out of the body fades in instead of popping."""
    j = sk.joints
    body = [(j["chest"], j["pelvis"])] + [(j[f"{s}_hip"], j[f"{s}_knee"]) for s in ("f", "b")]
    d = max(min(_seg_dist(j[f"{limb}_{k}"], a, b) for a, b in body) for k in ("elbow", "hand"))
    return max(0.0, min(1.0, (d - clearance) / (0.6 * clearance)))
