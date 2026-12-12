"""The cast: cartoon people drawn with the shared toon engine (rendering/toon.py), one cast for every channel and story.

About six and a half heads tall, firm dark outline, one cel-shade band away from the key light, almond eyes with
coloured irises. Each role keeps what makes it readable (the Stranger's wide hat and long coat, the officer's cap and
uniform, the host's face, a child's size); everything else (skin, hair, clothes, colours) is dressed fresh for every
video from the cast seed, so two videos never share a cast look. Light and colour come from the scene, not the cast.
"""
from __future__ import annotations

import hashlib
import random

from ...animation.rig import Pose, RigProportions, apply_hand_ik, hand_to_chin, feet_free, make_pose, plant_feet, solve_skeleton
from ...animation.state import CharacterState
from ...rendering import toon
from ...rendering.canvas import Canvas

CAST: dict[str, dict] = {
    "rowan": {"name": "Rowan", "role": "everyday hero", "height": 1.0,
              "notes": "Default lead for stories; looks change every video."},
    "mara": {"name": "Mara", "role": "companion", "height": 0.96, "notes": "Companion or friend; looks change every video."},
    "pip": {"name": "Pip", "role": "curious friend", "height": 1.0, "notes": "Curious, upbeat; looks change every video."},
    "juno": {"name": "Juno", "role": "quick-thinking friend", "height": 0.96, "notes": "Quick-thinking; looks change every video."},
    "theo": {"name": "Theo", "role": "skeptic / scientist", "height": 1.04, "notes": "Skeptic or scientist, usually with glasses."},
    "ada": {"name": "Ada", "role": "mentor / expert", "height": 1.0,
            "notes": "Recurring host: dark top bun and the same face in every video; outfit changes."},
    "eli": {"name": "Eli", "role": "younger sibling / friend", "height": 0.9,
            "notes": "Younger, usually in a hoodie with the hood up or down."},
    "kit": {"name": "Kit", "role": "child", "height": 0.68, "kid": True, "notes": "Child proportions."},
    "pell": {"name": "Pell", "role": "child", "height": 0.66, "kid": True, "notes": "Child proportions."},
    "officer": {"name": "Officer Hale", "role": "authority figure", "height": 1.04, "notes": "Peaked cap and uniform."},
    "stranger": {"name": "The Stranger", "role": "threat / unknown figure", "height": 1.1,
                 "notes": "Tall, wide-brim hat and long dark coat. Unsettling stillness; reserved for threat beats."},
}

# Older projects named the cast by the retired style labels: they map onto the one cast.
ALIASES = {"b4_rowan": "rowan", "b4_mara": "mara", "b4_eli": "eli", "b4_officer": "officer", "b4_stranger": "stranger",
           "b4_kid": "pell", "b1_pip": "pip", "b1_juno": "juno", "b1_theo": "theo", "b1_ada": "ada", "b1_kit": "kit"}


def canon(character_id: str | None) -> str:
    cid = str(character_id or "")
    return ALIASES.get(cid, cid)


LIMB_W = 0.0066  # outline width, fraction of height (toon.Look.line_w)
BASE_HEIGHT = {"short": 660.0, "long": 480.0}

# Wardrobe colours span bright and muted so a cast suits any story; the scene's light does the rest.
SKIN = ["#f6d8c0", "#eec1a0", "#e0a882", "#cf9470", "#b47a55", "#946043", "#744a33", "#f3c9a6", "#e8b894", "#a96f4c"]
HAIR = ["#151210", "#2b2420", "#3d2a1e", "#5a2e24", "#7a3324", "#6b4a2f", "#8a6a45", "#b98b55", "#1e1e24", "#b5652e",
        "#c9a064", "#e0c27a", "#6b3b5a"]
TOPS = ["#e2574c", "#f0a43a", "#3fa37a", "#3b7bd4", "#8a5cc7", "#e07aa8", "#2fb3b3", "#f2d04b", "#5a6e8c", "#d9643a",
        "#7cb342", "#f4f1ea", "#264653", "#c0392b", "#3d5a6c", "#4a6b52", "#7d3b4a", "#5b4a6e", "#8a5a34", "#2f4e5e",
        "#6b6f78", "#a0442f", "#3c4660", "#7a6a3a", "#2e5a4c", "#6a2f3f", "#c08a3e", "#4f5a2a"]
BOTTOMS = ["#2f3440", "#262a36", "#3b4c6b", "#2a2a33", "#4a4038", "#1f2638", "#55504a", "#33403a", "#3d4f7a", "#5b4a3a",
           "#7a6a55", "#4a6a8a", "#c9b48a"]
SHOES = ["#1f1f24", "#3a2a20", "#5a4030", "#2a2f3a", "#e8e4dc", "#7a2f2a", "#f2efe8", "#c0392b", "#3b7bd4", "#f0a43a"]
EYES = ["#3a2a20", "#4a6a3a", "#3b5878", "#5a4030", "#2a2a2a", "#6a5a3a", "#3b6aa8", "#8a6a3a"]

_HERO = {"hair": ["messy", "short", "wavy", "spiky", "tuft"], "top": ["hoodie", "jacket", "tshirt", "longsleeve", "coat", "sweater"],
         "bottom": ["pants", "pants", "pants", "shorts"], "acc": [(), (), ("glasses",), ("stubble",), ("scarf",)]}
_FRIEND = {"hair": ["bob", "ponytail", "long", "bun", "wavy"], "top": ["jacket", "longsleeve", "sweater", "coat", "tshirt"],
           "bottom": ["pants", "skirt", "pants", "shorts"], "acc": [(), (), ("scarf",), ("glasses",)], "female": True}
_CHILD = {"hair": ["messy", "short", "ponytail", "spiky", "tuft"], "top": ["tshirt", "hoodie", "sweater"],
          "bottom": ["shorts", "pants"], "acc": [()]}
ROLE_WARDROBE = {
    "rowan": _HERO, "pip": _HERO, "mara": _FRIEND, "juno": _FRIEND,
    "theo": {"hair": ["spiky", "short", "wavy", "messy"], "top": ["longsleeve", "sweater", "blazer", "jacket"],
             "bottom": ["pants"], "acc": [("glasses",), ("glasses",), ("glasses", "stubble")]},
    "ada": {"hair": ["bun"], "hairs": ["#2a1c14"], "skins": ["#c98f6a"], "eyes": ["#5a3a24"],
            "top": ["blazer", "blazer", "jacket"], "bottom": ["pants", "skirt"], "acc": [("tie",)], "female": True,
            "tops": ["#2f7a5a", "#3b5a8a", "#6a3b5a", "#3a3a48", "#8a5a2a"]},
    "eli": {"hair": ["hood", "hood", "messy", "spiky"], "top": ["hoodie"], "bottom": ["pants", "shorts"], "acc": [()]},
    "kit": _CHILD, "pell": _CHILD,
    "officer": {"hair": ["cap"], "top": ["uniform"], "bottom": ["pants"], "acc": [("badge",)],
                "tops": ["#1f2a44", "#2a3654", "#25303f", "#2f3b2a"], "bottoms": ["#1f2638", "#1d222c"]},
    "stranger": {"hair": ["hat"], "top": ["coat"], "bottom": ["pants"], "acc": [(), ("stubble",)],
                 "tops": ["#2d2b2a", "#1f2226", "#2a2420", "#30282c"], "bottoms": ["#1d1c1c", "#18191c"], "hairs": ["#1a1a1f", "#24201c"]},
}


def look_for(character_id: str, cast_seed: str | None) -> toon.Look:
    """The character's outfit for this video. The same seed always gives the same look (stable across scenes)."""
    cid = canon(character_id)
    w = ROLE_WARDROBE.get(cid, ROLE_WARDROBE["rowan"])
    key = f"{cast_seed or 'default'}|{cid}"
    rng = random.Random(int(hashlib.sha256(key.encode()).hexdigest()[:12], 16))
    top_style = rng.choice(w["top"])
    hair_style = rng.choice(w["hair"])
    top = rng.choice(w.get("tops", TOPS))
    bottom = rng.choice(w.get("bottoms", BOTTOMS))
    if bottom == top:
        bottom = BOTTOMS[0]
    hair = rng.choice(w.get("hairs", HAIR))
    kid = bool(CAST.get(cid, {}).get("kid"))
    return toon.Look(skin=rng.choice(w.get("skins", SKIN)), hair=hair if hair_style != "hood" else rng.choice(HAIR),
                     hair_style=hair_style, top=top, top_style=top_style,
                     top_inner=rng.choice(["#f4f1ea", "#e9e4da", "#cfd6dd", "#d8c9a8", "#3a3a40"]),
                     bottom=bottom, bottom_style=rng.choice(w["bottom"]), shoes=rng.choice(SHOES),
                     accessory=rng.choice(w["acc"]), accent=rng.choice(["#c9463d", "#d9a441", "#3f7a8a", "#8a3f6a", "#3fa37a"]),
                     eye=rng.choice(w.get("eyes", EYES)), female=bool(w.get("female")), line_w=LIMB_W,
                     build=rng.uniform(0.92, 1.1) if not kid else 1.0)


def proportions(character_id: str, fmt: str) -> RigProportions:
    b = CAST.get(canon(character_id), CAST["rowan"])
    return toon.toon_proportions(BASE_HEIGHT.get(fmt, 560.0) * b.get("height", 1.0), kid=bool(b.get("kid")))


# Natural, restrained poses: real people rarely hold a pose at full stretch.
POSES: dict[str, Pose] = {
    # judge 2026-12-12: "posture unnaturally stiff". Real people stand with soft knees and bent elbows, weight a
    # little forward; the old stand was nearly straight-legged with the arms hanging dead
    "stand": make_pose(fs=7, fe=20, bs=-5, be=16, fh=7, fk=11, bh=-3, bk=4, lean=2, head=-1),
    "idle": make_pose(fs=4, fe=16, bs=-5, be=14, fh=4, fk=3, bh=-5, bk=12, lean=3, head=4),
    "cautious": make_pose(fs=30, fe=100, bs=-10, be=22, lean=9, head=6, fh=10, fk=10, bh=-8, bk=8),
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
    "lean_in": make_pose(fs=-30, fe=62, bs=-34, be=70, lean=14, head=8),
    "react": make_pose(fs=42, fe=118, bs=36, be=112, lean=-12, head=-8, fh=8, fk=4, bh=-14, bk=6),
    "step_back": make_pose(fs=-12, fe=30, bs=-26, be=22, lean=-10, fh=-6, bh=-26, bk=10),
    "sit": make_pose(fs=28, fe=44, bs=20, be=42, fh=86, fk=88, bh=82, bk=86),
    "crouch": make_pose(fs=22, fe=8, bs=-8, be=46, lean=30, head=8, fh=58, fk=106, bh=18, bk=94),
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
                     grounded=st.grounded, lift=st.pose.get("lift", 0), closed_hands=closed,
                     drag=getattr(st, "drag", 0.0))
