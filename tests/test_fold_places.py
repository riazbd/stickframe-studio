from backend.storyboard.builder import fold_stray_places


def _sc(i, loc):
    return {"scene_id": f"s{i}", "background": {"template": "room", "location": loc, "time_of_day": "night"}}


def test_a_short_stays_in_a_few_places():
    locs = ["balcony", "balcony", "hallway", "balcony", "lobby", "stairwell", "stairwell", "street", "kitchen", "balcony"]
    scenes = [_sc(i, l) for i, l in enumerate(locs)]
    notes = fold_stray_places(scenes)
    out = [s["background"]["location"] for s in scenes]
    assert len(set(out)) <= 3 and notes
    assert out[2] == "balcony"  # the one-scene hallway became the balcony before it
    assert out[5] == out[6] == "stairwell"  # a place seen twice stays


def test_few_places_are_left_alone():
    scenes = [_sc(i, l) for i, l in enumerate(["a", "b", "a", "c"])]
    assert fold_stray_places(scenes) == []
