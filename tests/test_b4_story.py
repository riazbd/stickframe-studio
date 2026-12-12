"""B4 storytelling fixes from the 2026-12-11 judge: the painted place follows the narration, negated features are not
painted, and on-screen text never repeats the spoken words that the captions already show."""
import re

import pytest

from backend.storyboard import builder
from backend.styles.registry import get_style


def test_place_comes_from_the_narration():
    tm = get_style("B4").background_templates()
    assert builder.narration_place("I woke up in a basement with no windows, and the door was locked.", tm) == \
        ("basement", "basement with no windows")
    assert builder.narration_place("We ran down the long dark hallway toward the stairs.", tm) == ("hallway", "long dark hallway")
    assert builder.narration_place("You feel it before you hear it.", tm) is None


def test_ground_places_overrides_a_template_that_contradicts_the_voice():
    script = {"segments": [{"id": "s1", "text": "I woke up in a basement with no windows."},
                           {"id": "s2", "text": "Then I heard breathing behind me."}]}
    data = {"scenes": [
        {"scene_id": "scene_001", "narration_segment_ids": ["s1"], "background": {"template": "alley", "location": "dark alley"}},
        {"scene_id": "scene_002", "narration_segment_ids": ["s2"], "background": {"template": "street", "location": "the street"}},
    ]}
    data, notes = builder.ground_places(data, script, "B4")
    bg1, bg2 = data["scenes"][0]["background"], data["scenes"][1]["background"]
    assert bg1 == {"template": "basement", "location": "basement with no windows"} and notes
    assert bg2["template"] == "street"  # the narration names no place: the model's choice stays


def test_negated_features_become_positive_paint_words():
    kit = get_style("B4").paint_kit()
    p = kit.prompt("room", "a room with no windows", "night", "tense", portrait=True)
    assert "windowless" in p
    assert not re.search(r"\bwindows?\b(?! ?less)", p.replace("windowless", "")), p
    p2 = kit.prompt("alley", "dark alley", "night", "tense", portrait=True)
    assert "fire escape" in p2


def test_b4_short_drops_text_that_repeats_the_narration():
    script = {"segments": [{"id": "s1", "text": "Never open the basement door after midnight."},
                           {"id": "s2", "text": "The lock turned by itself."}]}
    sb = builder.build_rule_based(script, "B4", "short")["storyboard"]
    sb["scenes"][1]["texts"] = [{"ref": "t1", "text": "Lock turned by itself", "role": "headline", "x": 0.5, "y": 0.4},
                                {"ref": "t2", "text": "3:00 AM", "role": "number", "x": 0.5, "y": 0.45}]
    narration = {s["id"]: s["text"] for s in script["segments"]}
    out = builder.finish(sb, "B4", "short", "Basement door", "after midnight", narration=narration)["storyboard"]
    first, second = out["scenes"]
    texts0 = [t["text"] for t in first["texts"]]
    assert "Basement door" not in texts0
    assert [t["text"] for t in second["texts"]] == ["3:00 AM"]
    # without narration (or for B1) nothing changes
    keep = builder.finish(sb, "B4", "short", "Basement door", "after midnight")["storyboard"]
    assert "Basement door" in [t["text"] for t in keep["scenes"][0]["texts"]]
    assert get_style("B1").traits.drop_spoken_text is False


def test_opening_without_titles_has_no_scrim():
    scene = {"narration_segment_ids": ["s1"], "opening": {"template": "b4-portrait-poster-v1"},
             "texts": [{"ref": "open_setup", "text": "Never open the basement door", "role": "setup"}]}
    builder.drop_spoken_texts(scene, {"s1": "Never open the basement door after midnight."})
    assert scene["texts"] == [] and "opening" not in scene


def test_model_slips_no_longer_throw_away_the_ai_storyboard():
    """Live failures on 11 Dec: each of these sent a video to the plainer rule-based storyboard."""
    from backend.storyboard.builder import build_rule_based, finish, nearest_transition, sanitize, spread_segments
    from tests.scripts import SCRIPTS
    assert nearest_transition("fade_to_black") == "dip_black" and nearest_transition("swirl") == "cut"
    sb = build_rule_based(SCRIPTS["phone"], "B1", "short")["storyboard"]
    sc = sb["scenes"][0]
    sc["transition"] = {"type": "fade_to_black"}
    if sc.get("props"):
        sc["props"][0]["state"] = "screen_on"
    clean, notes = sanitize(sb, "B1", "short")
    assert clean["scenes"][0]["transition"]["type"] == "dip_black"
    assert all(isinstance(p.get("state", {}), dict) for p in clean["scenes"][0].get("props", []))
    scenes = [{"narration_segment_ids": []} for _ in range(3)]
    spread_segments(scenes, ["s1", "s2", "s3", "s4", "s5", "s6", "s7"])
    assert [x for s in scenes for x in s["narration_segment_ids"]] == ["s1", "s2", "s3", "s4", "s5", "s6", "s7"]
    assert all(s["narration_segment_ids"] for s in scenes)
    # a text the Shorts layout removes (too long) must take its reveal event with it
    for style in ("B1", "B9"):
        sb = build_rule_based(SCRIPTS["phone"], style, "short")["storyboard"]
        sc = sb["scenes"][0]
        sc.setdefault("texts", []).append({"ref": "t_long", "text": "a sentence far too long for a Short's screen", "role": "headline",
                                           "x": 0.5, "y": 0.3, "start": 0.2})
        sc.setdefault("animation_events", []).append({"id": "tl", "action": "text_reveal", "target": "t_long", "start": 0.2, "duration": 0.5})
        out = finish(sb, style, "short")["storyboard"]
        assert not any(e.get("target") == "t_long" for e in out["scenes"][0]["animation_events"])


@pytest.mark.parametrize("style", ["B1", "B4", "B9"])
def test_second_beat_only_adds_real_actions(style):
    # live: second_beat picked "determined" (a pose, not an action) for angry/proud leads, so validate() failed and
    # every AI storyboard fell back to the rule-based template
    from backend.storyboard.builder import BEAT_POSES, build_rule_based, finish
    from backend.storyboard.schema import ACTIONS
    from tests.scripts import SCRIPTS
    sb = build_rule_based(SCRIPTS["phone"], style, "short")["storyboard"]
    for k, expr in enumerate(BEAT_POSES):
        for sc in sb["scenes"]:
            for c in sc.get("characters", []):
                c["expression"] = expr
        out = finish(sb, style, "short", "", "")["storyboard"]  # validate() raises on an unknown action
        assert all(e["action"] in ACTIONS for sc in out["scenes"] for e in sc["animation_events"]), expr


def test_scenes_do_not_all_open_on_the_same_framing():
    # judge 2026-12-12: "near-identical framing across scenes"
    from backend.storyboard.builder import build_rule_based, finish
    from tests.scripts import SCRIPTS
    sb = finish(build_rule_based(SCRIPTS["phone"], "B4", "short")["storyboard"], "B4", "short", "", "")["storyboard"]
    firsts = [(sc["shots"][0]["label"], round(sc["shots"][0]["zoom"], 2)) for sc in sb["scenes"]]
    assert len(set(firsts)) >= 3, firsts


def test_one_room_videos_move_to_neighbouring_places():
    # live 2026-12-12: the AI kept 10 of 10 B4 scenes in one bedroom; the judge rejected "nearly identical backgrounds"
    from backend.storyboard.builder import vary_places
    lines = ["You hear a knock at 3 AM.", "Do not answer it.", "The knocking moves along the wall.",
             "Go back to your bedroom and lock it.", "Count to one hundred.", "Only open it when the sun is up."]
    script = {"segments": [{"id": f"s{i}", "text": t} for i, t in enumerate(lines)]}
    data = {"scenes": [{"scene_id": f"scene_{i}", "narration_segment_ids": [f"s{i}"],
                        "background": {"template": "bedroom", "location": "bedroom"}} for i in range(6)]}
    import copy
    out, notes = vary_places(copy.deepcopy(data), script, "B4")
    places = [sc["background"]["location"] for sc in out["scenes"]]
    assert len(set(places)) == 3, places
    assert places[0] == places[1] == "bedroom"
    assert out["scenes"][3]["background"]["template"] == "bedroom"  # the line names its own place
    assert vary_places(out, script, "B4")[1] == []  # already varied: left alone
    assert vary_places(data, script, "B1")[1] == []  # only styles with place neighbours
