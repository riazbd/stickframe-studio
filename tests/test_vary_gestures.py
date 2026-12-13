from backend.storyboard.builder import GESTURE_MAX_SCENES, vary_gestures


def _scene(i, *acts):
    return {"scene_id": f"s{i}", "characters": [{"ref": "a", "pose": "stand"}], "props": [],
            "animation_events": [{"action": a, "target": "a", "start": k * 1.0} for k, a in enumerate(acts)]}


def test_the_same_gesture_does_not_come_back_scene_after_scene():
    scenes = [_scene(i, "think", "step_back", "step_back") for i in range(6)]
    vary_gestures(scenes)
    for g in ("think", "step_back"):
        assert sum(any(e["action"] == g for e in sc["animation_events"]) for sc in scenes) <= GESTURE_MAX_SCENES
    for sc in scenes:
        acts = [e["action"] for e in sc["animation_events"] if e["action"] != "look"]
        assert len(acts) == len(set(acts))


def test_a_shorts_first_scene_opens_waist_up():
    from backend.styles.cartoon.camera_rules import plan_shots
    sc = {"sequence": 1, "duration": 6.0, "characters": [{"ref": "a", "x": 0.5}], "props": [], "texts": [],
          "animation_events": [], "camera": {"move": "push_in"}}
    plan_shots(sc, "short")
    assert sc["shots"][0]["label"] == "medium"
