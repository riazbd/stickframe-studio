"""Cartoon people (rendering/toon.py) and B4's per-video cast."""
import numpy as np
from PIL import Image

from backend.animation.rig import solve_skeleton
from backend.animation.state import FaceState
from backend.animation.timeline import cast_seed_of
from backend.rendering import toon
from backend.rendering.canvas import Canvas
from backend.styles.b4 import character_system as cs


def _render(look, pose="stand", facing=0.4, face=None):
    img = Image.new("RGB", (400, 700), "#808080")
    cv = Canvas(img, 400, 700)
    prop = toon.toon_proportions(600)
    sk = solve_skeleton(cs.POSES[pose], prop, 200, 660, 1.0, facing, True)
    toon.draw_person(cv, sk, prop, look, face or FaceState(), 0.0)
    cv.flush()
    return np.asarray(img).astype(int)


def test_every_outfit_and_hair_draws_a_full_body():
    for hair in ("short", "messy", "wavy", "bob", "ponytail", "bun", "spiky", "tuft", "hood", "cap", "hat", "long"):
        for top in ("tshirt", "longsleeve", "hoodie", "jacket", "blazer", "coat", "sweater", "uniform"):
            for bottom in ("pants", "shorts", "skirt"):
                a = _render(toon.Look(hair_style=hair, top_style=top, bottom_style=bottom, accessory=("glasses", "tie", "badge", "scarf")))
                drawn = (np.abs(a - 128).sum(axis=2) > 30)
                ys = np.where(drawn.any(axis=1))[0]
                # head to feet: the figure spans most of its height (no missing parts)
                assert ys.max() - ys.min() > 520, (hair, top, bottom)


def test_skin_and_clothes_colours_show():
    a = _render(toon.Look(skin="#e8b894", top="#c03030", bottom="#3040c0"), facing=0.0)
    flat = a.reshape(-1, 3)
    for col in ((0xe8, 0xb8, 0x94), (0xc0, 0x30, 0x30), (0x30, 0x40, 0xc0)):
        assert (np.abs(flat - col).sum(axis=1) < 12).sum() > 150, col


def test_eyes_read_at_phone_size():
    calls = []

    class Spy:
        def ellipse(self, cx, cy, rx, ry, **k):
            calls.append((rx, ry, k.get("fill")))

        def __getattr__(self, name):
            return lambda *a, **k: None

    toon._face(Spy(), 0.0, 0.0, 100.0, 0.0, toon.Look(), FaceState(), 0.0, 600.0, 1.0, 3.0)
    whites = [c for c in calls if c[2] == "#fbf8f2"]
    assert len(whites) == 2 and all(rx >= 15 and ry >= 18 for rx, ry, _ in whites)


def test_each_video_dresses_its_own_cast_and_keeps_it():
    a = cs.look_for("b4_rowan", "seed-one")
    assert a == cs.look_for("b4_rowan", "seed-one")
    looks = {cs.look_for("b4_rowan", f"video-{i}") for i in range(12)}
    assert len(looks) >= 10
    # roles stay readable whatever the seed
    for i in range(8):
        st = cs.look_for("b4_stranger", f"v{i}")
        assert st.hair_style == "hat" and st.top_style == "coat"
        assert cs.look_for("b4_officer", f"v{i}").top_style == "uniform"


def test_cast_seed_comes_from_the_story():
    s1 = [{"sequence": 1, "summary": "A knock at 3 AM"}, {"sequence": 2, "summary": "Nobody is there"}]
    s2 = [{"sequence": 1, "summary": "The elevator stops"}]
    assert cast_seed_of(s1) == cast_seed_of(list(reversed(s1)))
    assert cast_seed_of(s1) != cast_seed_of(s2)


def test_walking_into_the_room_shrinks_and_rises():
    from backend.animation.scene_runtime import SceneRuntime
    from backend.styles.registry import get_style
    st = get_style("B4")
    scene = {"scene_id": "dw", "duration": 4.0, "background": {"template": "hallway"}, "camera": {"move": "static"},
             "characters": [{"ref": "a", "character_id": "b4_rowan", "x": 0.5, "depth": 0.7, "facing": "right", "pose": "stand"}],
             "props": [], "texts": [],
             "animation_events": [{"id": "w", "action": "walk_to", "target": "a", "start": 0.2, "duration": 3.0, "params": {"x": 0.6, "depth": 0.0}}]}
    rt = SceneRuntime(scene, st, "short", 1080, 1920, 24, 0.0)
    a0, a1 = rt.frame(0.1).characters[0], rt.frame(3.9).characters[0]
    assert a0.scale < 0.7 * a1.scale and a0.y < a1.y
    assert abs(a1.y - st.ground_y("short") * 1920) < 2 and abs(a1.scale - 1.0) < 0.01
