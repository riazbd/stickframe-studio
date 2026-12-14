"""A Shorts scene the model loads with many narration lines is cut in two, so one staging isn't held for 10+ s."""
import copy

from backend.storyboard.builder import finish
from tests.rule_storyboard import build_rule_based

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


def test_long_storyboard_is_asked_in_parts_and_keeps_one_lead(monkeypatch):
    """A 50-line long script ran past the model's answer budget and the whole video fell back to the rule draft.
    Parts are asked one at a time; ids like "7" are matched to "seg_007"; a failed part is asked once more (a part
    that fails twice fails the storyboard: there is no offline draft); every part's lead is the same figure."""
    import json as _json
    import re as _re
    import types
    from backend.storyboard import builder
    segs = [{"id": f"seg_{i:03d}", "text": f"Line number {i} explains one more step of how money moves around town.",
             "beat": "build"} for i in range(1, 51)]
    script = {"title": "Long", "hook": "Money moves", "segments": segs}
    calls = {"n": 0}

    def fake(prompt, kind, max_tokens, validate=None, use_cache=False):
        calls["n"] += 1
        ids = _re.findall(r'"id": "(seg_\d+)"', prompt)
        if calls["n"] == 3:
            raise builder.GenerationFailed("cut off", attempts=[])
        sub = {"title": "x", "hook": "x", "segments": [s for s in segs if s["id"] in ids]}
        data = build_rule_based(sub, "B1", "long")["storyboard"]
        for sc in data["scenes"]:
            sc["narration_segment_ids"] = [str(int(x.split("_")[1])) for x in sc["narration_segment_ids"]]  # "7"
            for c in sc["characters"]:
                if c["ref"] == "hero":
                    c["ref"] = f"lead{calls['n']}"
                    c["character_id"] = "juno" if calls["n"] % 2 else "pip"
            for e in sc["animation_events"]:
                if e.get("target") == "hero":
                    e["target"] = f"lead{calls['n']}"
        return validate(data), types.SimpleNamespace(source="ai:test", attempts=[1])

    monkeypatch.setattr(builder, "_ask_json", fake)
    out = builder.generate_ai(script, "B1", "long")
    scenes = out["storyboard"]["scenes"]
    assert calls["n"] == 6
    covered = [sid for sc in scenes for sid in sc["narration_segment_ids"]]
    assert sorted(covered) == [s["id"] for s in segs]
    assert [sc["scene_id"] for sc in scenes] == [f"scene_{k:03d}" for k in range(1, len(scenes) + 1)]
    leads = {(c["ref"], c["character_id"]) for sc in scenes for c in sc["characters"] if c["ref"] != "pal"}
    assert leads == {("lead1", "juno")}, leads
    assert "5 parts" in out["source"] and any("part 3: asked again" in n for n in out["sanitized"])
    assert all(e.get("target") in {c["ref"] for c in sc["characters"]} | {p["ref"] for p in sc.get("props", [])}
               | {t["ref"] for t in sc.get("texts", [])} | {"camera", "scene", ""} for sc in scenes for e in sc["animation_events"])


def test_long_scenes_get_a_wide_frame_and_alternate_medium_cuts():
    from backend.storyboard.builder import long_layout, LONG_MID_ZOOM
    sc = {"duration": 8.0, "camera": {"move": "drift", "intensity": 0.04},
          "characters": [{"ref": "hero", "x": 0.34, "visible": True}],
          "props": [{"prop_id": "brain", "x": 0.68}],
          "texts": [{"text": "early", "start": 0.5}, {"text": "late", "start": 5.0}]}
    wide = long_layout(dict(sc, camera=dict(sc["camera"]), texts=list(sc["texts"])), 0.84, index=0)
    assert [s["label"] for s in wide["shots"]] == ["wide"]
    z, fx = wide["shots"][0]["zoom"], wide["shots"][0]["focus_x"]
    assert z > 1.0 and fx - 0.5 / z <= 0.34 - 0.05 and fx + 0.5 / z >= 0.68 + 0.05  # figure and prop both in frame
    mid = long_layout({**sc, "camera": dict(sc["camera"]), "texts": [dict(t) for t in sc["texts"]]}, 0.84, index=1)
    assert [s["label"] for s in mid["shots"]] == ["wide", "medium"] and mid["shots"][1]["zoom"] == LONG_MID_ZOOM
    assert [t["text"] for t in mid["texts"]] == ["early"] and mid["camera"]["move"] == "static"
    assert long_layout({"shots": [{"start": 0, "zoom": 1.2}], "characters": []}, 0.84)["shots"] == [{"start": 0, "zoom": 1.2}]


def test_a_story_short_is_storyboarded_in_parts(monkeypatch):
    # 2026-12-12: a 24-line story Short in one answer dropped its first 17 lines
    import re as _re
    import types
    from backend.storyboard import builder
    segs = [{"id": f"seg_{i:03d}", "text": f"Line {i} of the rain story moves the walk home one step on.", "beat": "build"}
            for i in range(1, 25)]
    script = {"title": "Rain", "hook": "Rain", "segments": segs}
    seen = []

    def fake(prompt, kind, max_tokens, validate=None, use_cache=False):
        ids = _re.findall(r'"id": "(seg_\d+)"', prompt)
        seen.append((len(ids), max_tokens, "main setting" in prompt))
        data = build_rule_based({"title": "x", "hook": "x", "segments": [s for s in segs if s["id"] in ids]}, "B1", "short")
        return validate(data["storyboard"]), types.SimpleNamespace(source="ai:test", attempts=[1])

    monkeypatch.setattr(builder, "_ask_json", fake)
    out = builder.generate_ai(script, "B1", "short")
    assert len(seen) == 2 and all(n <= 12 for n, _, _ in seen) and all(m for _, _, m in seen)
    covered = sorted(sid for sc in out["storyboard"]["scenes"] for sid in sc["narration_segment_ids"])
    assert covered == [s["id"] for s in segs]
    seen.clear()
    builder.generate_ai({**script, "segments": segs[:14]}, "B1", "short")
    assert len(seen) == 1 and seen[0][1] >= 9000


def test_scenes_whose_ids_name_no_line_get_the_lines_in_order(monkeypatch):
    # 2026-12-13: a 13-line Short's scenes named none of its lines, so the AI storyboard was thrown away
    import re as _re
    import types
    from backend.storyboard import builder
    segs = [{"id": f"seg_{i:03d}", "text": f"Line {i} about the last dryer on a rainy night.", "beat": "build"}
            for i in range(1, 14)]
    script = {"title": "Dryer", "hook": "Dryer", "segments": segs}

    def fake(prompt, kind, max_tokens, validate=None, use_cache=False):
        ids = _re.findall(r'"id": "(seg_\d+)"', prompt)
        data = build_rule_based({"title": "x", "hook": "x", "segments": [s for s in segs if s["id"] in ids]}, "B1", "short")
        for sc in data["storyboard"]["scenes"]:
            sc["narration_segment_ids"] = ["opening line"]
        return validate(data["storyboard"]), types.SimpleNamespace(source="ai:test", attempts=[1])

    monkeypatch.setattr(builder, "_ask_json", fake)
    out = builder.generate_ai(script, "B1", "short")
    covered = [sid for sc in out["storyboard"]["scenes"] for sid in sc["narration_segment_ids"]]
    assert covered == [s["id"] for s in segs]
    assert any("spread" in n for n in out["sanitized"])


def test_a_part_that_fails_twice_fails_the_storyboard(monkeypatch):
    from backend.storyboard import builder
    segs = [{"id": f"seg_{i:03d}", "text": f"Line {i} of a long walk.", "beat": "build"} for i in range(1, 51)]

    def fake(prompt, kind, max_tokens, validate=None, use_cache=False):
        raise builder.GenerationFailed("cut off", attempts=[])

    monkeypatch.setattr(builder, "_ask_json", fake)
    import pytest as _pt
    with _pt.raises(builder.GenerationFailed, match="failed twice"):
        builder.generate_ai({"title": "L", "hook": "L", "segments": segs}, "B1", "long")


def test_everyday_time_words_are_read_as_one_of_the_three_looks():
    # 2026-12-13: a whole storyboard was refused because one scene's time of day was "evening"
    from backend.storyboard.schema import BackgroundSpec
    assert BackgroundSpec(time_of_day="Evening").time_of_day == "dusk"
    assert BackgroundSpec(time_of_day="morning").time_of_day == "day"
    assert BackgroundSpec(time_of_day="midnight").time_of_day == "night"
    assert BackgroundSpec(time_of_day="night").time_of_day == "night"


def test_a_cancelled_storyboard_job_stops_before_the_next_part(monkeypatch):
    # 2026-12-13: a timed-out storyboard kept asking the AI for every part left while the second try queued behind it
    import pytest
    from backend.storyboard import builder
    segs = [{"id": f"seg_{i:03d}", "text": f"Line {i} of the story.", "beat": "build"} for i in range(1, 31)]
    asked = []

    class Cancelled(Exception):
        pass

    checks = {"n": 0}

    def check():
        checks["n"] += 1
        if checks["n"] > 1:
            raise Cancelled()

    monkeypatch.setattr(builder, "_generate_ai_part", lambda *a, **k: (asked.append(1), {"storyboard": {"scenes": []}, "source": "ai:test"})[1])
    with pytest.raises(Cancelled):
        builder.generate_ai({"title": "t", "hook": "h", "segments": segs}, "CARTOON", "short", check=check)
    assert asked == [1]


def test_the_agency_gives_a_storyboard_in_parts_enough_time():
    from agency import factory
    assert factory.STORYBOARD_LIMIT_S["short"] >= 2400 and factory.STORYBOARD_LIMIT_S["long"] >= 7200


def test_an_answer_that_stops_early_asks_for_the_rest(monkeypatch):
    """2026-12-14: the writer stopped five lines before a part's end and the whole long video failed."""
    import re as _re
    import types
    from backend.storyboard import builder
    from tests.rule_storyboard import build_rule_based
    segs = [{"id": f"seg_{i:03d}", "text": f"Line {i} tells one more small step of the morning routine at home.",
             "beat": "build"} for i in range(1, 21)]
    script = {"title": "Long", "hook": "Mornings", "segments": segs}
    calls = {"n": 0}

    def fake(prompt, kind, max_tokens, validate=None, use_cache=False):
        calls["n"] += 1
        ids = _re.findall(r'"id": "(seg_\d+)"', prompt)
        if calls["n"] == 2:
            ids = ids[:-5]          # stopped short
        data = build_rule_based({"title": "x", "hook": "x", "segments": [s for s in segs if s["id"] in ids]}, "B1", "long")["storyboard"]
        return validate(data), types.SimpleNamespace(source="ai:test", attempts=[1])

    monkeypatch.setattr(builder, "_ask_json", fake)
    out = builder.generate_ai(script, "B1", "long")
    covered = [sid for sc in out["storyboard"]["scenes"] for sid in sc["narration_segment_ids"]]
    assert sorted(covered) == [s["id"] for s in segs] and calls["n"] == 3
    assert any("asked for again" in n for n in out["sanitized"])


def test_a_long_script_never_tells_the_same_moment_twice():
    """2026-12-14: long scripts failed the story check for loops; each chapter now sees what was already told, and a
    line that repeats an earlier one is left out."""
    from backend.content import engine
    segs = [{"text": "You open one tab to check the bus times, then another for the weather."},
            {"text": "The kettle clicks off and you forget you even boiled it."},
            {"text": "You open one tab to check the bus times and then another one for the weather."},
            {"text": "OK."}, {"text": "OK."}]
    out = engine.drop_repeats(segs)
    assert [x["text"] for x in out] == [segs[0]["text"], segs[1]["text"], "OK.", "OK."]
    long = [{"text": f"Moment number {i} happens with the blue mug on the windowsill today."} for i in range(60)]
    told = engine._told_so_far(long)
    assert len(told) <= engine.TOLD_CHARS and "Moment number 59" in told


def test_an_outline_that_plans_one_moment_twice_is_asked_again(monkeypatch):
    import pytest
    import types
    from backend.content import engine
    asked = []

    def fake(prompt, kind, max_tokens, validate=None, use_cache=False):
        asked.append(kind)
        same = {"title": "x", "point": "your friend sits quietly in the passenger seat while you finally start the taxes",
                "example": "the parked car in the garage"}
        d = {"chapters": [dict(same, title=f"c{i}") for i in range(6)]}
        try:
            return validate(d), types.SimpleNamespace(source="t", attempts=[1])
        except ValueError as e:
            raise engine.GenerationFailed(str(e), [1])

    monkeypatch.setattr(engine, "_ask_json", fake)
    with pytest.raises(engine.GenerationFailed, match="same moment"):
        engine.write_in_chapters({"title": "Body double"}, {}, "calm", 1100, 1300)
