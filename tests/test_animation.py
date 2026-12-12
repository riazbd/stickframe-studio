"""Animation runtime: an explicit transform keyframe moves a character and a prop."""
import pytest

from backend.animation.scene_runtime import SceneRuntime
from backend.storyboard.builder import build_rule_based
from backend.styles.registry import get_style
from tests.test_content import DOC

W, H = 1080, 1920


@pytest.mark.parametrize("style", ["B1", "B4"])
def test_transform_keyframe(style):
    sc = build_rule_based(DOC, style, "short")["storyboard"]["scenes"][1]
    ref = sc["characters"][0]["ref"]
    sc["animation_events"] = [e for e in sc.get("animation_events", []) if e.get("target") != ref]
    sc["animation_events"].append({"action": "transform", "target": ref, "start": 0.5, "end": 1.5, "params": {"x": 0.7, "opacity": 0.5}})
    rt = SceneRuntime(sc, get_style(style), "short", W, H)
    end = next(c for c in rt.frame(min(sc["duration"] - 0.05, 2.0)).characters if c.ref == ref)
    start = next(c for c in rt.frame(0.1).characters if c.ref == ref)
    assert abs(end.x / W - 0.7) < 0.01
    assert abs(end.opacity - 0.5) < 0.01 and start.opacity > 0.9


@pytest.mark.parametrize("fmt", ["short", "long"])
def test_b4_shots_keep_face_above_captions(fmt):
    """Regression: close shots that framed a light pushed the lead's face into the caption band."""
    from backend.styles.cartoon.camera_rules import GEOMETRY, _head_of, _screen_y, plan_shots
    g = GEOMETRY[fmt]
    sc = {"duration": 8.0, "camera": {"move": "static"},
          "characters": [{"ref": "hero", "character_id": "rowan", "x": 0.4, "scale": 1.0}],
          "props": [{"ref": "p1", "prop_id": "door", "x": 0.66}],
          "lights": [{"ref": "key", "x": 0.2, "y": 0.25}],
          "animation_events": [{"action": "prop_state", "target": "p1", "start": 2.2},
                               {"action": "light_move", "target": "key", "start": 4.6},
                               {"action": "look", "target": "hero", "start": 6.4}]}
    hy = _head_of(sc["characters"][0], g)[1]
    for sh in plan_shots(sc, fmt)["shots"]:
        y = _screen_y(hy, sh["focus_y"], sh["zoom"])
        assert g["head_min"] - 1e-3 <= y <= g["head_max"] + 1e-3, (sh, y)


def test_storyboard_keywords_match_whole_words():
    from backend.storyboard.builder import PROP_KEYWORDS, _pick
    assert _pick("Grab the flashlight, but do not turn it on.", PROP_KEYWORDS) == "flashlight"
    assert _pick("It happened three times.", PROP_KEYWORDS) is None
    assert _pick("The lights went out.", PROP_KEYWORDS) == "lamp"


def test_far_arm_hidden_only_when_it_hangs_behind_the_body():
    """In profile a far arm hanging along the torso doubled the body line; it should fade out there only."""
    from backend.animation.rig import RigProportions, far_arm_visibility, make_pose, solve_skeleton
    prop = RigProportions()
    clear = prop.height * 0.035
    hang = solve_skeleton(make_pose(bs=-8, be=6), prop, 0.0, 0.0, 1.0, 1.0)
    reach = solve_skeleton(make_pose(bs=95, be=10), prop, 0.0, 0.0, 1.0, 1.0)
    assert far_arm_visibility(hang, "b", clear) == 0.0
    assert far_arm_visibility(reach, "b", clear) == 1.0
    mid = [far_arm_visibility(solve_skeleton(make_pose(bs=a, be=6), prop, 0.0, 0.0, 1.0, 1.0), "b", clear)
           for a in range(-8, 96, 4)]
    assert all(b >= a - 1e-9 for a, b in zip(mid, mid[1:]))  # fades in smoothly, no popping back


@pytest.mark.parametrize("style", ["B1", "B4"])
def test_scene_text_near_the_edge_stays_in_frame(style):
    """The judge saw headers cut off at the right edge: a block placed near a side slides inwards."""
    import numpy as np
    from backend.rendering.compositor import SceneRenderer
    from backend.rendering.text import keep_inside
    assert keep_inside(950, 300, 1000, 40) == 810 and keep_inside(20, 300, 1000, 40) == 190
    sc = build_rule_based(DOC, style, "short")["storyboard"]["scenes"][1]
    sc["texts"] = [{"ref": "edge", "text": "Overthinking everything", "x": 0.97, "y": 0.2, "start": 0.0, "role": "headline"}]
    with_text = np.asarray(SceneRenderer(sc, get_style(style), "short", out_w=360).render(1.0).convert("L"), dtype=float)
    sc["texts"] = []
    without = np.asarray(SceneRenderer(sc, get_style(style), "short", out_w=360).render(1.0).convert("L"), dtype=float)
    cols = np.where(np.abs(with_text - without).max(axis=0) > 40)[0]
    assert len(cols) and cols.max() < with_text.shape[1] - 4 and cols.min() > with_text.shape[1] * 0.2


def test_walking_feet_stay_planted_and_bones_keep_their_length():
    import math
    from backend.animation.scene_runtime import SceneRuntime
    from backend.styles.registry import get_style
    from backend.styles.cartoon import character_system as cs
    st = get_style("B4")
    scene = {"scene_id": "wk", "duration": 4.0, "background": {"template": "street"}, "camera": {"move": "static"},
             "characters": [{"ref": "a", "character_id": "rowan", "x": 0.2, "facing": "right", "pose": "stand"}],
             "props": [], "texts": [],
             "animation_events": [{"id": "w", "action": "walk_to", "target": "a", "start": 0.2, "duration": 3.4, "params": {"x": 0.8}}]}
    rt = SceneRuntime(scene, st, "long", 1920, 1080, 24, 0.0)
    planted, prev = 0, None
    for i in range(30, 60):
        c = rt.frame(i / 24).characters[0]
        assert c.steps is not None
        prop, sk = cs._solve(c, "long")
        j = sk.joints
        H = prop.height * sk.scale
        for limb in ("f", "b"):
            assert abs(math.dist(j[f"{limb}_hip"], j[f"{limb}_knee"]) - prop.thigh * H) < 0.5
            assert abs(math.dist(j[f"{limb}_knee"], j[f"{limb}_foot"]) - prop.shin * H) < 0.5
        if prev is not None:
            for limb in ("f", "b"):
                # a foot on the floor in two frames running has not moved along it: no skating
                if c.steps[limb][1] == 0 and prev[0][limb][1] == 0:
                    assert abs(j[f"{limb}_foot"][0] - prev[1][f"{limb}_foot"][0]) < 1.0
                    planted += 1
        prev = (c.steps, dict(j))
    assert planted > 15


def test_the_face_follows_the_words_and_the_eyes_glance_around():
    from backend.storyboard.builder import expression_beats
    from backend.animation.scene_runtime import _saccade
    sc = {"scene_id": "f", "duration": 9.0, "narration_segment_ids": ["1"],
          "characters": [{"ref": "a", "character_id": "pip", "expression": "neutral"}], "animation_events": []}
    narr = {"1": "Mia opened the box. She was terrified of what was inside. Then she laughed, it was only a cat. Why was it there?"}
    expression_beats([sc], narr, {"afraid", "happy", "curious", "neutral"})
    faces = [(e["start"], e["params"]["expression"]) for e in sc["animation_events"]]
    assert [f for _, f in faces] == ["afraid", "happy", "curious"]
    assert faces == sorted(faces)
    spots = {tuple(round(v, 3) for v in _saccade(7, t / 10)) for t in range(0, 100)}
    assert len(spots) > 3  # the eyes move...
    assert all(abs(dx) <= 0.23 and abs(dy) <= 0.11 for dx, dy in spots)  # ...by small glances
    assert _saccade(7, 3.3) == _saccade(7, 3.3)
