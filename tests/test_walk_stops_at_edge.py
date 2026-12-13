from backend.animation.scene_runtime import SceneRuntime
from backend.styles.registry import get_style


def _run(prop_x, prop_id="table", hero_x=0.2):
    sc = {"scene_id": "s1", "duration": 3.0, "visual_style": "CARTOON", "texts": [], "lights": [], "shots": [],
          "narration_segment_ids": [], "background": {"template": "street", "time_of_day": "day"},
          "characters": [{"ref": "hero", "character_id": "rowan", "x": hero_x, "pose": "stand", "facing": "right"}],
          "props": [{"ref": "big", "prop_id": prop_id, "x": prop_x}],
          "animation_events": [{"action": "walk_to", "target": "hero", "start": 0.2, "duration": 1.5,
                                "params": {"to": "big"}}]}
    rt = SceneRuntime(sc, get_style("CARTOON"), "short", 1080, 1920)
    return rt, rt.chars["hero"].state(2.5).x, rt.props["big"].state(2.5).x


def test_walking_to_a_table_stops_at_its_end_not_inside_it():
    rt, hx, cx = _run(0.6)
    half = rt._stand_off("big", 2.5)
    assert half > 0.06 * 1080
    assert cx - hx >= half - 0.01 * 1080


def test_no_room_on_the_near_side_stops_at_the_far_one():
    rt, hx, cx = _run(0.12, hero_x=0.6)
    assert 0.05 * 1080 <= hx <= 0.95 * 1080 and abs(hx - cx) >= rt._stand_off("big", 2.5) - 0.01 * 1080
