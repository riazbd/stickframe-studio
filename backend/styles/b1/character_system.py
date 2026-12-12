"""B1 characters: bright, friendly cartoon people for explainers, drawn with the shared toon engine (rendering/toon.py).

Grammar (independent of B4): a little rounder and bigger-headed than B4's cast, warm daylight wardrobe, a softer
lighter cel shade and a slightly heavier outline. Ada, the recurring host, keeps her face and hair in every video so
viewers know her; her outfit changes. Everyone else is dressed fresh for every video from the cast seed.
"""
from __future__ import annotations

import hashlib
import random

from ...animation.rig import Pose, RigProportions, apply_hand_ik, hand_to_chin, feet_free, make_pose, plant_feet, solve_skeleton
from ...animation.state import CharacterState
from ...rendering import toon
from ...rendering.canvas import Canvas

CAST: dict[str, dict] = {
    "b1_pip": {"name": "Pip", "role": "curious everyday hero", "height": 1.0,
               "notes": "Default protagonist for what-if stories; looks change every video."},
    "b1_juno": {"name": "Juno", "role": "quick-thinking friend", "height": 0.96,
                "notes": "Quick-thinking friend; looks change every video."},
    "b1_theo": {"name": "Theo", "role": "skeptic / scientist", "height": 1.04,
                "notes": "Skeptic or scientist, usually with glasses."},
    "b1_ada": {"name": "Ada", "role": "mentor / expert", "height": 1.0,
               "notes": "Recurring host: dark top bun and the same face in every video; outfit changes."},
    "b1_kit": {"name": "Kit", "role": "child", "height": 0.68, "kid": True,
               "notes": "Child proportions."},
}

LINE_W = 0.0072       # outline width as fraction of height
BASE_HEIGHT = {"short": 600.0, "long": 540.0}  # = TRAITS.char_height

SKIN = ["#f6d8c0", "#eec1a0", "#e0a882", "#cf9470", "#b47a55", "#946043", "#744a33", "#f3c9a6"]
HAIR = ["#1a1512", "#3a2a1e", "#5e3a24", "#8a4a2a", "#b5652e", "#c9a064", "#e0c27a", "#2c2c34", "#6b3b5a"]
TOPS = ["#e2574c", "#f0a43a", "#3fa37a", "#3b7bd4", "#8a5cc7", "#e07aa8", "#2fb3b3", "#f2d04b", "#5a6e8c", "#d9643a",
        "#7cb342", "#ffffff", "#264653", "#c0392b"]
BOTTOMS = ["#2f3a52", "#3d4f7a", "#5b4a3a", "#2a2a33", "#7a6a55", "#4a6a8a", "#c9b48a", "#3a4a3a"]
SHOES = ["#2a2a30", "#f2efe8", "#c0392b", "#3b7bd4", "#6b4a33", "#f0a43a"]
EYES = ["#5a3a24", "#3f7a4a", "#3b6aa8", "#6a4a2a", "#2a2a2a", "#8a6a3a"]

ROLE_WARDROBE = {
    "b1_pip": {"hair": ["messy", "short", "tuft", "spiky", "wavy"], "top": ["tshirt", "hoodie", "longsleeve", "sweater", "jacket"],
               "bottom": ["pants", "pants", "shorts"], "acc": [(), (), ("scarf",)]},
    "b1_juno": {"hair": ["ponytail", "bob", "long", "bun", "wavy"], "top": ["tshirt", "jacket", "sweater", "longsleeve"],
                "bottom": ["pants", "skirt", "shorts"], "acc": [(), ("scarf",), ()], "female": True},
    "b1_theo": {"hair": ["spiky", "short", "wavy", "messy"], "top": ["longsleeve", "sweater", "blazer", "jacket"],
                "bottom": ["pants"], "acc": [("glasses",), ("glasses",), ("glasses", "stubble")]},
    "b1_ada": {"hair": ["bun"], "hairs": ["#2a1c14"], "skins": ["#c98f6a"], "eyes": ["#5a3a24"],
               "top": ["blazer", "blazer", "jacket"], "bottom": ["pants", "skirt"], "acc": [("tie",)], "female": True,
               "tops": ["#2f7a5a", "#3b5a8a", "#6a3b5a", "#3a3a48", "#8a5a2a"]},
    "b1_kit": {"hair": ["tuft", "messy", "ponytail", "spiky"], "top": ["tshirt", "hoodie", "sweater"], "bottom": ["shorts", "pants"],
               "acc": [()]},
}


def look_for(character_id: str, cast_seed: str | None) -> toon.Look:
    """The character's outfit for this video; the same seed always gives the same look."""
    w = ROLE_WARDROBE.get(character_id, ROLE_WARDROBE["b1_pip"])
    rng = random.Random(int(hashlib.sha256(f"b1|{cast_seed or 'default'}|{character_id}".encode()).hexdigest()[:12], 16))
    top = rng.choice(w.get("tops", TOPS))
    bottom = rng.choice(BOTTOMS)
    return toon.Look(skin=rng.choice(w.get("skins", SKIN)), hair=rng.choice(w.get("hairs", HAIR)), hair_style=rng.choice(w["hair"]),
                     top=top, top_style=rng.choice(w["top"]), top_inner=rng.choice(["#ffffff", "#f2e8d0", "#dfe8f2"]),
                     bottom=bottom, bottom_style=rng.choice(w["bottom"]), shoes=rng.choice(SHOES),
                     accessory=rng.choice(w["acc"]), accent=rng.choice(["#e2574c", "#f2d04b", "#3fa37a", "#3b7bd4"]),
                     eye=rng.choice(w.get("eyes", EYES)), female=bool(w.get("female")), line="#22252e", line_w=LINE_W,
                     shade=0.84, build=rng.uniform(0.94, 1.12) if character_id != "b1_kit" else 1.0)


def proportions(character_id: str, fmt: str) -> RigProportions:
    b = CAST.get(character_id, CAST["b1_pip"])
    return toon.toon_proportions(BASE_HEIGHT.get(fmt, 600.0) * b.get("height", 1.0), head_r=0.098, kid=bool(b.get("kid")))


# Exaggerated B1 pose library (independent from B4's restrained library).
POSES: dict[str, Pose] = {
    "stand": make_pose(fs=10, fe=8, bs=-10, be=8, fh=3, fk=2, bh=-3, bk=2),
    "idle": make_pose(fs=6, fe=12, bs=-8, be=10, fh=4, fk=3, bh=-4, bk=2, head=-3),
    "think": make_pose(fs=78, fe=138, bs=-4, be=100, head=-10, lean=-3, chin=1),
    "point": make_pose(fs=88, fe=0, bs=-14, be=16, lean=5, fh=8, bh=-6, fpt=1),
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

GAIT = {
    "walk": {"hip": 26, "knee": 34, "arm": 30, "elbow": 22, "lean": 4, "bob": 0.012, "stride": 0.32},
    "run": {"hip": 44, "knee": 78, "arm": 58, "elbow": 82, "lean": 16, "bob": 0.03, "stride": 0.55},
}


def draw(cv: Canvas, st: CharacterState, boil: int, fmt: str, light_dir: float = -1.0, cast_seed: str | None = None) -> None:
    prop = proportions(st.character_id, fmt)
    sk = solve_skeleton(st.pose, prop, st.x, st.y, st.scale, st.facing, st.grounded)
    plant_feet(sk, prop, st.steps, lifted=feet_free(st.pose, st.grounded, st.steps))
    hand_to_chin(sk, prop, st.pose.get("chin", 0.0))
    for limb, (target, w) in st.ik.items():
        apply_hand_ik(sk, prop, limb, target, w)
    look = look_for(st.character_id, cast_seed)
    toon.draw_person(cv, sk, prop, look, st.face, st.talking, op=st.opacity, light_dir=light_dir, shadow=st.shadow, mouth_shape=st.mouth_shape,
                     grounded=st.grounded, lift=st.pose.get("lift", 0),
                     closed_hands=("point" if st.pose.get("fpt", 0) > 0.5 else st.pose.get("fe", 0) > 100, st.pose.get("be", 0) > 100))
