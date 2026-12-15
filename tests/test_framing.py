"""2026-12-15: shots cut people at the shins and knees, read by the judge as floating. A shot shows a person head to
feet, or, in a true close-up only, cuts above the hips with the head high in the picture."""
from backend.storyboard import builder as B


def _scene(zoom, focus):
    return {"characters": [{"ref": "a", "visible": True, "scale": 1.0}], "texts": [], "duration": 4.0,
            "camera": {"move": "static"}, "shots": [{"start": 0.0, "zoom": zoom, "focus_y": focus, "label": "medium"}]}


def _on_screen(sh, gy, hy):
    z, f = float(sh["zoom"]), float(sh["focus_y"])
    return 0.5 + (gy - f) * z, 0.5 + (gy - B.HIP_K * hy - f) * z, 0.5 + (gy - hy - f) * z


def test_a_shin_cut_becomes_head_to_feet():
    gy, hy = 0.90, B.FIGURE_H_Y
    sc = _scene(1.4, 0.45)   # soles off screen, hips still on it: a cut at the shins
    feet, hips, _ = _on_screen(sc["shots"][0], gy, hy)
    assert feet > 1.0 and hips < 1.0
    B.feet_clear(sc, gy)
    feet, _hips, head = _on_screen(sc["shots"][0], gy, hy)
    assert feet <= B.FEET_SHOWN_MAX + 1e-3 and head >= B.HEAD_TOP_MIN - 1e-3


def test_too_close_a_shot_opens_to_show_them_whole():
    gy, hy = 0.70, B.FIGURE_H_Y
    sc = _scene(2.6, 0.55)
    B.feet_clear(sc, gy)
    sh = sc["shots"][0]
    feet, _hips, head = _on_screen(sh, gy, hy)
    assert sh["zoom"] < 2.6 and feet <= B.FEET_SHOWN_MAX + 1e-3 and head >= B.HEAD_TOP_MIN - 1e-3


def test_a_true_close_up_keeps_its_cut():
    gy, hy = 0.70, B.FIGURE_H_Y
    sc = _scene(6.0, round(gy - hy + 0.25 / 6.0, 4))   # head and shoulders: hips far below the picture, head high
    before = dict(sc["shots"][0])
    B.feet_clear(sc, gy)
    assert sc["shots"][0] == before


def test_judge_frames_skip_caption_fades():
    from agency import judge
    cues = [{"start": 0.0, "end": 2.0}, {"start": 2.2, "end": 4.0}]
    assert judge.clear_of_fades([1.95, 2.25, 1.0, 2.1], cues) == [1.88, 2.32, 1.0, 2.1]


def test_two_readings_are_averaged():
    from agency import judge
    a = judge._score({k: 8 for k in judge.KEYS} | {"places": 1, "problems": ["x"]}, "m1")
    b = judge._score({k: 8 for k in judge.KEYS} | {"problems": ["y"]}, "m2")
    assert a["verdict"] == "fail"
    out = judge.combine([a, b])
    assert out["places"] == 4.5 and out["model"] == "m1+m2" and out["problems"] == ["x", "y"]


def test_a_desk_story_stays_indoors_when_its_scenes_spread_out():
    scenes = [{"scene_id": f"s{i}", "background": {"template": "office", "location": "the office"},
               "narration_segment_ids": [f"n{i}"]} for i in range(9)]
    script = {"segments": [{"id": f"n{i}", "text": "The cursor blinks. You stare. You walk to the printer."} for i in range(9)]}
    data, _ = B.vary_places({"scenes": scenes}, script, "CARTOON")
    assert {sc["background"]["template"] for sc in data["scenes"]} <= B.INDOOR_TEMPLATES
    script["segments"][0]["text"] = "You step outside onto the street."
    data, _ = B.vary_places({"scenes": [dict(sc, background={"template": "office", "location": "the office"})
                                        for sc in scenes]}, script, "CARTOON")
    assert len({sc["background"]["location"] for sc in data["scenes"]}) > 1
