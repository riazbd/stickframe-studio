from backend.quality.technical import compiled_motion
from backend.rendering.pipeline import fill_measured_gaps


def _scene(**kw):
    return {"scene_id": "s1", "sequence": 1, "duration": 6.0, "visual_style": "CARTOON",
            "background": {"template": "street", "location": "a street"}, "characters": [], "props": [], "lights": [],
            "texts": [], "animation_events": [], **kw}


def test_a_place_shot_with_nothing_in_it_still_passes_the_still_check():
    sc = _scene()
    assert not compiled_motion([sc], "CARTOON", "short")[0]["passed"]
    fill_measured_gaps(sc, "CARTOON", "short")
    assert compiled_motion([sc], "CARTOON", "short")[0]["passed"]


def test_someone_who_walked_out_is_not_asked_to_move():
    sc = _scene(duration=7.0, characters=[{"ref": "a", "character_id": "rowan", "x": 0.5},
                                          {"ref": "b", "character_id": "mara", "x": 0.7}],
                animation_events=[{"id": "e", "action": "exit", "target": "a", "start": 0.2, "duration": 1.0,
                                   "params": {"to": "right"}}])
    fill_measured_gaps(sc, "CARTOON", "short")
    assert compiled_motion([sc], "CARTOON", "short")[0]["passed"]
    assert all(e["target"] != "a" for e in sc["animation_events"] if e["id"].startswith("gap_"))


def test_a_driver_is_never_asked_to_step_out_of_the_car_to_fill_a_still_window():
    sc = _scene(duration=8.0, characters=[{"ref": "a", "character_id": "rowan", "x": 0.5, "pose": "sit",
                                           "in_vehicle": "car1:driver"}])
    fill_measured_gaps(sc, "CARTOON", "short")
    acts = {e["action"] for e in sc["animation_events"] if e["target"] == "a"}
    assert acts and not acts & {"step_back", "shrug", "walk_to"}
