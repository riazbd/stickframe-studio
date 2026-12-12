"""B4 characters: cartoon people for night-thriller stories, drawn with the shared toon engine (rendering/toon.py).

Grammar (independent of B1): about six and a half heads tall, muted night palettes, firm dark outline, one cel-shade
band away from the key light, almond eyes with coloured irises. Each role keeps what makes it readable (the
Stranger's wide hat and long coat, the officer's cap and uniform, the child's size), and everything else (skin,
hair, clothes, colours) is dressed fresh for every video from the cast seed, so two videos never share a cast look.
"""
from __future__ import annotations

import hashlib
import random

from ...animation.rig import Pose, RigProportions, apply_hand_ik, hand_to_chin, feet_free, make_pose, plant_feet, solve_skeleton
from ...animation.state import CharacterState
from ...rendering import toon
from ...rendering.canvas import Canvas

CAST: dict[str, dict] = {
    "b4_rowan": {"name": "Rowan", "role": "protagonist", "height": 1.0,
                 "notes": "Default survival-story protagonist; looks change every video."},
    "b4_mara": {"name": "Mara", "role": "companion", "height": 0.96,
                "notes": "Companion; looks change every video."},
    "b4_eli": {"name": "Eli", "role": "younger sibling / friend", "height": 0.9,
               "notes": "Younger, usually in a hoodie with the hood up or down."},
    "b4_officer": {"name": "Officer Hale", "role": "authority figure", "height": 1.04,
                   "notes": "Peaked cap and uniform."},
    "b4_stranger": {"name": "The Stranger", "role": "threat / unknown figure", "height": 1.1,
                    "notes": "Tall, wide-brim hat and long dark coat. Unsettling stillness; reserved for threat beats."},
    "b4_kid": {"name": "Pell", "role": "child", "height": 0.66, "kid": True,
               "notes": "Child proportions."},
}

LIMB_W = 0.0062  # outline width, fraction of height (toon.Look.line_w)
BASE_HEIGHT = {"short": 660.0, "long": 480.0}

# Night-thriller wardrobe: muted, slightly cool colours that sit on the painted night rooms.
SKIN = ["#f3d2b8", "#e8b894", "#d9a27c", "#c98e66", "#a96f4c", "#8d5a3c", "#6e4430", "#f0c4a0"]
HAIR = ["#151210", "#2b2420", "#3d2a1e", "#5a2e24", "#7a3324", "#6b4a2f", "#8a6a45", "#b98b55", "#1e1e24"]
TOPS = ["#3d5a6c", "#4a6b52", "#7d3b4a", "#5b4a6e", "#8a5a34", "#2f4e5e", "#6b6f78", "#a0442f", "#3c4660", "#7a6a3a",
        "#2e5a4c", "#6a2f3f", "#c08a3e", "#4f5a2a"]
BOTTOMS = ["#2f3440", "#262a36", "#3b4c6b", "#2a2a33", "#4a4038", "#1f2638", "#55504a", "#33403a"]
SHOES = ["#1f1f24", "#3a2a20", "#5a4030", "#2a2f3a", "#e8e4dc", "#7a2f2a"]
EYES = ["#3a2a20", "#4a6a3a", "#3b5878", "#5a4030", "#2a2a2a", "#6a5a3a"]

ROLE_WARDROBE = {
    "b4_rowan": {"hair": ["messy", "short", "wavy", "spiky", "tuft"], "top": ["hoodie", "jacket", "tshirt", "longsleeve", "coat"],
                 "bottom": ["pants", "pants", "pants", "shorts"], "acc": [(), (), ("glasses",), ("stubble",), ("scarf",)]},
    "b4_mara": {"hair": ["bob", "ponytail", "long", "bun", "wavy"], "top": ["jacket", "longsleeve", "sweater", "coat", "tshirt"],
                "bottom": ["pants", "skirt", "pants"], "acc": [(), (), ("scarf",), ("glasses",)], "female": True},
    "b4_eli": {"hair": ["hood", "hood", "messy", "spiky"], "top": ["hoodie"], "bottom": ["pants", "shorts"], "acc": [()]},
    "b4_officer": {"hair": ["cap"], "top": ["uniform"], "bottom": ["pants"], "acc": [("badge",)],
                   "tops": ["#1f2a44", "#2a3654", "#25303f", "#2f3b2a"], "bottoms": ["#1f2638", "#1d222c"]},
    "b4_stranger": {"hair": ["hat"], "top": ["coat"], "bottom": ["pants"], "acc": [(), ("stubble",)],
                    "tops": ["#2d2b2a", "#1f2226", "#2a2420", "#30282c"], "bottoms": ["#1d1c1c", "#18191c"], "hairs": ["#1a1a1f", "#24201c"]},
    "b4_kid": {"hair": ["messy", "short", "ponytail", "spiky", "tuft"], "top": ["tshirt", "hoodie", "sweater"],
               "bottom": ["shorts", "pants"], "acc": [()],
               "tops": ["#c08a3e", "#a0442f", "#4a6b52", "#3b5878", "#7d3b4a", "#d0a846"]},
}


def look_for(character_id: str, cast_seed: str | None) -> toon.Look:
    """The character's outfit for this video. The same seed always gives the same look (stable across scenes)."""
    w = ROLE_WARDROBE.get(character_id, ROLE_WARDROBE["b4_rowan"])
    key = f"{cast_seed or 'default'}|{character_id}"
    rng = random.Random(int(hashlib.sha256(key.encode()).hexdigest()[:12], 16))
    top_style = rng.choice(w["top"])
    hair_style = rng.choice(w["hair"])
    top = rng.choice(w.get("tops", TOPS))
    bottom = rng.choice(w.get("bottoms", BOTTOMS))
    if bottom == top:
        bottom = BOTTOMS[0]
    hair = rng.choice(w.get("hairs", HAIR))
    return toon.Look(skin=rng.choice(SKIN), hair=hair if hair_style != "hood" else rng.choice(HAIR), hair_style=hair_style,
                     top=top, top_style=top_style, top_inner=rng.choice(["#e9e4da", "#cfd6dd", "#d8c9a8", "#3a3a40"]),
                     bottom=bottom, bottom_style=rng.choice(w["bottom"]), shoes=rng.choice(SHOES),
                     accessory=rng.choice(w["acc"]), accent=rng.choice(["#c9463d", "#d9a441", "#3f7a8a", "#8a3f6a"]),
                     eye=rng.choice(EYES), female=bool(w.get("female")), line_w=LIMB_W,
                     build=rng.uniform(0.92, 1.1) if character_id != "b4_kid" else 1.0)


def proportions(character_id: str, fmt: str) -> RigProportions:
    b = CAST.get(character_id, CAST["b4_rowan"])
    return toon.toon_proportions(BASE_HEIGHT.get(fmt, 560.0) * b.get("height", 1.0), kid=bool(b.get("kid")))


# Restrained, tense B4 pose library (independent from B1).
POSES: dict[str, Pose] = {
    "stand": make_pose(fs=6, fe=10, bs=-6, be=10, fh=2, fk=2, bh=-2, bk=2),
    "idle": make_pose(fs=4, fe=14, bs=-5, be=12, fh=3, fk=3, bh=-3, bk=3, lean=3, head=4),
    "cautious": make_pose(fs=24, fe=40, bs=12, be=36, lean=9, head=6, fh=10, fk=10, bh=-8, bk=8),
    "think": make_pose(fs=78, fe=138, bs=-4, be=100, head=-6, chin=1),
    "point": make_pose(fs=82, fe=2, bs=-8, be=14, lean=3, fpt=1),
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


def _solve(st: CharacterState, fmt: str):
    prop = proportions(st.character_id, fmt)
    sk = solve_skeleton(st.pose, prop, st.x, st.y, st.scale, st.facing, st.grounded)
    plant_feet(sk, prop, st.steps, lifted=feet_free(st.pose, st.grounded, st.steps))
    hand_to_chin(sk, prop, st.pose.get("chin", 0.0))
    for limb, (target, w) in st.ik.items():
        apply_hand_ik(sk, prop, limb, target, w)
    return prop, sk


def draw_grip(cv: Canvas, st: CharacterState, limb: str, fmt: str, cast_seed: str | None = None) -> None:
    """A closed hand drawn over a held prop's handle so the grip reads."""
    prop, sk = _solve(st, fmt)
    look = look_for(st.character_id, cast_seed)
    toon.draw_hand(cv, sk.joints[f"{limb}_hand"], sk.joints[f"{limb}_elbow"], prop.height * st.scale, look, st.opacity, closed=True)


def draw(cv: Canvas, st: CharacterState, fmt: str, light_dir: float = -1.0, cast_seed: str | None = None) -> None:
    prop, sk = _solve(st, fmt)
    look = look_for(st.character_id, cast_seed)
    closed = ("point" if st.pose.get("fpt", 0) > 0.5 else st.pose.get("fe", 0) > 100, st.pose.get("be", 0) > 100)
    toon.draw_person(cv, sk, prop, look, st.face, st.talking, op=st.opacity, light_dir=light_dir, shadow=st.shadow, mouth_shape=st.mouth_shape,
                     grounded=st.grounded, lift=st.pose.get("lift", 0), closed_hands=closed)
