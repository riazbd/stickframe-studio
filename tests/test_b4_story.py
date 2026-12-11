"""B4 storytelling fixes from the 2026-12-11 judge: the painted place follows the narration, negated features are not
painted, and on-screen text never repeats the spoken words that the captions already show."""
import re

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
