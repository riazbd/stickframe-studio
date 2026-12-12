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


def test_a_figure_that_sits_down_later_gets_a_chair_where_it_ends_up():
    scene = {"characters": [{"ref": "a", "pose": "stand", "x": 0.3, "facing": "right"}], "props": [],
             "animation_events": [{"target": "a", "action": "walk_to", "start": 0.5, "params": {"x": 0.6}},
                                  {"target": "a", "action": "sit", "start": 2.0}]}
    assert staging.stage_sitting(scene, "short")
    chair = scene["props"][0]
    assert chair["prop_id"] == "chair" and abs(chair["x"] - 0.6) < 0.03 and not chair["flip"]


def test_two_people_never_start_one_inside_the_other():
    scene = {"characters": [{"ref": "a", "x": 0.5}, {"ref": "b", "x": 0.53}], "animation_events": []}
    assert staging.space_people(scene)
    xs = sorted(c["x"] for c in scene["characters"])
    assert xs[1] - xs[0] >= staging.PEOPLE_GAP - 1e-6
    hug = {"characters": [{"ref": "a", "x": 0.5}, {"ref": "b", "x": 0.53}],
           "animation_events": [{"target": "a", "action": "embrace", "params": {"with": "b"}}]}
    assert not staging.space_people(hug)


def test_a_held_map_is_kept_off_the_face_too():
    scene = {"characters": [{"ref": "a", "pose": "cower"}],
             "props": [{"ref": "m", "prop_id": "map", "scale": 1.0, "held_by": "a.f"}], "animation_events": []}
    staging.stage_holding(scene)
    assert scene["characters"][0]["pose"] == "hold" and scene["props"][0]["scale"] == 1.0
