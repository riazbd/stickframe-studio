from backend.styles.cartoon import staging


def test_a_held_letter_is_real_size_and_kept_off_the_face():
    scene = {"characters": [{"ref": "a", "pose": "think", "x": 0.5}],
             "props": [{"ref": "env", "prop_id": "envelope", "scale": 1.4, "held_by": "a.f"},
                       {"ref": "bag", "prop_id": "backpack", "scale": 1.2}],
             "animation_events": [{"target": "a", "action": "cower", "start": 1.0},
                                  {"target": "a", "action": "talk", "start": 2.0}]}
    assert staging.stage_holding(scene)
    assert scene["props"][0]["scale"] == staging.HAND_SCALE_MAX
    assert scene["props"][1]["scale"] == 1.2  # a backpack is not hand-sized
    assert scene["characters"][0]["pose"] == "hold"
    assert [e["action"] for e in scene["animation_events"]] == ["freeze", "talk"]


def test_a_free_hand_may_still_think():
    scene = {"characters": [{"ref": "a", "pose": "think"}], "props": [], "animation_events": []}
    assert not staging.stage_holding(scene)
    assert scene["characters"][0]["pose"] == "think"
