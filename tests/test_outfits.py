from backend.storyboard.builder import own_outfits
from backend.styles.cartoon.character_system import look_for


def _sc(cid, wears, summary, seg=None):
    return {"summary": summary, "main_action": "", "narration_segment_ids": [seg] if seg else [],
            "characters": [{"ref": "a", "character_id": cid, "wears": wears}]}


def test_one_outfit_stays_on_the_person_the_lines_dress_in_it():
    scenes = [_sc("rowan", "plaid pajamas", "Rowan stares through a window", "s1"),
              _sc("stranger", "plaid pajamas", "The neighbor steps out wearing plaid pajamas", "s2"),
              _sc("rowan", "plaid pajamas", "Rowan holds a breath")]
    own_outfits(scenes, {"s1": "Your neighbor knows better.", "s2": "He steps out in plaid pajamas."})
    assert [s["characters"][0]["wears"] for s in scenes] == ["", "plaid pajamas", ""]


def test_an_outfit_only_one_person_wears_is_left_alone():
    scenes = [_sc("rowan", "yellow raincoat", "Rowan walks"), _sc("mara", "", "Mara waves")]
    own_outfits(scenes, {})
    assert scenes[0]["characters"][0]["wears"] == "yellow raincoat"


def test_the_stranger_in_pajamas_loses_the_wide_brim_hat_but_keeps_it_in_a_coat():
    assert look_for("stranger", "s", "plaid pajamas").hair_style != "hat"
    assert look_for("stranger", "s", "long grey coat").hair_style == "hat"
    assert look_for("stranger", "s", "pajamas and a hat").hair_style == "hat"


def test_a_number_on_screen_goes_above_the_heads_not_across_a_face():
    from backend.storyboard.builder import shorts_layout, SHORTS_TEXT_MIN_Y
    sc = {"scene_id": "s", "duration": 3.0, "characters": [{"ref": "a", "character_id": "rowan", "x": 0.5}],
          "texts": [{"ref": "t", "text": "3:02 AM", "y": 0.45}], "props": [], "animation_events": []}
    shorts_layout(sc, 0.7)
    assert sc["texts"][0]["y"] == SHORTS_TEXT_MIN_Y


def test_one_resting_pose_does_not_fill_every_frame():
    from backend.storyboard.builder import vary_base_poses, BASE_POSE_MAX
    scenes = [{"characters": [{"ref": "a", "character_id": "rowan", "pose": "think"}], "props": []} for _ in range(6)]
    vary_base_poses(scenes)
    poses = [s["characters"][0]["pose"] for s in scenes]
    assert max(poses.count(p) for p in set(poses)) <= BASE_POSE_MAX
    assert set(poses) <= {"think", "lean_in", "shrug", "idle"}


def test_a_lead_does_not_sit_on_the_same_chair_all_video():
    """The Open Tab Trail 2026-12-13, judge: "the exact same pose on the same chair throughout the entire video"."""
    from backend.storyboard.builder import vary_base_poses, BASE_POSE_MAX
    scenes = [{"characters": [{"ref": "a", "character_id": "juno", "pose": "sit", "visible": True}],
               "props": [{"ref": "seat_a", "prop_id": "chair"}], "animation_events": [{"target": "seat_a", "action": "prop_shake"}]}
              for _ in range(6)]
    vary_base_poses(scenes)
    poses = [sc["characters"][0]["pose"] for sc in scenes]
    assert poses.count("sit") == BASE_POSE_MAX and len(set(poses)) >= 3
    for sc in scenes:
        sitting = sc["characters"][0]["pose"] == "sit"
        assert bool(sc["props"]) == sitting and bool(sc["animation_events"]) == sitting


def test_a_locked_off_scene_with_one_person_pushes_in_gently():
    from backend.storyboard.builder import GENTLE_PUSH, gentle_push
    one = {"camera": {"move": "static"}, "characters": [{"ref": "a", "visible": True}], "animation_events": []}
    two = {"camera": {"move": "static"}, "characters": [{"ref": "a"}, {"ref": "b"}], "animation_events": []}
    shaken = {"camera": {"move": "static"}, "characters": [{"ref": "a"}],
              "animation_events": [{"target": "camera", "action": "camera_shake"}]}
    panned = {"camera": {"move": "pan_left", "intensity": 0.1}, "characters": [{"ref": "a"}], "animation_events": []}
    assert gentle_push([one, two, shaken, panned]) == 1
    assert one["camera"] == {"move": "push_in", "intensity": GENTLE_PUSH}
    assert two["camera"]["move"] == shaken["camera"]["move"] == "static" and panned["camera"]["move"] == "pan_left"
