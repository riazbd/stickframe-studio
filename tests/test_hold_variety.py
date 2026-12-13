from backend.animation.scene_runtime import HOLD_VARIANTS, hold_variant
from backend.styles.cartoon.character_system import POSES


def test_every_way_of_holding_is_a_drawn_pose():
    assert all(w in POSES for w in HOLD_VARIANTS)


def test_scenes_hold_things_in_different_ways_and_the_same_scene_always_the_same_way():
    picks = [hold_variant(f"s{i}", "hero", POSES) for i in range(12)]
    assert len(set(picks)) >= 3
    assert picks == [hold_variant(f"s{i}", "hero", POSES) for i in range(12)]


def test_a_style_without_the_extra_poses_keeps_the_plain_hold():
    assert hold_variant("s1", "hero", {"hold": {}, "stand": {}}) == "hold"
