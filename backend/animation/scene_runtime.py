"""Scene runtime: compiles a validated SceneSpec into keyframe tracks, pose timelines, IK
contacts, prop attachments, lights and camera, then evaluates any frame deterministically.

Every interaction has a visible cause and effect: hands reach props via IK before they are
attached, pushed props move only after contact, dropped props fall with gravity and bounce.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from . import easing
from .easing import get_ease, lerp, smoothstep
from .keyframes import Track, TrackSet
from .params import clean_params
from .rig import Pose, add_pose, blend_poses, solve_skeleton
from .state import CharacterState, FaceState, FrameState, FxState, LightState, PropState, TextState
from ..assets.prop_geometry import PROPS
from ..rendering.sketch import seed_of

# how much of its speed a prop keeps when it hits the floor; anything not named is a dull household object
BOUNCY = {"coin": 0.45, "key": 0.35, "bottle": 0.35, "cup": 0.3, "phone": 0.25, "flashlight": 0.25, "calculator": 0.22,
          "battery": 0.3, "scissors": 0.25, "piggy_bank": 0.2, "box": 0.15, "book": 0.12, "laptop": 0.1, "wallet": 0.06,
          "backpack": 0.04, "note": 0.0, "receipt": 0.0, "cash": 0.0, "map": 0.0, "paper_plane": 0.0, "credit_card": 0.1}
# light, flat things drift down through the air, rocking side to side, instead of dropping like a stone
FLUTTER = {"note", "receipt", "cash", "map", "paper_plane"}

FACING = {"right": 1.0, "left": -1.0, "front": 0.0}
HORIZON = 0.46  # eye-level horizon of the painted places (painting/kit.py: horizon slightly above the middle)


def _face_blend(a: FaceState, b: FaceState, u: float) -> FaceState:
    f = FaceState()
    for k in ("eye_open", "eye_scale", "pupil_dx", "pupil_dy", "brow_l", "brow_r", "brow_y", "mouth_curve", "mouth_open",
              "mouth_width", "mouth_skew", "happy_eyes"):
        setattr(f, k, lerp(getattr(a, k), getattr(b, k), u))
    f.extras = b.extras if u >= 0.5 else a.extras
    return f


def drag_phases(t0: float, d: float) -> tuple[float, float]:
    """An editor drag: acquire (select) -> move -> land/release. Returns when the owner starts and stops moving."""
    acq = min(0.45, max(0.2, d * 0.25))
    rel = min(0.35, max(0.15, d * 0.2))
    m0 = t0 + acq
    m1 = max(m0 + 0.2, t0 + d - rel)
    return m0, m1


def _drag_target(p: dict, x0: float, y0: float, W: float, H: float) -> tuple[float, float]:
    x = float(p["x"]) * W if isinstance(p.get("x"), (int, float)) else x0 + float(p.get("dx", 0) or 0) * W
    y = float(p["y"]) * H if isinstance(p.get("y"), (int, float)) else y0 + float(p.get("dy", 0) or 0) * H
    return x, y


@dataclass
class Overlay:
    t0: float
    t1: float
    kind: str
    params: dict = field(default_factory=dict)


SEATED_KEYS = ("fh", "fk", "bh", "bk", "crouch", "lift")


def _seated(p: Pose) -> bool:
    """A pose with both thighs forward and both knees bent: the sitting pose, not a step or a crouch."""
    return p.get("fh", 0.0) > 60 and p.get("bh", 0.0) > 55 and p.get("fk", 0.0) > 60


# 2026-12-14, "Stop Using Time Reminders for ADHD": a man sitting at his desk was given an automatic "step back" as a
# reaction, slid sideways off his chair still sitting, and the sheet showed him sitting on thin air. Only these
# take a sitting person off the seat; everything else (a reach, a react, a wave, a step back) is done from the seat.
LEAVES_SEAT = frozenset({"stand", "walk_to", "run_to", "exit", "enter", "jump", "fall", "transform", "lie_down"})


def seated_spans(scene: dict, ref: str, dur: float) -> list[tuple[float, float]]:
    """The times a person is sitting: from the start when their pose is "sit", or from the end of a "sit" event,
    until an event that takes them off the seat."""
    spec = next((c for c in scene.get("characters") or [] if c.get("ref") == ref), None) or {}
    if spec.get("in_vehicle"):
        return []
    spans: list[tuple[float, float]] = []
    start = 0.0 if spec.get("pose") == "sit" else None
    for e in sorted(scene.get("animation_events") or [], key=lambda e: float(e.get("start", 0) or 0)):
        if e.get("target") != ref:
            continue
        t0 = float(e.get("start", 0) or 0)
        if e.get("action") == "sit":
            if start is None:
                start = t0 + max(0.05, float(e.get("duration", 0.6) or 0.6))
        elif e.get("action") in LEAVES_SEAT and start is not None:
            if t0 > start:
                spans.append((start, t0))
            start = None
    if start is not None and start < dur:
        spans.append((start, dur + 1.0))
    return spans


class PoseTimeline:
    def __init__(self, base: Pose):
        self.keys: list[tuple[float, Pose, str]] = [(0.0, dict(base), "linear")]

    def current(self, t: float) -> Pose:
        return self.at(t)

    def key(self, t: float, pose: Pose, ease: str = "ease_in_out") -> None:
        # insert keeping order; a key at the same time replaces
        self.keys = [k for k in self.keys if abs(k[0] - t) > 1e-4]
        self.keys.append((t, dict(pose), ease))
        self.keys.sort(key=lambda k: k[0])

    def move(self, t0: float, t1: float, pose: Pose, ease: str = "ease_in_out") -> None:
        self.key(t0, self.at(t0), "linear")
        self.key(t1, pose, ease)

    def at(self, t: float) -> Pose:
        ks = self.keys
        if t <= ks[0][0]:
            return dict(ks[0][1])
        for i in range(1, len(ks)):
            if t < ks[i][0]:
                a, b = ks[i - 1], ks[i]
                span = b[0] - a[0]
                u = (t - a[0]) / span if span > 0 else 1.0
                return blend_poses(a[1], b[1], get_ease(b[2])(u))
        return dict(ks[-1][1])


class FaceTimeline:
    def __init__(self, base: FaceState):
        self.keys: list[tuple[float, float, FaceState]] = [(0.0, 0.0, base)]  # (start, transition, face)

    def key(self, t: float, face: FaceState, dur: float = 0.3) -> None:
        self.keys.append((t, max(0.08, dur), face))
        self.keys.sort(key=lambda k: k[0])

    def at(self, t: float) -> FaceState:
        cur = self.keys[0][2]
        for start, dur, face in self.keys[1:]:
            if t < start:
                break
            u = min(1.0, (t - start) / dur)
            cur = _face_blend(cur, face, easing.ease_out(u)) if u < 1 else face
        return cur


SEAT_X, SEAT_Y = 4.0, 21.0  # car_side units: the driver's feet sit inside the body, head in the front window
SEAT_BACK_X = -38.0  # a passenger behind, in the rear window

def car_bob(t: float, unit: float) -> float:
    """A running car rides the road: a small, uneven rise and fall (the driver goes with it)."""
    return unit * (0.45 * math.sin(t * 2 * math.pi * 2.3) + 0.35 * math.sin(t * 2 * math.pi * 0.7 + 1.3))


HOLD_VARIANTS = ("hold", "hold_one", "hold_show", "hold_look")


def hold_variant(scene_id: str, ref: str, poses: dict) -> str:
    """judge 2026-12-13: "poses stiff and repetitive across scenes". Holding something is the commonest rest pose, so
    each scene (and each person in it) holds things its own way; the same scene always picks the same way."""
    ways = [w for w in HOLD_VARIANTS if w in poses] or ["hold"]
    return ways[seed_of(scene_id, ref, "hold") % len(ways)]


class CharActor:
    def __init__(self, spec: dict, rt: "SceneRuntime"):
        self.rt = rt
        self.ref = spec["ref"]
        self.cid = spec["character_id"]
        style = rt.style
        self.base_pose_name = spec.get("pose", "stand")
        self.hold_name = hold_variant(str(rt.scene.get("scene_id", "")), self.ref, style.poses())
        base = style.poses().get(self.hold_name if self.base_pose_name == "hold" else self.base_pose_name, style.poses()["stand"])
        self.poses = PoseTimeline(base)
        exprs = style.expressions()
        self.faces = FaceTimeline(exprs.get(spec.get("expression", "neutral"), exprs["neutral"]))
        y0, s0 = (spec["y"] if spec.get("y") is not None else rt.ground) * rt.H, spec.get("scale", 1.0)
        if spec.get("depth") and spec.get("y") is None:
            y0, k = rt.depth_place(float(spec["depth"]))
            s0 *= k
        self.tr = TrackSet({"x": spec.get("x", 0.5) * rt.W, "y": y0, "scale": s0,
                            "opacity": 1.0 if spec.get("visible", True) else 0.0, "facing": FACING.get(spec.get("facing", "right"), 1.0),
                            "gaze_x": 0.0, "gaze_y": 0.0, "lift": 0.0, "talk": 1.0 if spec.get("talking") else 0.0})
        self.overlays: list[Overlay] = []
        self.ik: list[tuple] = []  # (t0, t1, limb, target(t), ramp_in[, ramp_out]) - weight is 1 between the ramps
        self.layer = spec.get("layer", 0)
        self.seed = seed_of(self.ref)
        self.props = style.proportions(self.cid, rt.fmt)
        self.ride = spec.get("in_vehicle") or None
        self.cache: dict[float, object] = {}

    def seat_at(self, t: float) -> tuple[float, float] | None:
        """In a car: sit in the driver's seat wherever the car is (the car is drawn over the legs)."""
        ref, _, where = (self.ride or "").partition(":")
        car = self.rt.props.get(ref) if ref else None
        if car is None:
            return None
        ps = car.tr.sample(t)
        unit = self.rt.char_unit * float(ps["scale"])
        d = -1.0 if car.flip else 1.0
        sx = SEAT_BACK_X if where == "back" else SEAT_X
        return ps["x"] + sx * unit * d, ps["y"] - SEAT_Y * unit - car_bob(t, unit)

    def height(self, t: float) -> float:
        return self.props.height * self.tr.track("scale").value_at(t)

    def skeleton(self, t: float, with_ik: bool = False):
        st = self.state(t, include_ik=with_ik)
        return solve_skeleton(st.pose, self.props, st.x, st.y, st.scale, st.facing, st.grounded)

    def hand(self, t: float, limb: str = "f") -> tuple[float, float]:
        key = (round(t, 4), limb)
        if key in self.cache:
            return self.cache[key]  # type: ignore[return-value]
        sk = self.skeleton(t)
        st = self.state(t, include_ik=True)
        if limb in st.ik:
            from .rig import apply_hand_ik
            apply_hand_ik(sk, self.props, limb, st.ik[limb][0], st.ik[limb][1])
        val = sk.joints[f"{limb}_hand"]
        if len(self.cache) > 512:
            self.cache.clear()
        self.cache[key] = val
        return val

    def state(self, t: float, include_ik: bool = True) -> CharacterState:
        rt = self.rt
        s = self.tr.sample(t)
        pose = self.poses.at(t)
        face = self.faces.at(t)
        x, y = s["x"], s["y"]
        seat = self.seat_at(t)
        if seat is not None:
            x, y = seat
            sat = self.rt.style.poses().get("drive")
            if sat is not None:  # whatever the arms do, a person in a car stays seated
                pose = {**pose, **{k: sat[k] for k in ("fh", "fk", "bh", "bk", "lean", "crouch", "lift") if k in sat}}
        facing = max(-1.0, min(1.0, s["facing"]))
        gait = rt.style.gait()
        H = self.props.height * s["scale"]
        talk = s["talk"]
        # breathing / idle life (never counted as meaningful motion)
        br = math.sin(t * 2 * math.pi * 0.27 + self.seed % 7)
        pose = add_pose(pose, {"lean": br * 0.8, "fs": br * 1.5, "bs": -br * 1.5, "head": br * 0.6})
        walk_steps = None
        for ov in self.overlays:
            if not (ov.t0 <= t <= ov.t1):
                continue
            u = (t - ov.t0) / max(1e-3, ov.t1 - ov.t0)
            env = smoothstep(0, 0.12, u) * (1 - smoothstep(0.88, 1.0, u))
            if ov.kind in ("walk", "run"):
                g = gait[ov.kind]
                x0 = self.tr.track("x").value_at(ov.t0)
                dist = abs(x - x0)
                stride = g["stride"] * H
                if dist >= 1:
                    # planted feet: one step per stride of body travel; the stance foot stays put on the floor while
                    # the body passes over it, the swing foot travels two strides in an arc (no sliding, no skating)
                    move = 1.0 if x >= x0 else -1.0
                    cyc = dist / max(1.0, stride) / 2.0
                    lift_h = 0.05 if ov.kind == "walk" else 0.11
                    steps, rel = {}, {}
                    for limb, off in (("f", 0.0), ("b", 0.5)):
                        c = (cyc + off) % 1.0
                        if c < 0.5:
                            r, up = 0.5 - 2 * c, 0.0
                        else:
                            v = 2 * c - 1
                            r, up = -0.5 + v, lift_h * math.sin(math.pi * v)
                        rel[limb] = r
                        steps[limb] = (move * r * g["stride"] * env, up * env)
                    d = 1.0 if facing >= 0 else -1.0
                    fwd = rel["f"] * 2 * move * d  # +1 = front foot ahead of the body in the facing direction
                    bend = g["elbow"] * (0.5 if ov.kind == "walk" else 1.1)  # runners pump with elbows bent near square
                    delta = {"fs": -g["arm"] * fwd - (0 if ov.kind == "walk" else 14), "bs": g["arm"] * fwd - (0 if ov.kind == "walk" else 14),
                             "fe": bend, "be": bend,
                             "lean": g["lean"]}
                    pose = add_pose(pose, delta, env)
                    walk_steps = steps
                else:
                    # walking on the spot (no travel): feet lift in turn and come down in the same place
                    ph = (t - ov.t0) * (5.0 if ov.kind == "walk" else 8.5)
                    sn = math.sin(ph)
                    lift_h = 0.04 if ov.kind == "walk" else 0.08
                    walk_steps = {"f": (0.0, lift_h * max(0.0, sn) * env), "b": (0.0, lift_h * max(0.0, -sn) * env)}
                    pose = add_pose(pose, {"fs": -g["arm"] * sn * 0.6, "bs": g["arm"] * sn * 0.6, "fe": g["elbow"] * 0.4,
                                           "be": g["elbow"] * 0.4, "lean": g["lean"] * 0.5}, env)
            elif ov.kind == "wave":
                pose = add_pose(pose, {"fe": 24 * math.sin((t - ov.t0) * 2 * math.pi * 2.4)}, env)
            elif ov.kind == "nod":
                pose = add_pose(pose, {"head": 12 * max(0.0, math.sin((t - ov.t0) * 2 * math.pi * 2.0))}, env)
            elif ov.kind == "shake_head":
                facing = facing + 0.28 * math.sin((t - ov.t0) * 2 * math.pi * 2.6) * env
            elif ov.kind == "tremble":
                amp = ov.params.get("amp", 1.0)
                x += math.sin(t * 91 + self.seed) * H * 0.0035 * amp * env
                pose = add_pose(pose, {"fs": 2.5 * math.sin(t * 67) * amp, "bs": 2.5 * math.sin(t * 59 + 1) * amp, "head": 1.5 * math.sin(t * 73) * amp}, env)
            elif ov.kind == "talk":
                talk = max(talk, env)
            elif ov.kind == "jump_lift":
                u2 = (t - ov.t0) / max(1e-3, ov.t1 - ov.t0)
                pose["lift"] = pose.get("lift", 0) + ov.params.get("h", 0.22) * 4 * u2 * (1 - u2)
            elif ov.kind == "celebrate":
                pose = add_pose(pose, {"fs": 10 * math.sin((t - ov.t0) * 14), "bs": -10 * math.sin((t - ov.t0) * 14)}, env)
        mouth_shape = ""
        if talk > 0 and rt.mouth is not None:
            # lip sync: the shape the voice is making now; between lines the mouth closes
            mouth_shape = rt.mouth(rt.scene_start + t) if talk >= 0.5 else "X"
            talk_amt = talk if mouth_shape not in ("", "X") else 0.0
        elif talk > 0:
            env_v = rt.speech_env(rt.scene_start + t) if rt.speech_env else 0.6 + 0.4 * math.sin(t * 31)
            talk_amt = talk * max(0.0, (0.5 + 0.5 * math.sin(t * 2 * math.pi * 5.2 + self.seed)) * env_v)
        else:
            talk_amt = 0.0
        # blink (life detail)
        bp = (t + (self.seed % 97) / 31.0) % 3.7
        if bp < 0.12 and face.eye_open > 0.3:
            face = _face_blend(face, FaceState(**{**face.__dict__, "eye_open": 0.05}), 1 - abs(bp - 0.06) / 0.06)
        gx, gy = s["gaze_x"], s["gaze_y"]
        if abs(gx) < 1e-3 and abs(gy) < 1e-3:
            # eyes are never frozen: small quick glances (saccades) every second or two, held between, the way a
            # person's eyes keep checking the room; smaller while they talk
            sdx, sdy = _saccade(self.seed, t, 0.5 if talk > 0 else 1.0)
            face = FaceState(**{**face.__dict__, "pupil_dx": max(-1, min(1, face.pupil_dx + sdx)),
                                "pupil_dy": max(-1, min(1, face.pupil_dy + sdy))})
        if talk > 0 and rt.speech_env is not None:
            # stressed words lift the brows and nod the head a touch
            e = max(0.0, (rt.speech_env(rt.scene_start + t) - 0.55) / 0.45) * min(1.0, talk)
            if e > 0:
                face = FaceState(**{**face.__dict__, "brow_y": face.brow_y + 0.14 * e})
                pose["head"] = pose.get("head", 0) + 2.2 * e
        if abs(gx) > 1e-3 or abs(gy) > 1e-3:
            face = FaceState(**{**face.__dict__, "pupil_dx": max(-1, min(1, face.pupil_dx + gx)), "pupil_dy": max(-1, min(1, face.pupil_dy + gy))})
        pose["lift"] = pose.get("lift", 0) + s["lift"]
        drag = self._drag(t, H)
        if walk_steps is None and pose.get("lift", 0) <= 0.025 and pose.get("crouch", 0) <= 0.02 \
                and max(abs(pose.get("fh", 0.0)), abs(pose.get("bh", 0.0))) <= 35:
            # standing weight shift: every few seconds the body settles over one foot, then the other, while the
            # feet stay planted where they are (people never stand perfectly balanced and still)
            stand = 1.0 - smoothstep(0.03, 0.12, abs(self._vel(t)) / max(1.0, H))
            if stand > 0:
                ph = math.sin(2 * math.pi * t / (5.5 + self.seed % 3) + self.seed % 11)
                wsh = 0.011 * stand * math.copysign(abs(ph) ** 0.55, ph)
                x += wsh * H
                walk_steps = {"f": (-wsh, 0.0), "b": (-wsh, 0.0)}
                pose = add_pose(pose, {"head": -wsh * 120})  # the head rights itself over the shift
        ik = {}
        if include_ik:
            for entry in self.ik:
                t0, t1, limb, target, rin = entry[:5]
                rout = entry[5] if len(entry) > 5 else rin
                if t0 <= t <= t1:
                    w_in = smoothstep(t0, t0 + rin, t) if rin > 0 else 1.0
                    w_out = 1 - smoothstep(t1 - rout, t1, t) if rout > 0 else 1.0
                    w = min(w_in, w_out)
                    if w > 0:
                        ik[limb] = (target(t), w)
        return CharacterState(self.ref, self.cid, x, y, s["scale"], facing, pose, face, s["opacity"], ik,
                              True, talk_amt, self.layer, mouth_shape=mouth_shape, steps=walk_steps, drag=drag)

    def _vel(self, t: float, dt: float = 0.06) -> float:
        xt = self.tr.track("x")
        return (xt.value_at(t) - xt.value_at(max(0.0, t - dt))) / dt

    def _drag(self, t: float, H: float) -> float:
        """Loose hair, scarves and skirts: a damped spring pulled behind the body's motion and along the wind, so
        they trail while someone walks, swing past and settle when they stop, and stream in a storm."""
        wind = self.rt.wind_at
        def target(tau: float) -> float:
            v = self._vel(tau) / max(1.0, H)  # figure heights per second
            return max(-1.2, min(1.2, -0.6 * v)) + 0.8 * wind(tau)
        dt = 1 / 30
        t0 = max(0.0, t - 1.4)
        y, vy = target(t0), 0.0
        om, zeta = 2 * math.pi * 1.5, 0.3
        tau = t0
        while tau < t - 1e-6:
            tau = min(t, tau + dt)
            acc = om * om * (target(tau) - y) - 2 * zeta * om * vy
            vy += acc * dt
            y += vy * dt
        y += 0.12 * wind(t) * math.sin(t * 7.3 + self.seed)  # flutter in the gusts
        return max(-1.5, min(1.5, y))


def _saccade(seed: int, t: float, amp: float = 1.0) -> tuple[float, float]:
    """Where the eyes glance at time t: hold, then a 70 ms jump to the next spot. Deterministic per character."""
    def spot(k: int) -> tuple[float, float, float]:
        h = math.sin(k * 12.9898 + seed * 0.731) * 43758.5453
        a = h - math.floor(h)
        h2 = math.sin(k * 78.233 + seed * 0.117) * 24634.6345
        b = h2 - math.floor(h2)
        dur = 0.9 + 1.8 * ((a * 7.31) % 1.0)
        home = (k % 3) == 0  # every third glance returns to centre
        return (0.0 if home else (a - 0.5) * 0.44), (0.0 if home else (b - 0.5) * 0.2), dur

    # walk the glance chain from a fixed start (cheap: a few steps per scene second)
    k, t0 = 0, -((seed % 97) / 97.0) * 2.0
    prev = (0.0, 0.0)
    while True:
        dx, dy, dur = spot(k)
        if t < t0 + dur:
            u = min(1.0, (t - t0) / 0.07)
            u = u * u * (3 - 2 * u)
            return (prev[0] + (dx - prev[0]) * u) * amp, (prev[1] + (dy - prev[1]) * u) * amp
        prev, t0, k = (dx, dy), t0 + dur, k + 1


class PropActor:
    def __init__(self, spec: dict, rt: "SceneRuntime"):
        self.rt = rt
        self.ref = spec["ref"]
        self.pid = spec["prop_id"]
        self.pdef = PROPS.get(self.pid)
        st0 = dict(self.pdef.defaults) if self.pdef else {}
        st0.update(spec.get("state") or {})
        self.state_tracks: dict[str, Track] = {}
        self.static_state: dict = {}
        for k, v in st0.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                self.state_tracks[k] = Track(float(v))
            else:
                self.static_state[k] = v
        vis = spec.get("visible", True)
        y0, s0 = (spec["y"] if spec.get("y") is not None else rt.ground) * rt.H, spec.get("scale", 1.0)
        if spec.get("depth") and spec.get("y") is None:
            # The Open Tab Trail 2026-12-13: she sat 0.3 back (drawn higher and smaller) and her chair stayed at the
            # front line at full size, so she hovered over and in front of it. A thing set back is placed as a person is.
            y0, k = rt.depth_place(float(spec["depth"]))
            s0 *= k
        self.tr = TrackSet({"x": spec.get("x", 0.5) * rt.W, "y": y0, "scale": s0,
                            "rotation": spec.get("rotation", 0.0), "opacity": 1.0 if vis else 0.0, "progress": 1.0 if vis else 0.0,
                            "dx": 0.0, "dy": 0.0})
        self.layer = spec.get("layer", "main")
        self.flip = bool(spec.get("flip", False))
        self.attach: list[tuple[float, float, str, str]] = []  # t0, t1, char_ref, limb
        held = spec.get("held_by")
        if held:
            cref, _, limb = held.partition(".")
            self.attach.append((0.0, 1e9, cref, limb or "f"))
        self.overlays: list[Overlay] = []

    def grip_offset(self, scale: float) -> tuple[float, float]:
        if not self.pdef:
            return (0.0, 0.0)
        u = self.rt.char_unit * scale
        gx, gy = self.pdef.grip
        return (gx * u * (-1 if self.flip else 1), gy * u)

    def attached_at(self, t: float):
        for (t0, t1, cref, limb) in self.attach:
            if t0 <= t < t1:
                return cref, limb, t0
        return None

    def base_pos(self, t: float, free: bool = False) -> tuple[float, float]:
        s = self.tr.sample(t)
        x, y = s["x"] + s["dx"], s["y"] + s["dy"]
        att = None if free else self.attached_at(t)
        if att:
            cref, limb, t0 = att
            ch = self.rt.chars.get(cref)
            if ch:
                hx, hy = ch.hand(t, limb)
                gx, gy = self.grip_offset(s["scale"])
                # smooth snap into the hand over 0.15 s (visible contact, no teleport)
                u = smoothstep(t0, t0 + 0.15, t) if t0 > 0 else 1.0
                return lerp(x, hx - gx, u), lerp(y, hy - gy, u)
        return x, y

    def state(self, t: float) -> PropState:
        s = self.tr.sample(t)
        x, y = self.base_pos(t)
        rot = s["rotation"]
        params = dict(self.static_state)
        for k, tr in self.state_tracks.items():
            params[k] = tr.value_at(t)
        params["_t"] = t + self.rt.scene_start
        sc = s["scale"]
        for ov in self.overlays:
            if ov.t0 <= t <= ov.t1:
                u = (t - ov.t0) / max(1e-3, ov.t1 - ov.t0)
                if ov.kind == "bounce":
                    y -= math.sin(u * math.pi) * self.rt.char_unit * 10 * sc * (1 - u * 0.3)
                elif ov.kind == "shake":
                    rot += math.sin(u * math.pi * 10) * 8 * (1 - u)
        if self.pid == "car_side":
            y -= car_bob(t, self.rt.char_unit * sc)
        att = self.attached_at(t)
        op = s["opacity"]
        if att and att[0] in self.rt.chars:
            # A thing in a hand leaves with the hand: a person who fades or is hidden takes what they hold along,
            # instead of leaving it floating where their hand was.
            op = min(op, self.rt.chars[att[0]].tr.sample(t)["opacity"])
        return PropState(self.ref, self.pid, x, y, sc, rot, op, params, s["progress"], self.layer, self.flip,
                         f"{att[0]}.{att[1]}" if att else None)


class TextActor:
    def __init__(self, spec: dict, rt: "SceneRuntime"):
        self.spec = spec
        self.rt = rt
        self.start = float(spec.get("start", 0))
        self.end = spec.get("end")
        self.reveal = spec.get("reveal", "write_on")
        self.hide_at: float | None = None
        self.underline_at: float | None = None
        self.emph_extra: list[str] = []
        self.moves: list[tuple[float, float, float, float]] = []  # editor drags: (t0, t1, dx, dy)

    def offset(self, t: float) -> tuple[float, float]:
        ox = oy = 0.0
        for (t0, t1, dx, dy) in self.moves:
            if t >= t1:
                ox, oy = ox + dx, oy + dy
            elif t > t0:
                u = easing.ease_in_out((t - t0) / max(1e-3, t1 - t0))
                ox, oy = ox + dx * u, oy + dy * u
        return ox, oy

    def state(self, t: float) -> TextState | None:
        sp = self.spec
        if t < self.start:
            return None
        end = self.end if self.end is not None else self.rt.dur + 1
        if self.hide_at is not None:
            end = min(end, self.hide_at)
        if t > end + 0.3:
            return None
        u = t - self.start
        op, rev, sc, ul = 1.0, 1.0, 1.0, 0.0
        txt = sp["text"]
        if self.reveal == "write_on":
            wd = max(0.45, min(2.2, len(txt) / 20.0))
            rev = easing.ease_out(min(1.0, u / wd)) if u < wd else 1.0
            op = min(1.0, u / 0.08)
            if sp.get("underline"):
                ul = easing.ease_in_out(min(1.0, max(0.0, (u - wd - 0.12) / 0.45)))
        elif self.reveal == "group":
            sf, ss = self.rt.settle
            op = min(1.0, u / 0.1)
            sc = lerp(sf, 1.0, easing.ease_out(min(1.0, u / ss)))
            if sp.get("underline"):
                ul = easing.ease_in_out(min(1.0, max(0.0, (u - 0.2) / 0.35)))
        elif self.reveal == "pop":
            sc = easing.overshoot(min(1.0, u / 0.35)) * 0.4 + 0.6
            op = min(1.0, u / 0.12)
        elif self.reveal == "fade":
            op = easing.ease_in_out(min(1.0, u / 0.4))
        if self.underline_at is not None and t >= self.underline_at:
            ul = max(ul, easing.ease_in_out(min(1.0, (t - self.underline_at) / 0.45)))
        if t > end:
            op *= max(0.0, 1 - (t - end) / 0.3)
        s = self.rt
        ox, oy = self.offset(t)
        return TextState(sp["ref"], txt, sp.get("role", "headline"), sp.get("x", 0.5) * s.W + ox, sp.get("y", 0.2) * s.H + oy,
                         sp.get("size", 1.0), op, rev, sc, sp.get("color"), tuple(sp.get("emphasis", []) + self.emph_extra), ul,
                         sp.get("group", 0))


class LightActor:
    def __init__(self, spec: dict, rt: "SceneRuntime"):
        self.spec = spec
        self.tr = TrackSet({"x": spec.get("x", 0.5) * rt.W, "y": spec.get("y", 0.3) * rt.H, "radius": spec.get("radius", 0.35) * rt.W,
                            "intensity": spec.get("intensity", 1.0) if spec.get("on", True) else 0.0,
                            "angle": spec.get("angle", 90.0), "spread": spec.get("spread", 28.0)})
        self.flicker: list[tuple[float, float]] = []
        self.rt = rt

    def state(self, t: float) -> LightState:
        s = self.tr.sample(t)
        inten = s["intensity"]
        for (t0, t1) in self.flicker:
            if t0 <= t <= t1:
                k = int((t - t0) * 24)
                pattern = (0.15, 1.0, 0.35, 1.0, 1.0, 0.1, 0.8, 1.0)
                inten *= pattern[k % len(pattern)]
        sp = self.spec
        return LightState(sp["ref"], sp.get("kind", "point"), s["x"], s["y"], s["radius"], inten, sp.get("color", "#ffd28a"),
                          s["angle"], s["spread"])


class SceneRuntime:
    def __init__(self, scene: dict, style, fmt: str, design_w: int, design_h: int, fps: int = 30, scene_start: float = 0.0,
                 speech_env: Callable[[float], float] | None = None, mouth: Callable[[float], str] | None = None):
        self.style = style
        self.fmt = fmt
        self.W, self.H = float(design_w), float(design_h)
        self.fps = fps
        self.dur = float(scene["duration"])
        self.scene_start = scene_start
        self.speech_env = speech_env
        self.mouth = mouth  # lip sync: episode time -> mouth shape (A-H, X), from the narration
        self.ground = style.ground_y(fmt)
        self.horizon = HORIZON
        self.char_unit = style.char_base_height(fmt) / 100.0
        from .floor_fit import fit_scene  # stand people on the painted floor (2026-12-12)
        scene, self.floor = fit_scene(scene, self.ground, self.horizon, style.char_base_height(fmt) / self.H,
                                      self.W / self.H)
        if self.floor:
            self.ground, self.horizon = self.floor["ground"], self.floor["horizon"]
        self.scene = scene
        self.settle = style.text_settle() if hasattr(style, "text_settle") else (1.035, 0.2)
        self.chars: dict[str, CharActor] = {c["ref"]: CharActor(c, self) for c in scene.get("characters", [])}
        self.props: dict[str, PropActor] = {p["ref"]: PropActor(p, self) for p in scene.get("props", [])}
        self.texts: dict[str, TextActor] = {t["ref"]: TextActor(t, self) for t in scene.get("texts", [])}
        self.lights: dict[str, LightActor] = {l["ref"]: LightActor(l, self) for l in scene.get("lights", [])}
        bg = scene.get("background", {})
        default_amb = {"night": 0.42, "dusk": 0.66, "day": 0.95}.get(bg.get("time_of_day", "day"), 0.9)
        if bg.get("time_of_day", "day") != "night":
            from ..rendering.mood import scene_look
            if scene_look(bg) == "dark":  # a tense or stormy scene by day is dimmer than a calm one
                default_amb = min(default_amb, 0.7)
        amb = bg.get("ambient", 1.0)
        self.ambient = Track(min(default_amb, amb) if style.traits.lit else 1.0)
        self._wx = None
        self._wx_failed = False
        self.impacts: dict[str, float] = {}  # event id -> time a dropped or falling prop first hits the floor
        self.cam = TrackSet({"zoom": 1.0, "dx": 0.0, "dy": 0.0, "shake": 0.0})
        self.fx: list[tuple[float, float, str, float, float, float, float]] = []  # t0,t1,kind,x,y,size,angle
        self.shots = sorted(scene.get("shots") or [], key=lambda s: s.get("start", 0))
        self.seed_cam = seed_of(str(scene.get("scene_id", "")), "cam")
        from ..rendering.mood import scene_look as _look
        self._tense = _look(bg) == "dark"
        self._compile_camera()
        for ev in sorted(scene.get("animation_events", []), key=lambda e: e.get("start", 0)):
            self._compile(ev)
        self._keep_seated()
        self._impact_shake()

    def _keep_seated(self) -> None:
        """While a person sits, every gesture keeps the legs and hips of the sitting pose: they act from the seat."""
        sit = self.style.poses().get("sit")
        if not sit:
            return
        legs = {k: sit[k] for k in SEATED_KEYS if k in sit}
        for ref, ch in self.chars.items():
            spans = seated_spans(self.scene, ref, self.dur)
            if not spans:
                continue
            ch.poses.keys = [(t, {**pz, **legs} if any(s0 - 1e-4 <= t <= s1 + 1e-4 for s0, s1 in spans) else pz, ease)
                             for t, pz, ease in ch.poses.keys]

    HEAVY = {"box", "laptop", "backpack", "piggy_bank", "book", "flashlight", "bottle", "toolbox", "suitcase"}

    def _impact_shake(self) -> None:
        """A heavy thing hitting the floor, or a person falling, jolts the camera for a moment."""
        if (self.scene.get("camera") or {}).get("move") == "shake":
            return
        hits = []
        for ev in self.scene.get("animation_events", []):
            a = ev.get("action")
            if a == "fall" and ev.get("target") in self.chars:
                hits.append((float(ev.get("start", 0)) + float(ev.get("duration", 0.8)) * 0.5, 0.45))
            elif a in ("drop", "prop_fall") and ev.get("id") in self.impacts:
                pa = self.props.get((ev.get("params") or {}).get("prop") or ev.get("target"))
                if pa and pa.pid in self.HEAVY:
                    hits.append((self.impacts[ev["id"]], 0.3))
        for th, amt in sorted(hits):
            if th < self.dur - 0.05 and self.cam.track("shake").value_at(th) < 0.01:
                self.cam.key("shake", th - 0.001, 0.0, "linear")
                self.cam.key("shake", th, amt, "step")
                self.cam.key("shake", min(self.dur, th + 0.32), 0.0, "ease_out")

    def _gravity_drop(self, pa: "PropActor", t0: float, y0: float, ground: float, spin: float, e: float) -> float:
        """Real falling: the time to the floor follows the height (a figure is about 1.7 m tall, g = 9.81 m/s2),
        the prop spins at an even rate until it lands, then bounces lower each time (restitution `e`, from the
        material) and settles. Returns the time of the first impact, for the thud and the dust."""
        g = 9.81
        ppm = max(1.0, self.char_unit * 100 / 1.7)  # pixels per metre at the figures' scale
        drop = max(0.0, ground - y0) / ppm
        if pa.pid in FLUTTER:
            # air holds it back: about 0.9 m/s down, swinging about 0.2 m each way and tilting as it swings
            tf = max(0.5, drop / 0.9)
            x0 = pa.tr.track("x").value_at(t0)
            rot0 = pa.tr.track("rotation").value_at(t0)
            pa.tr.key("x", t0, x0, "linear")
            n = max(4, int(tf / 0.07))
            for i in range(1, n + 1):
                u = i / n
                tt = t0 + tf * u
                sw = math.sin(u * tf * 2 * math.pi * 0.9) * (1 - 0.6 * u)
                vy = 0.55 + 0.45 * abs(math.cos(u * tf * 2 * math.pi * 0.9))  # slower at the ends of each swing
                pa.tr.key("y", tt, y0 + (ground - y0) * u, "linear")
                pa.tr.key("x", tt, x0 + sw * 0.2 * ppm, "linear")
                pa.tr.key("rotation", tt, rot0 + sw * 28 * (1 - u) + (spin * 0.15) * u, "linear")
                del vy
            return t0 + tf
        tf = max(0.12, math.sqrt(2 * drop / g))
        hit = t0 + tf
        rot0 = pa.tr.track("rotation").value_at(t0)
        pa.tr.key("y", hit, ground, "ease_in_quad")
        pa.tr.key("rotation", hit, rot0 + spin, "linear")
        v, tb, n = g * tf * max(0.0, min(0.9, e)), hit, 0
        while v > 0.5 and n < 4:
            up = v / g
            h = v * v / (2 * g) * ppm
            pa.tr.key("y", tb + up, ground - h, "ease_out_quad")
            pa.tr.key("y", tb + 2 * up, ground, "ease_in_quad")
            tb += 2 * up
            v *= e
            n += 1
        if n:  # the bounces carry a little more turn, then it lies still
            pa.tr.key("rotation", tb, rot0 + spin * 1.12, "ease_out")
        return hit

    def impact_time(self, event_id: str) -> float | None:
        return self.impacts.get(event_id)

    def wind_at(self, t: float) -> float:
        """The scene's wind at the characters (+ toward screen right), from the same weather the compositor draws."""
        if self._wx is None and not self._wx_failed:
            try:
                from ..rendering import weather
                self._wx = weather.for_scene(self.scene, self.style, self.fmt, 64, 36)
            except Exception:
                self._wx_failed = True
        return self._wx.wind_at(t) if self._wx is not None else 0.0

    # ---------------------------------------------------------------- compile
    # 2026-12-13 parking meter Short: a walk "to" a desk or a car stopped 0.08 of the frame short of its middle, so
    # the person ended up standing inside anything wider than that. A walk to a big thing stops at its edge.
    STAND_OFF_MARGIN = 0.035

    def _stand_off(self, ref: str, t: float) -> float:
        """Pixels from the middle of a floor-standing prop to where a person walking up to it stops (0 otherwise)."""
        pa = self.props.get(ref)
        if pa is None or not pa.pdef or pa.pdef.handheld or pa.attach:
            return 0.0
        u = self.char_unit * pa.tr.track("scale").value_at(t)
        return pa.pdef.size[0] * 0.5 * u + self.W * self.STAND_OFF_MARGIN

    def _pos_of(self, ref: str, t: float, free: bool = False) -> tuple[float, float] | None:
        if ref in self.props:
            pa = self.props[ref]
            x, y = pa.base_pos(t, free)
            if pa.pdef:
                u = self.char_unit * pa.tr.track("scale").value_at(t)
                gx, gy = pa.pdef.grip if pa.pdef.handheld else (0, -pa.pdef.size[1] * 0.5 if pa.pdef.anchor == "bottom" else 0)
                return x + gx * u, y + gy * u
            return x, y
        if ref in self.chars:
            ch = self.chars[ref]
            sk = ch.skeleton(t)
            return sk.joints["head"]
        if ref in self.lights:
            s = self.lights[ref].tr.sample(t)
            return s["x"], s["y"]
        return None

    def _fit_low_reach(self, ch: CharActor, crouch: Pose, target: tuple[float, float], t: float, limb: str) -> Pose:
        """Deepen the bend until the shoulder is within arm's reach of a low target (IK closes the rest)."""
        deep = {**crouch, "lean": max(crouch.get("lean", 0), 64.0), "head": 22.0, "fh": max(crouch.get("fh", 0), 84.0),
                "fk": max(crouch.get("fk", 0), 128.0), "bh": max(crouch.get("bh", 0), 44.0), "bk": max(crouch.get("bk", 0), 118.0)}
        cs = ch.state(t, include_ik=False)
        arm = (ch.props.upper_arm + ch.props.forearm) * ch.props.height * cs.scale * 0.96
        for i in range(11):
            u = i / 10
            pz = blend_poses(crouch, deep, u)
            sk = solve_skeleton(pz, ch.props, cs.x, cs.y, cs.scale, cs.facing, True)
            sx, sy = sk.joints[f"{limb}_shoulder"]
            if math.hypot(target[0] - sx, target[1] - sy) <= arm:
                return pz
        return deep

    def depth_place(self, depth: float) -> tuple[float, float]:
        """Feet y (design units) and scale for a character `depth` back from the front ground line: in a picture
        painted from eye level, a figure's feet sit closer to the horizon by the same factor as it shrinks."""
        k = max(0.4, 1.0 - 0.6 * max(0.0, min(0.9, depth)))
        return (self.horizon + (self.ground - self.horizon) * k) * self.H, k

    def _compile_camera(self) -> None:
        cam = self.scene.get("camera", {})
        mv, k = cam.get("move", "static"), float(cam.get("intensity", 0.06))
        d = self.dur
        tr = self.cam
        if mv == "push_in":
            tr.key("zoom", 0, 1.0, "linear")
            tr.key("zoom", d, 1.0 + k, "ease_in_out")
        elif mv == "pull_out":
            tr.key("zoom", 0, 1.0 + k, "linear")
            tr.key("zoom", d, 1.0, "ease_in_out")
        elif mv in ("pan_left", "pan_right"):
            sgn = 1 if mv == "pan_right" else -1
            tr.key("zoom", 0, 1.0 + k, "linear")
            tr.key("dx", 0, -sgn * k * self.W * 0.35, "linear")
            tr.key("dx", d, sgn * k * self.W * 0.35, "ease_in_out")
        elif mv in ("tilt_up", "tilt_down"):
            sgn = 1 if mv == "tilt_down" else -1
            tr.key("zoom", 0, 1.0 + k, "linear")
            tr.key("dy", 0, -sgn * k * self.H * 0.3, "linear")
            tr.key("dy", d, sgn * k * self.H * 0.3, "ease_in_out")
        elif mv == "drift":
            tr.key("zoom", 0, 1.0 + k * 0.5, "linear")
            tr.key("dx", 0, -k * self.W * 0.1, "linear")
            tr.key("dx", d, k * self.W * 0.1, "linear")
        elif mv == "shake":
            tr.key("zoom", 0, 1.03, "linear")
            tr.key("shake", 0, k, "linear")
        if cam.get("zoom", 1.0) != 1.0:
            tr.key("zoom", 0, max(1.0, float(cam["zoom"])), "linear")

    def _sitting(self, ch, t: float) -> bool:
        return any(s0 - 1e-3 <= t <= s1 for s0, s1 in seated_spans(self.scene, ch.ref, self.dur)) or _seated(ch.poses.at(t))

    def _compile(self, ev: dict) -> None:
        a = ev["action"]
        tgt = ev.get("target", "")
        t0 = float(ev.get("start", 0))
        d = max(0.05, float(ev.get("duration", 0.6)))
        t1 = min(self.dur + 0.001, t0 + d)
        p = clean_params(ev.get("params"))
        ease = ev.get("ease") or "ease_in_out"
        style = self.style
        poses = style.poses()
        ch = self.chars.get(tgt)
        pr = self.props.get(tgt)

        def pose(name: str) -> Pose:
            if name == "hold" and ch is not None:
                name = ch.hold_name  # this person's way of holding things in this scene
            return poses.get(name, poses["stand"])

        if ch is not None:
            stand = pose(ch.base_pose_name if ch.base_pose_name in poses else "stand")
            if "expression" in p and a not in ("expression",):
                ex = style.expressions().get(p["expression"])
                if ex:
                    ch.faces.key(t0 + min(0.15, d * 0.3), ex, 0.25)
            if a == "transform":
                # explicit keyframe from the Animation Studio: hold, then ease to the given values
                for k, scale in (("x", self.W), ("y", self.H), ("scale", 1.0), ("opacity", 1.0)):
                    if isinstance(p.get(k), (int, float)) and not isinstance(p.get(k), bool):
                        ch.tr.hold_then_move(k, t0, t1, float(p[k]) * scale, ease)
                return
            if a in ("walk_to", "run_to", "enter", "exit", "step_back"):
                x0 = ch.tr.track("x").value_at(t0)
                if a == "enter":
                    side = p.get("from", "left")
                    xs = -0.15 * self.W if side == "left" else 1.15 * self.W
                    x1 = float(p["x"]) * self.W if "x" in p else x0
                    ch.tr.key("x", max(0.0, t0 - 1e-3), xs, "step")
                    ch.tr.key("opacity", max(0.0, t0 - 1e-3), 1.0, "step")
                    x0 = xs
                elif a == "exit":
                    side = p.get("to", "right")
                    x1 = 1.2 * self.W if side == "right" else -0.2 * self.W
                elif a == "step_back" and self._sitting(ch, t0):
                    x1 = x0  # recoils from the waist up and stays on the seat
                    cur = ch.poses.at(t0)
                    ch.poses.move(t0, t0 + d * 0.4, {**pose("step_back"), **{k: cur[k] for k in SEATED_KEYS if k in cur}}, "ease_out")
                    ch.poses.move(t1, t1 + 0.35, cur, "ease_in_out")
                elif a == "step_back":
                    f = ch.tr.track("facing").value_at(t0)
                    x1 = x0 - (1 if f >= 0 else -1) * self.W * float(p.get("distance", 0.045))
                    ch.poses.move(t0, t0 + d * 0.4, pose("step_back"), "ease_out")
                    ch.poses.move(t1, t1 + 0.35, stand, "ease_in_out")
                else:
                    if "to" in p and self._pos_of(p["to"], t0):
                        # stop just short of a thing; a person keeps a conversational distance, never inside them
                        tx = self._pos_of(p["to"], t0)[0]
                        gap = self.W * (0.14 if p["to"] in self.chars else 0.08)
                        gap = max(gap, self._stand_off(p["to"], t0))
                        side = 1 if tx > x0 else -1
                        lo, hi = 0.05 * self.W, 0.95 * self.W
                        x1 = tx - gap * side
                        if not lo <= x1 <= hi:  # no room on the near side: the far side, else stay where they are
                            x1 = tx + gap * side
                            if not lo <= x1 <= hi:
                                x1 = x0
                    else:
                        x1 = float(p.get("x", 0.5)) * self.W
                if a != "step_back":
                    dirn = 1.0 if x1 >= x0 else -1.0
                    ch.tr.key("facing", t0, ch.tr.track("facing").value_at(t0), "linear")
                    ch.tr.key("facing", t0 + 0.12, dirn, "ease_out")
                    ch.overlays.append(Overlay(t0, t1, "run" if a == "run_to" else "walk"))
                    if a == "run_to":
                        self.fx.append((t0, t0 + 0.5, "dust", x0, ch.tr.track("y").value_at(t0), ch.props.height * 0.15, 0))
                ch.tr.key("x", t0, x0, "linear")
                ch.tr.key("x", t1, x1, "ease_in_out" if a != "run_to" else "linear")
                if a in ("walk_to", "run_to") and "depth" in p:
                    # walking into or out of the room: feet climb toward the horizon as the figure shrinks
                    y_a, s_a = ch.tr.track("y").value_at(t0), ch.tr.track("scale").value_at(t0)
                    y_b, k = self.depth_place(float(p["depth"]))
                    base = s_a / max(0.4, (y_a / self.H - self.horizon) / max(1e-3, self.ground - self.horizon))
                    ch.tr.key("y", t0, y_a, "linear")
                    ch.tr.key("y", t1, y_b, "ease_in_out" if a != "run_to" else "linear")
                    ch.tr.key("scale", t0, s_a, "linear")
                    ch.tr.key("scale", t1, base * k, "ease_in_out" if a != "run_to" else "linear")
                    if abs(x1 - x0) < self.W * 0.06 and k * base > s_a:  # coming straight at the camera: turn to face it
                        ch.tr.key("facing", t0 + 0.12, 0.25 * dirn, "ease_out")
                if a == "exit":
                    ch.tr.key("opacity", t1, 0.0, "step")
            elif a == "jump":
                ch.poses.move(t0, t0 + d * 0.25, pose("jump_prep"), "ease_out")
                ch.poses.key(t0 + d * 0.42, pose("jump_air"), "overshoot")
                ch.poses.key(t0 + d * 0.78, pose("jump_air"), "linear")
                ch.poses.key(t0 + d * 0.86, pose("land"), "ease_in")
                ch.poses.key(t1, stand, "overshoot")
                ch.overlays.append(Overlay(t0 + d * 0.3, t0 + d * 0.84, "jump_lift", {"h": float(p.get("height", 0.22))}))
                if "dx" in p:
                    x0 = ch.tr.track("x").value_at(t0)
                    ch.tr.key("x", t0 + d * 0.3, x0, "linear")
                    ch.tr.key("x", t0 + d * 0.84, x0 + float(p["dx"]) * self.W, "ease_in_out")
                self.fx.append((t0 + d * 0.84, t0 + d * 0.84 + 0.45, "dust", ch.tr.track("x").value_at(t1), ch.tr.track("y").value_at(t1), ch.props.height * 0.14, 0))
            elif a == "fall":
                ch.poses.move(t0, t0 + d * 0.5, pose("fall"), "ease_in")
                ch.poses.key(t1, pose("lying"), "bounce")
                self.fx.append((t1 - 0.05, t1 + 0.4, "dust", ch.tr.track("x").value_at(t1), ch.tr.track("y").value_at(t1), ch.props.height * 0.2, 0))
            elif a in ("sit", "stand", "think", "shrug", "cower", "slump", "lean_in", "freeze", "determined", "talk", "point", "embrace", "celebrate"):
                name = {"talk": "talk", "freeze": "freeze"}.get(a, a)
                tgt_pose = pose(name)
                cur = ch.poses.at(t0)
                if a not in ("sit", "stand") and _seated(cur):
                    # Tip Short 2026-12-13: a woman sitting in a booth "froze" and stood up off her seat; a seated
                    # person thinks, talks, shrugs and freezes from the waist up and stays on the seat
                    tgt_pose = {**tgt_pose, **{k: cur[k] for k in SEATED_KEYS if k in cur}}
                ch.poses.move(t0, t0 + min(d, 0.45 if a not in ("sit", "stand") else d), tgt_pose, "anticipate_overshoot" if a in ("celebrate", "shrug") else ease)
                if a == "sit":
                    ch.base_pose_name = "sit"  # later gestures come back to the seat, not to standing
                elif a == "stand" and ch.base_pose_name == "sit":
                    ch.base_pose_name = "stand"
                if a == "point" and p.get("at"):
                    tp = self._pos_of(p["at"], t0)
                    if tp:
                        def target(t, ch=ch, tp=tp):
                            sk = ch.skeleton(t)
                            sx, sy = sk.joints["f_shoulder"]
                            ang = math.atan2(tp[1] - sy, tp[0] - sx)
                            reach = (ch.props.upper_arm + ch.props.forearm) * ch.height(t) * 0.98
                            return sx + math.cos(ang) * reach, sy + math.sin(ang) * reach
                        ch.ik.append((t0, t1, "f", target, 0.25))
                        f = 1.0 if tp[0] >= ch.tr.track("x").value_at(t0) else -1.0
                        ch.tr.key("facing", t0, ch.tr.track("facing").value_at(t0), "linear")
                        ch.tr.key("facing", t0 + 0.2, f, "ease_out")
                if a == "think":
                    ch.faces.key(t0 + 0.1, style.expressions()["curious"], 0.3)
                if a == "celebrate":
                    ch.overlays.append(Overlay(t0, t1, "celebrate"))
                    ch.overlays.append(Overlay(t0 + 0.05, t0 + min(d, 0.6), "jump_lift", {"h": 0.08}))
                    self.fx.append((t0 + 0.1, t0 + 0.9, "sparkle", ch.tr.track("x").value_at(t0) + ch.props.height * 0.3,
                                    ch.tr.track("y").value_at(t0) - ch.props.height * 1.1, ch.props.height * 0.06, 0))
                if a == "slump":
                    ch.faces.key(t0 + 0.1, style.expressions()["exhausted"], 0.4)
                if a == "embrace" and p.get("with") in self.chars:
                    other = self.chars[p["with"]]
                    ox = other.tr.track("x").value_at(t0)
                    mx = ch.tr.track("x").value_at(t0)
                    gap = ch.props.height * 0.2
                    tx = ox - gap if mx < ox else ox + gap
                    ch.tr.key("x", t0, mx, "linear")
                    ch.tr.key("x", t0 + d * 0.5, tx, "ease_out")
                    other.poses.move(t0 + d * 0.2, t0 + d * 0.5, pose("embrace"), "ease_out")
                if a in ("think", "shrug", "lean_in", "point", "talk", "determined") and not p.get("hold", False) and d < self.dur - t0 - 0.5:
                    ch.poses.move(t1, min(self.dur, t1 + 0.4), stand, "ease_in_out")
                elif p.get("hold") and name in poses and a != "embrace":
                    ch.base_pose_name = name  # a held pose is the new rest pose: later gestures return to it
                if a == "talk":
                    ch.overlays.append(Overlay(t0, t1, "talk"))
            elif a == "turn":
                cur = ch.tr.track("facing").value_at(t0)
                to = FACING.get(p.get("facing", ""), -1.0 if cur >= 0 else 1.0)
                ch.tr.key("facing", t0, cur, "linear")
                ch.tr.key("facing", t1, to, ease)
            elif a == "look":
                cur = ch.tr.track("facing").value_at(t0)
                direction = p.get("direction")
                gx = gy = 0.0
                head = 0.0
                if p.get("at"):
                    tp = self._pos_of(p["at"], t0)
                    if tp:
                        cx = ch.tr.track("x").value_at(t0)
                        f = 1.0 if tp[0] >= cx else -1.0
                        if f * cur < 0:
                            ch.tr.key("facing", t0, cur, "linear")
                            ch.tr.key("facing", t0 + min(d, 0.4), f, "ease_in_out")
                        hy = ch.skeleton(t0).joints["head"][1]
                        gy = max(-0.6, min(0.6, (tp[1] - hy) / (self.H * 0.25)))
                        head = gy * 14
                        gx = 0.5
                elif direction == "back":
                    ch.tr.key("facing", t0, cur, "linear")
                    ch.tr.key("facing", t0 + min(d, 0.45), -cur if abs(cur) > 0.2 else 1.0, "ease_in_out")
                    gx = 0.6
                elif direction in ("up", "down"):
                    gy = -0.7 if direction == "up" else 0.6
                    head = -16 if direction == "up" else 14
                elif direction in ("left", "right"):
                    f = 1.0 if direction == "right" else -1.0
                    gx = 0.7 * f * (1 if cur >= 0 else -1)
                ch.tr.key("gaze_x", t0, ch.tr.track("gaze_x").value_at(t0), "linear")
                ch.tr.key("gaze_x", t0 + min(d, 0.3), gx, "ease_out")
                ch.tr.key("gaze_y", t0, ch.tr.track("gaze_y").value_at(t0), "linear")
                ch.tr.key("gaze_y", t0 + min(d, 0.3), gy, "ease_out")
                if head:
                    cp = ch.poses.at(t0)
                    ch.poses.move(t0, t0 + min(d, 0.35), {**cp, "head": cp.get("head", 0) + head}, "ease_out")
            elif a in ("reach", "pick_up", "hold", "push", "pull", "give", "drop"):
                limb = p.get("limb", "f")
                prop_ref = p.get("prop") or p.get("at") or p.get("object")
                pa = self.props.get(prop_ref) if prop_ref else None
                if a == "drop":
                    for pp in self.props.values():
                        for i, (s0, s1, cref, lb) in enumerate(pp.attach):
                            if cref == ch.ref and s0 <= t0 < s1 and (prop_ref in (None, pp.ref)):
                                hx, hy = pp.base_pos(t0)
                                pp.attach[i] = (s0, t0, cref, lb)
                                ground = float(p.get("ground_y", self.ground)) * self.H
                                pp.tr.key("x", t0, hx, "step")
                                pp.tr.key("y", t0, hy, "step")
                                pp.tr.key("dx", t0, 0.0, "step")
                                pp.tr.key("dy", t0, 0.0, "step")
                                hit = self._gravity_drop(pp, t0, hy, ground, float(p.get("spin", 70)),
                                                         float(p.get("bounciness", BOUNCY.get(pp.pid, 0.32))))
                                self.impacts[ev.get("id") or f"drop@{t0}"] = hit
                                self.fx.append((hit - 0.04, hit + 0.36, "impact", hx, ground, ch.props.height * 0.1, 0))
                    ch.poses.move(t0, t0 + 0.3, stand, "ease_out")
                    return
                if pa is None:
                    ch.poses.move(t0, t0 + d * 0.5, pose("reach"), "ease_out")
                    ch.poses.move(t1, t1 + 0.3, stand)
                    return
                gp = self._pos_of(pa.ref, t0)
                cx = ch.tr.track("x").value_at(t0)
                f = 1.0 if gp[0] >= cx else -1.0
                ch.tr.key("facing", t0, ch.tr.track("facing").value_at(t0), "linear")
                ch.tr.key("facing", t0 + 0.15, f, "ease_out")
                # approach if the prop is out of reach
                reach_len = (ch.props.upper_arm + ch.props.forearm + ch.props.spine * 0.35) * ch.height(t0)
                if abs(gp[0] - cx) > reach_len and not self._sitting(ch, t0):
                    nx = gp[0] - f * reach_len * 0.7
                    ch.tr.key("x", t0, cx, "linear")
                    walk_t = min(d * 0.45, abs(nx - cx) / (self.W * 0.35))
                    ch.tr.key("x", t0 + walk_t, nx, "ease_in_out")
                    ch.overlays.append(Overlay(t0, t0 + walk_t, "walk"))
                    t0r = t0 + walk_t
                else:
                    t0r = t0
                contact = t0r + max(0.2, (t1 - t0r) * 0.5)
                low = gp[1] > ch.tr.track("y").value_at(t0) - ch.height(t0) * 0.35
                if a == "pick_up" or (a in ("reach", "hold") and low):
                    ch.poses.move(t0r, contact, self._fit_low_reach(ch, pose("crouch"), gp, contact, limb), "ease_in_out")
                elif a in ("push", "pull"):
                    ch.poses.move(t0r, contact, pose(a), "anticipate")
                elif a == "give":
                    ch.poses.move(t0r, contact, pose("give"), "ease_out")
                else:
                    ch.poses.move(t0r, contact, pose("reach"), "ease_out")

                def grip_target(t, pa=pa):
                    return self._pos_of(pa.ref, min(t, contact), free=True)

                if a in ("pick_up", "hold"):
                    ch.ik.append((t0r, contact + 0.3, limb, grip_target, max(0.15, (contact - t0r) * 0.85), 0.3))
                    pa.attach.append((contact, 1e9, ch.ref, limb))
                    ch.poses.move(contact + 0.05, min(self.dur, max(contact + 0.5, t1)), pose("hold"), "ease_in_out")
                elif a == "reach":
                    ch.ik.append((t0r, t1, limb, grip_target, max(0.15, (contact - t0r) * 0.85), min(0.3, max(0.05, t1 - contact))))
                    if not p.get("hold", True) or d < self.dur - t0 - 0.6:
                        ch.poses.move(t1, min(self.dur, t1 + 0.4), stand)
                elif a in ("push", "pull"):
                    dist = float(p.get("distance", 0.08)) * self.W * f * (1 if a == "push" else -1)
                    ch.ik.append((t0r, t1, limb, lambda t, pa=pa: self._pos_of(pa.ref, t), 0.2))
                    pa.tr.key("dx", contact, pa.tr.track("dx").value_at(contact), "linear")
                    pa.tr.key("dx", t1, pa.tr.track("dx").value_at(contact) + dist, "ease_in_out")
                    ch.tr.key("x", contact, ch.tr.track("x").value_at(contact), "linear")
                    ch.tr.key("x", t1, ch.tr.track("x").value_at(contact) + dist, "ease_in_out")
                    ch.overlays.append(Overlay(contact, t1, "walk"))
                    ch.poses.move(t1, min(self.dur, t1 + 0.4), stand)
                elif a == "give":
                    recv = self.chars.get(p.get("to", ""))
                    for i, (s0, s1, cref, lb) in enumerate(pa.attach):
                        if cref == ch.ref and s0 <= contact < s1:
                            pa.attach[i] = (s0, contact, cref, lb)
                    if recv:
                        def recv_target(t, recv=recv, ch=ch, limb=limb):
                            return ch.hand(t, limb)
                        recv.poses.move(t0r, contact, pose("reach"), "ease_out")
                        recv.ik.append((t0r, contact + 0.3, "f", recv_target, max(0.15, (contact - t0r) * 0.85), 0.3))
                        pa.attach.append((contact, 1e9, recv.ref, "f"))
                        recv.poses.move(contact + 0.1, contact + 0.5, pose("hold"))
                    ch.poses.move(contact + 0.1, contact + 0.5, stand)
            elif a == "wave":
                ch.poses.move(t0, t0 + 0.3, pose("wave"), "ease_out")
                ch.overlays.append(Overlay(t0 + 0.2, t1, "wave"))
                ch.poses.move(t1, min(self.dur, t1 + 0.35), stand)
            elif a == "react":
                ch.poses.move(t0, t0 + min(0.25, d * 0.4), pose("react"), "overshoot")
                exn = p.get("expression", "surprised")
                ex = style.expressions().get(exn)
                if ex:
                    ch.faces.key(t0, ex, 0.12)
                if not p.get("hold", False):
                    ch.poses.move(t1, min(self.dur, t1 + 0.45), stand)
                hx, hy = ch.skeleton(t0).joints["head"]
                self.fx.append((t0, t0 + 0.4, "impact", hx, hy, ch.props.height * 0.22, 0))
            elif a in ("nod", "shake_head"):
                ch.overlays.append(Overlay(t0, t1, a))
            elif a == "tremble":
                ch.overlays.append(Overlay(t0, t1, "tremble", {"amp": float(p.get("amp", 1.0))}))
            elif a == "expression":
                ex = style.expressions().get(p.get("expression", "neutral"))
                if ex:
                    ch.faces.key(t0, ex, min(d, 0.5))
            elif a in ("draw_on", "prop_reveal"):
                ch.tr.key("opacity", t0, 0.0, "linear")
                ch.tr.key("opacity", t1, 1.0, "ease_out")
            elif a in ("prop_hide", "text_hide"):
                ch.tr.key("opacity", t0, ch.tr.track("opacity").value_at(t0), "linear")
                ch.tr.key("opacity", t1, 0.0, "ease_in")
            elif a == "idle":
                pass
            return

        if pr is not None:
            if a == "transform":
                for k, scale in (("x", self.W), ("y", self.H), ("scale", 1.0), ("rotation", 1.0), ("opacity", 1.0)):
                    if isinstance(p.get(k), (int, float)) and not isinstance(p.get(k), bool):
                        pr.tr.hold_then_move(k, t0, t1, float(p[k]) * scale, ease)
            elif a in ("prop_move",):
                for k_src, k_dst, scale in (("x", "x", self.W), ("y", "y", self.H)):
                    if k_src in p:
                        pr.tr.hold_then_move(k_dst, t0, t1, float(p[k_src]) * scale, ease)
                for k_src, k_dst, scale in (("dx", "x", self.W), ("dy", "y", self.H)):
                    if k_src in p:
                        cur = pr.tr.track(k_dst).value_at(t0)
                        pr.tr.hold_then_move(k_dst, t0, t1, cur + float(p[k_src]) * scale, ease)
                if "rotation" in p:
                    pr.tr.hold_then_move("rotation", t0, t1, float(p["rotation"]), ease)
                if "scale" in p:
                    pr.tr.hold_then_move("scale", t0, t1, float(p["scale"]), ease)
            elif a == "drag":
                m0, m1 = drag_phases(t0, d)
                x0, y0 = pr.tr.track("x").value_at(m0), pr.tr.track("y").value_at(m0)
                tx, ty = _drag_target(p, x0, y0, self.W, self.H)
                pr.tr.hold_then_move("x", m0, m1, tx, "ease_in_out")
                pr.tr.hold_then_move("y", m0, m1, ty, "ease_in_out")
            elif a == "prop_state":
                for k, v in p.items():
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        trk = pr.state_tracks.setdefault(k, Track(float(pr.pdef.defaults.get(k, 0)) if pr.pdef else 0.0))
                        cur = trk.value_at(t0)
                        if not trk.keys:
                            trk.add(0, cur, "linear")
                        trk.add(t0, cur, "linear")
                        trk.add(t1, float(v), ease)
                    else:
                        pr.static_state[k] = v
            elif a in ("prop_reveal", "draw_on"):
                pr.tr.key("opacity", t0, 0.0 if pr.tr.track("opacity").value_at(t0) < 0.01 else pr.tr.track("opacity").value_at(t0), "linear")
                pop = self.style.traits.prop_reveal == "pop"
                if a == "draw_on" and pop:
                    pr.tr.key("opacity", t0 + 0.01, 1.0, "step")
                    pr.tr.key("progress", t0, 0.0, "linear")
                    pr.tr.key("progress", t1, 1.0, "ease_in_out")
                else:
                    pr.tr.key("progress", t0, 1.0, "step")
                    pr.tr.key("opacity", t1, 1.0, ease)
                    if pop:
                        pr.tr.key("scale", t0, pr.tr.track("scale").value_at(t0) * 0.6, "step")
                        pr.tr.key("scale", t1, pr.tr.track("scale").value_at(t0 - 1e-3) or 1.0, "overshoot")
            elif a == "prop_hide":
                pr.tr.key("opacity", t0, pr.tr.track("opacity").value_at(t0), "linear")
                pr.tr.key("opacity", t1, 0.0, "ease_in")
            elif a == "prop_bounce":
                pr.overlays.append(Overlay(t0, t1, "bounce"))
            elif a == "prop_shake":
                pr.overlays.append(Overlay(t0, t1, "shake"))
            elif a == "prop_fall":
                ground = float(p.get("ground_y", self.ground)) * self.H
                y0 = pr.tr.track("y").value_at(t0)
                pr.tr.key("y", t0, y0, "linear")
                rot0 = pr.tr.track("rotation").value_at(t0)
                pr.tr.key("rotation", t0, rot0, "linear")
                hit = self._gravity_drop(pr, t0, y0, ground, float(p.get("rotation", 80)) - rot0,
                                         float(p.get("bounciness", BOUNCY.get(pr.pid, 0.32))))
                self.impacts[ev.get("id") or f"fall@{t0}"] = hit
                self.fx.append((hit - 0.04, hit + 0.36, "impact", pr.tr.track("x").value_at(hit), ground, self.char_unit * 12, 0))
            elif a == "shadow_approach":
                dx = float(p.get("dx", -0.05)) * self.W
                pr.tr.hold_then_move("x", t0, t1, pr.tr.track("x").value_at(t0) + dx, "ease_in_out")
                sc = pr.tr.track("scale").value_at(t0)
                pr.tr.hold_then_move("scale", t0, t1, sc * float(p.get("grow", 1.05)), "ease_in_out")
                if pr.pid == "shadow_figure":
                    trk = pr.state_tracks.setdefault("reach", Track(0.0))
                    cur = trk.value_at(t0)
                    trk.add(t0, cur, "linear")
                    trk.add(t1, min(1.0, cur + float(p.get("reach", 0.25))), "ease_in_out")
                if pr.tr.track("opacity").value_at(t0) < 0.99:
                    pr.tr.hold_then_move("opacity", t0, t1, 1.0, "ease_in")
            elif a in ("light_on", "light_off"):
                key = {"lamp": "on", "flashlight": "on", "candle": "lit", "tv": "on", "phone": "screen", "laptop": "screen",
                       "streetlight": "on", "car": "lights", "car_side": "lights", "bulb": "on"}.get(pr.pid)
                if key:
                    trk = pr.state_tracks.setdefault(key, Track(float(pr.pdef.defaults.get(key, 1))))
                    cur = trk.value_at(t0)
                    trk.add(t0, cur, "linear")
                    trk.add(t0 + min(d, 0.12), 1.0 if a == "light_on" else 0.0, "step")
            elif a == "text_reveal":
                pr.tr.key("opacity", t0, 0.0, "linear")
                pr.tr.key("opacity", t1, 1.0)
            return

        if tgt in self.texts:
            ta = self.texts[tgt]
            if a == "text_reveal" or a == "draw_on":
                ta.start = t0
            elif a == "text_hide":
                ta.hide_at = t0
            elif a == "drag":
                m0, m1 = drag_phases(t0, d)
                sp = ta.spec
                x0 = float(sp.get("x", 0.5)) * self.W + sum(m[2] for m in ta.moves)
                y0 = float(sp.get("y", 0.2)) * self.H + sum(m[3] for m in ta.moves)
                tx, ty = _drag_target(p, x0, y0, self.W, self.H)
                ta.moves.append((m0, m1, tx - x0, ty - y0))
            elif a == "emphasis":
                ta.underline_at = t0
                if p.get("words"):
                    ta.emph_extra = list(p["words"])
            return

        if tgt in self.lights:
            la = self.lights[tgt]
            if a == "light_on":
                la.tr.hold_then_move("intensity", t0, t0 + min(d, 0.15), float(la.spec.get("intensity", 1.0)) or 1.0, "ease_out")
            elif a == "light_off":
                la.tr.hold_then_move("intensity", t0, t0 + min(d, 0.12), 0.0, "ease_in")
            elif a == "light_flicker":
                la.flicker.append((t0, t1))
            elif a == "light_move":
                if "x" in p:
                    la.tr.hold_then_move("x", t0, t1, float(p["x"]) * self.W, ease)
                if "dx" in p:
                    la.tr.hold_then_move("x", t0, t1, la.tr.track("x").value_at(t0) + float(p["dx"]) * self.W, ease)
                if "y" in p:
                    la.tr.hold_then_move("y", t0, t1, float(p["y"]) * self.H, ease)
                if "angle" in p:
                    la.tr.hold_then_move("angle", t0, t1, float(p["angle"]), ease)
                if "dangle" in p:
                    la.tr.hold_then_move("angle", t0, t1, la.tr.track("angle").value_at(t0) + float(p["dangle"]), ease)
                if "intensity" in p:
                    la.tr.hold_then_move("intensity", t0, t1, float(p["intensity"]), ease)
            return

        if a == "ambient_change":
            cur = self.ambient.value_at(t0)
            self.ambient.add(t0, cur, "linear")
            self.ambient.add(t1, float(p.get("level", 0.3)), ease)
        elif a == "fx":
            x = float(p.get("x", 0.5)) * self.W
            y = float(p.get("y", 0.5)) * self.H
            self.fx.append((t0, t1, p.get("kind", "sparkle"), x, y, float(p.get("size", 0.06)) * self.W, float(p.get("angle", 0))))
        elif a in ("camera_push", "camera_pull"):
            z0 = self.cam.track("zoom").value_at(t0)
            amt = float(p.get("amount", 0.1))
            self.cam.hold_then_move("zoom", t0, t1, max(1.0, z0 + (amt if a == "camera_push" else -amt)), ease)
        elif a == "camera_pan":
            self.cam.hold_then_move("dx", t0, t1, self.cam.track("dx").value_at(t0) + float(p.get("dx", 0.05)) * self.W, ease)
            if self.cam.track("zoom").value_at(t0) < 1.05:
                self.cam.hold_then_move("zoom", t0, t0 + 0.01, 1.08, "linear")
        elif a == "camera_shake":
            self.cam.key("shake", t0, float(p.get("amount", 0.5)), "step")
            self.cam.key("shake", t1, 0.0, "ease_out")

    # ---------------------------------------------------------------- camera operator
    FOLLOW_LAG = 0.35      # s: the operator reacts a beat after the subject moves, and settles a beat after it stops
    FOLLOW_SHARE = 0.85    # the frame keeps up with most of the move; the subject drifts a little within it

    def _shot_subjects(self, i: int, sh: dict, zoom: float) -> list[str]:
        """The characters a framed shot is about: those inside the frame when the shot starts."""
        cache = self.__dict__.setdefault("_subj", {})
        if i not in cache:
            t0 = float(sh.get("start", 0))
            fx = float(sh.get("focus_x", 0.5)) * self.W
            half = self.W / (2 * zoom)
            cache[i] = [ref for ref, ch in self.chars.items()
                        if ch.tr.sample(t0)["opacity"] > 0.5 and abs(ch.tr.sample(t0)["x"] - fx) < half * 0.9]
        return cache[i]

    def _follow_dx(self, i: int, sh: dict, zoom: float, t: float) -> float:
        """How far the operator has panned to keep the shot's subjects framed as they walk: a lagged, eased follow."""
        if zoom < 1.05:
            return 0.0
        refs = self._shot_subjects(i, sh, zoom)
        if not refs:
            return 0.0
        t0 = float(sh.get("start", 0))
        out = 0.0
        for ref in refs:
            tr = self.chars[ref].tr
            x0 = tr.sample(t0)["x"]
            # average position over the lag window: a smooth start and stop, never a jump at a step
            xs = [tr.sample(max(t0, t - self.FOLLOW_LAG * k / 4))["x"] for k in range(5)]
            out += sum(xs) / len(xs) - x0
        return out / len(refs) * self.FOLLOW_SHARE

    def _handheld(self, t: float, zoom: float) -> tuple[float, float]:
        """A held camera is never perfectly still: a slow, small drift on framed shots, a little more when it is tense."""
        if zoom < 1.03:
            return 0.0, 0.0
        amp = (0.0032 if self.__dict__.get("_tense") else 0.0013) * self.W * min(1.0, (zoom - 1.0) * 3)
        ph = (self.seed_cam % 97) * 0.37
        dx = math.sin(t * 2 * math.pi * 0.23 + ph) + 0.6 * math.sin(t * 2 * math.pi * 0.41 + ph * 1.7) \
            + 0.3 * math.sin(t * 2 * math.pi * 0.83 + ph * 2.3)
        dy = math.sin(t * 2 * math.pi * 0.19 + ph * 0.6) + 0.5 * math.sin(t * 2 * math.pi * 0.57 + ph * 1.3)
        return dx * amp / 1.9, dy * amp * 0.7 / 1.5

    # ---------------------------------------------------------------- evaluate
    def camera_at(self, t: float) -> tuple[float, float, float, float, float]:
        s = self.cam.sample(t)
        zoom = max(1.0, s["zoom"])
        fx, fy = self.W / 2, self.H / 2
        if self.shots:
            cur, ci = self.shots[0], 0
            for k, sh in enumerate(self.shots):
                if sh.get("start", 0) <= t + 1e-6:
                    cur, ci = sh, k
            zoom = max(1.0, zoom * float(cur.get("zoom", 1.0)))
            fx, fy = float(cur.get("focus_x", 0.5)) * self.W, float(cur.get("focus_y", 0.5)) * self.H
            fx += self._follow_dx(ci, cur, zoom, t)
            hx, hy = self._handheld(t, zoom)
            fx, fy = fx + hx, fy + hy
        elif self.scene.get("camera"):
            c = self.scene["camera"]
            fx = lerp(self.W / 2, float(c.get("focus_x", 0.5)) * self.W, min(1.0, (zoom - 1) * 4))
            fy = lerp(self.H / 2, float(c.get("focus_y", 0.5)) * self.H, min(1.0, (zoom - 1) * 4))
        cx, cy = fx + s["dx"], fy + s["dy"]
        hw, hh = self.W / (2 * zoom), self.H / (2 * zoom)
        cx = min(max(cx, hw), self.W - hw)
        cy = min(max(cy, hh), self.H - hh)
        ox = oy = 0.0
        if s["shake"] > 0.001:
            k = s["shake"] * self.W * 0.008
            ox = math.sin(t * 53.0) * k + math.sin(t * 31.0) * k * 0.5
            oy = math.cos(t * 47.0) * k
        return cx, cy, zoom, ox, oy

    def max_zoom(self) -> float:
        z = 1.0
        n = max(2, int(self.dur * 10))
        for i in range(n + 1):
            z = max(z, self.camera_at(self.dur * i / n)[2])
        return z + (0.02 if any(self.cam.track("shake").keys) else 0.0)

    def frame(self, t: float, frame_index: int = 0) -> FrameState:
        chars = sorted((c.state(t) for c in self.chars.values()), key=lambda c: c.layer)
        props = [p.state(t) for p in self.props.values()]
        texts = [s for s in (ta.state(t) for ta in self.texts.values()) if s is not None]
        lights = [l.state(t) for l in self.lights.values()]
        fx = []
        for (t0, t1, kind, x, y, size, ang) in self.fx:
            if t0 <= t <= t1:
                fx.append(FxState(kind, x, y, size, (t - t0) / max(1e-3, t1 - t0), ang, int(t0 * 100)))
        scrim = 0.0
        op = self.scene.get("opening")
        if op and self.style.traits.opening_scrim:
            end = max([float(tx.get("end") or self.dur) for tx in self.scene.get("texts", []) if tx.get("ref", "").startswith("open_")] or [self.dur])
            scrim = 1.0 - smoothstep(end - 0.1, end + 0.5, t)
        return FrameState(t, self.scene_start + t, frame_index, chars, props, texts, lights, fx, self.camera_at(t),
                          self.ambient.value_at(t), {}, scrim)

    # ---------------------------------------------------------------- analysis
    def local_motion_profile(self, step: float = 1 / 10) -> list[tuple[float, float]]:
        """Measured local picture motion (characters' joints + prop transforms/states), camera excluded.

        Used by the quality system to verify the static-window rules on the *compiled* animation,
        not just on the plan."""
        out = []
        prev = None
        t = 0.0
        while t <= self.dur + 1e-6:
            sig = []
            for c in self.chars.values():
                st = c.state(t)
                if st.opacity < 0.05:
                    sig.extend([0] * 8)
                    continue
                sk = solve_skeleton({k: v for k, v in st.pose.items()}, c.props, st.x, st.y, st.scale, st.facing)
                for jn in ("head", "f_hand", "b_hand", "f_foot", "b_foot", "chest"):
                    sig.extend(sk.joints[jn])
                f = st.face
                sig.extend([f.mouth_curve * 40, f.mouth_open * 40, f.eye_open * 30, f.brow_y * 30, f.brow_l, f.happy_eyes * 30])
            for p in self.props.values():
                st = p.state(t)
                sig.extend([st.x, st.y, st.rotation * 2, st.scale * 50, st.opacity * 60, st.progress * 60])
                sig.extend(float(v) * 40 for k, v in st.params.items() if k != "_t" and isinstance(v, (int, float)))
            for l in self.lights.values():
                s = l.tr.sample(t)
                sig.extend([s["x"], s["y"], s["intensity"] * 60, s["angle"]])
            sig.append(self.ambient.value_at(t) * 80)
            if prev is not None and len(prev) == len(sig):
                # remove the idle breathing contribution with a dead-band
                mv = sum(abs(a - b) for a, b in zip(sig, prev))
                out.append((round(t, 3), mv))
            prev = sig
            t += step
        return out


def impact_times(scene: dict, style) -> dict[str, float]:
    """When each dropped or falling prop in a scene first hits the floor (scene time), so its thud lands on it."""
    try:
        rt = SceneRuntime(scene, style, "long", 1920, 1080, 30, 0.0)
    except Exception:
        return {}
    return dict(rt.impacts)


def footstep_times(scene: dict, style, fmt: str = "long") -> list[dict]:
    """When each foot of each walking or running character lands (scene time), read from the same planted-feet gait
    the drawing uses: a foot comes down every stride of body travel, and the trailing foot settles when the walk ends.
    Returns [{"t", "ref", "kind": "walk"|"run", "t0"}] sorted by time."""
    w, h = (1920, 1080) if fmt == "long" else (1080, 1920)
    try:
        rt = SceneRuntime(scene, style, fmt, w, h, 30, 0.0)
    except Exception:
        return []
    gait = style.gait()
    out = []
    for ref, ch in rt.chars.items():
        for ov in ch.overlays:
            if ov.kind not in ("walk", "run") or ov.t1 - ov.t0 < 0.2:
                continue
            g = gait[ov.kind]
            x0 = ch.tr.track("x").value_at(ov.t0)
            travel = abs(ch.tr.track("x").value_at(ov.t1) - x0)
            times = []
            if travel < 1.0:  # walking on the spot: a foot comes down each half cycle
                per = math.pi / (5.0 if ov.kind == "walk" else 8.5)
                times = [float(t) for t in np.arange(ov.t0 + per, ov.t1 - 0.05, per)]
            else:
                k_last = 0
                for t in np.arange(ov.t0, ov.t1 + 1e-6, 1 / 240):
                    smp = ch.tr.sample(float(t))
                    stride = g["stride"] * ch.props.height * smp["scale"]
                    k = int(abs(smp["x"] - x0) / max(1.0, stride))
                    if k > k_last:
                        times.append(float(t))
                        k_last = k
                if not times or times[-1] < ov.t1 - 0.2:
                    times.append(ov.t1 - 0.05)  # the trailing foot comes down beside the other as the walk ends
            out += [{"t": round(t, 3), "ref": ref, "kind": ov.kind, "t0": ov.t0} for t in times]
    return sorted(out, key=lambda e: e["t"])


def flutters(prop_id: str) -> bool:
    return prop_id in FLUTTER
