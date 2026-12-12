"""A Shorts scene the model loads with many narration lines is cut in two, so one staging isn't held for 10+ s."""
import copy

from backend.storyboard.builder import build_rule_based, finish

HORO = {
    "title": "Horoscopes", "hook": "That horoscope nailed you", "segments": [
        {"id": "seg_001", "text": "That horoscope nailed your week, but it was written for everyone."},
        {"id": "seg_002", "text": "A student reads it and remembers a failed exam."},
        {"id": "seg_003", "text": "A retiree reads the same words and pictures a leaky roof in winter."},
        {"id": "seg_004", "text": "Each reader fills the vague line with their own life and feels it was just for them."},
        {"id": "seg_005", "text": "Psychologists call it the Barnum effect, and it works on nearly everyone."},
        {"id": "seg_006", "text": "So next time a prediction fits perfectly, ask who else it would fit."},
        {"id": "seg_007", "text": "Follow for more mind tricks."},
    ]}


def _merged():
    sb = build_rule_based(HORO, "B1", "short")["storyboard"]
    keep = sb["scenes"][:3]
    rest = [i for sc in sb["scenes"][3:] for i in sc["narration_segment_ids"]]
    keep[-1]["narration_segment_ids"] = keep[-1]["narration_segment_ids"] + rest
    keep[-1]["duration"] = 16.0
    sb["scenes"] = keep
    return sb


def test_a_scene_with_many_lines_is_split():
    sb = _merged()
    narr = {s["id"]: s["text"] for s in HORO["segments"]}
    out = finish(sb, "B1", "short", "", "", narration=narr)["storyboard"]
    ids = [i for sc in out["scenes"] for i in sc["narration_segment_ids"]]
    assert ids == [s["id"] for s in HORO["segments"]]  # every line once, in order
    assert all(len(sc["narration_segment_ids"]) <= 3 for sc in out["scenes"])
    assert [sc["scene_id"] for sc in out["scenes"]] == [f"scene_{i:03d}" for i in range(1, len(out["scenes"]) + 1)]
    a, b = out["scenes"][-2], out["scenes"][-1]
    sig = lambda sc: (sc["shots"] and sc["shots"][-1].get("label"), [e["action"] for e in sc["animation_events"]],
                      [t["text"] for t in sc["texts"]])
    assert sig(a) != sig(b)  # the halves are staged differently


def test_short_scenes_are_left_alone():
    sb = build_rule_based(HORO, "B1", "short")["storyboard"]
    narr = {s["id"]: s["text"] for s in HORO["segments"]}
    out = finish(copy.deepcopy(sb), "B1", "short", "", "", narration=narr)["storyboard"]
    assert len(out["scenes"]) == len(sb["scenes"])


def test_a_wide_shot_keeps_every_figure_in_frame():
    """Three figures at x 0.2 / 0.5 / 0.8 in the 1.4x Shorts frame lost the outer two at the edges."""
    from backend.storyboard.builder import SHORTS_GROUP_MARGIN, fit_group
    sc = {"characters": [{"ref": r, "x": x} for r, x in (("a", 0.2), ("b", 0.5), ("c", 0.8))],
          "camera": {"move": "pan_right", "intensity": 0.08}}
    wide = {"start": 0.0, "zoom": 1.4, "focus_x": 0.5, "focus_y": 0.466, "label": "wide"}
    fit_group(wide, sc, 0.78)
    half = 0.5 / wide["zoom"]
    assert wide["focus_x"] - half <= 0.2 - SHORTS_GROUP_MARGIN + 1e-6 and wide["focus_x"] + half >= 0.8 + SHORTS_GROUP_MARGIN - 1e-6
    assert sc["camera"]["move"] == "static"  # a pan across a crowded frame only cuts people off
    close = {"start": 2.0, "zoom": 2.0, "focus_x": 0.2, "focus_y": 0.48, "label": "close"}
    fit_group(close, sc, 0.78)
    assert close["zoom"] == 2.0  # a close-up is about one face
    solo = {"characters": [{"ref": "a", "x": 0.5}], "camera": {}}
    one = {"start": 0.0, "zoom": 1.4, "focus_x": 0.5, "focus_y": 0.466, "label": "wide"}
    fit_group(one, solo, 0.78)
    assert one["zoom"] == 1.4


def test_explainer_rule_draft_varies_place_pose_and_shows_props_big():
    """"NO creativity": a rule draft stood the same neutral figure beside a speck of a prop in one room every scene."""
    from backend.assets.prop_geometry import PROPS
    zeig = {"title": "Zeigarnik", "hook": "Your brain refuses to forget", "segments": [
        {"id": f"s{i}", "text": t} for i, t in enumerate([
            "Your brain refuses to forget the thing you didn't finish.",
            "A waiter remembers every open order perfectly, then forgets it the second you pay.",
            "In the 1920s, a psychologist noticed this in a busy Berlin cafe.",
            "She gave people simple puzzles and stopped them halfway through some of them.",
            "Later, they remembered the interrupted puzzles almost twice as well.",
            "Your mind keeps an open tab for every unfinished job.",
            "That is why a half-watched show keeps pulling you back at night.",
            "And why your to-do list feels heavier than the work itself.",
            "The fix is tiny: write down the very next step, and the tab closes.",
            "It's called the Zeigarnik effect. Follow for more brain glitches."], start=1)]}
    sb = build_rule_based(zeig, "B1", "short")["storyboard"]
    scenes = sb["scenes"]
    places = [sc["background"]["template"] for sc in scenes]
    assert len(set(places)) >= 4, places
    run = max(sum(1 for _ in g) for _, g in __import__("itertools").groupby(places))
    assert run <= 3, places
    poses = [sc["characters"][0]["pose"] for sc in scenes]
    assert len(set(poses)) >= 4, poses
    assert all(a != b or a == "hold" for a, b in zip(poses, poses[1:])), poses
    assert len({sc["characters"][0]["expression"] for sc in scenes}) >= 3
    for sc in scenes:
        for p in sc.get("props", []):
            if p.get("held_by"):
                assert sc["characters"][0]["pose"] == "hold"
            elif max(PROPS[p["prop_id"]].size) < 30 and p.get("visible", True):
                assert float(p.get("scale", 1)) >= 1.5, (sc["scene_id"], p)
    assert any(p.get("held_by") for sc in scenes for p in sc.get("props", []))


def test_long_pictures_never_restate_the_caption():
    """16:9 burns captions too: a headline that is the narration again (or a cut-off piece of it) stays off the picture."""
    script = copy.deepcopy(HORO)
    for seg in script["segments"]:
        seg["beat"] = "build"
    sb = build_rule_based(script, "B1", "long")["storyboard"]
    assert any(len(t["text"].split()) > 4 for sc in sb["scenes"] for t in sc.get("texts", []))
    out = finish(sb, "B1", "long", "", "", narration={s["id"]: s["text"] for s in HORO["segments"]})["storyboard"]
    for sc in out["scenes"]:
        for t in sc.get("texts", []):
            if not str(t.get("ref", "")).startswith("open_"):
                assert len(t["text"].split()) <= 6 and not t["text"].endswith("..."), t["text"]
