"""Judge rejections of 2026-12-12: empty grey scenes, places the cast can't be in, icons on the floor, giant props,
emoji boxes and a crash on a word where a number belongs."""
from backend.animation.params import clean_params
from backend.painting.kaggle_painter import condense
from backend.storyboard.builder import cap_prop_sizes, fill_void_places, narration_place
from backend.storyboard.schema import AnimationEvent, TextElement
from backend.styles.cartoon import staging
from backend.styles.cartoon.paint_kit import kit
from backend.styles.registry import get_style

T = [t for t in get_style("CARTOON").background_templates() if t != "blank"]


def test_words_where_numbers_belong_are_dropped():
    assert clean_params({"rotation": "fast", "x": "0.4", "prop": "p1", "scale": float("nan")}) == {"x": 0.4, "prop": "p1"}
    ev = AnimationEvent(action="prop_move", target="p1", params={"rotation": "fast"})
    assert ev.params == {}


def test_a_void_scene_takes_the_place_of_the_story():
    scenes = [{"scene_id": "s1", "background": {"template": "street", "location": "quiet street", "time_of_day": "night"},
               "narration_segment_ids": ["a"]},
              {"scene_id": "s2", "background": {"template": "blank", "location": "void", "time_of_day": "day"},
               "narration_segment_ids": ["b"]},
              {"scene_id": "s3", "background": {"template": "room", "location": "abstract", "time_of_day": "day"},
               "narration_segment_ids": ["c"]}]
    notes = fill_void_places(scenes, {"a": "You see it.", "b": "It moves.", "c": "Then you walk into the gym."}, T)
    assert len(notes) == 2
    assert scenes[1]["background"]["template"] == "street" and scenes[1]["background"]["time_of_day"] == "night"
    assert scenes[2]["background"]["location"] == "gym"


def test_real_places_beyond_the_hand_built_sets():
    assert narration_place("You sit in a dark movie theater.", T) == ("classroom", "movie theater")
    assert narration_place("You walk into the bank.", T)[0] == "office"
    for line in ("Park the car.", "The stock market fell.", "A stage of grief.", "A study found this.",
                 "Your bank account is a promise."):
        assert narration_place(line, T) is None, line


def test_the_painter_paints_the_named_place_not_the_layout():
    k = kit()
    assert k.place("classroom", "movie theater").startswith("movie theater (an indoor place")
    assert "sofa" in k.place("room", "living room")


def test_painter_prompt_keeps_the_floor_clear_and_the_right_light():
    c = condense(kit().prompt("bedroom", "bedroom", "dusk", "", True))
    assert "bare open floor" in c and "night palette" not in c and "golden low sun" in c
    assert "open clear ground" in condense(kit().prompt("street", "quiet street", "night", "", True))
    assert len(condense(kit().prompt("street", "quiet street", "night", "tense", True)).split()) < 62


def test_idea_icons_float_above_the_head():
    sc = {"characters": [{"ref": "a", "x": 0.4, "facing": "right", "scale": 1.0}],
          "props": [{"ref": "p1", "prop_id": "brain", "x": 0.7, "y": 0.69, "scale": 2.0}]}
    assert staging.float_symbols(sc, 0.70, "short") == 1
    p = sc["props"][0]
    assert p["y"] < 0.4 and abs(p["x"] - 0.4) < 0.05 and p["scale"] <= 1.1 and p["layer"] == "foreground"


def test_props_keep_their_real_size():
    scenes = [{"props": [{"prop_id": "clock", "scale": 2.0}, {"prop_id": "box", "scale": 2.5}, {"prop_id": "cup", "scale": 0.8}]}]
    cap_prop_sizes(scenes)
    assert [p["scale"] for p in scenes[0]["props"]] == [1.15, 1.3, 0.8]


def test_no_emoji_on_screen():
    assert TextElement(ref="t", text="Fast! \U0001F602").text == "Fast!"
    assert TextElement(ref="t", text="10→60 min").text == "10→60 min"
