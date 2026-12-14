"""Each video's own look (rendering/treatment.py): chosen by the system, never the last videos' look again, weighed by
results, and kept for every later render of the same video."""
from PIL import Image

from backend.rendering import treatment
from backend.styles.registry import get_style


def test_the_look_never_repeats_the_last_videos_and_follows_the_story():
    recent = [{"grade": "warm_film", "captions": "poster", "camera": "handheld"},
              {"grade": "golden_hour", "captions": "marker", "camera": "steady"},
              {"grade": "punchy", "captions": "cobalt", "camera": "steady"}]
    for i in range(30):
        t = treatment.choose("I laughed at my sunny kitchen and the happy dog", recent, f"p{i}")
        assert t["grade"] in treatment.LIGHT_GRADES and t["grade"] not in {"warm_film", "golden_hour", "punchy"}
        assert t["captions"] != "sunny"      # three caption looks: the newest two are ruled out, then the newest
        assert t["camera"] == "steady"
    tense = treatment.choose("the dark hallway, a scream, fear and panic, a creeping dread", [], "x")
    assert tense["grade"] in treatment.TENSE_GRADES


def test_looks_that_score_worse_are_picked_less_and_the_last_videos_are_never_copied():
    rows = ([{"treatment": {"grade": "moody", "captions": "poster", "camera": "steady"}, "score": 4.0}] * 3
            + [{"treatment": {"grade": "punchy", "captions": "cobalt", "camera": "handheld"}, "score": 8.5}] * 3)
    w = treatment.learn(rows)
    assert w["grade"]["punchy"] > 1.0 > w["grade"]["moody"] >= treatment.MIN_W
    picks = [treatment.choose("a calm day", [], f"s{i}", {"grade": {"punchy": 3.0, "clean": 0.25}})["grade"]
             for i in range(300)]
    assert picks.count("punchy") > 3 * picks.count("clean")
    # the weights never override the rule against the last videos' look
    last = [{"grade": "punchy", "captions": "rounded", "camera": "steady"}]
    assert all(treatment.choose("a calm day", last, f"s{i}", {"grade": {"punchy": 3.0}})["grade"] != "punchy"
               for i in range(50))
    assert treatment.learn([{"treatment": {"grade": "moody", "captions": "poster", "camera": "steady"}, "score": 5}]) == {}


def test_a_stored_look_is_kept_only_when_the_renderer_knows_every_part():
    assert treatment.valid({"grade": "moody", "captions": "poster", "camera": "steady"})
    assert treatment.valid({"grade": "sepia_ai_says", "captions": "poster", "camera": "steady"}) is None
    assert treatment.valid("moody") is None


def test_the_grade_and_caption_look_change_the_frame_and_a_handheld_camera_only_drifts_a_little():
    img = Image.new("RGB", (64, 64), (120, 160, 200))
    assert treatment.grade(img, "clean").getpixel((5, 5)) == (120, 160, 200)
    warm = treatment.grade(img, "golden_hour").getpixel((5, 5))
    assert warm[0] > 120 and warm[2] < 200
    style = get_style("CARTOON")
    cs = style.caption_style("short", 1080, 1920)
    poster = treatment.caption_style(cs, "poster", "short", 1080, 1920)
    assert poster.font == "anton" and poster.fill == "#EFE8DA" and poster.outline == "#0E0D0C"
    assert treatment.caption_style(cs, "rounded", "short", 1080, 1920) == cs
    for k in range(200):
        dx, dy = treatment.camera_offset("handheld", k * 0.1, "seed")
        assert abs(dx) <= treatment.HANDHELD_PX and abs(dy) <= treatment.HANDHELD_PX
    assert treatment.camera_offset("steady", 3.0, "seed") == (0.0, 0.0)
    # the zoom leaves room for the drift: no picture edge can show
    margin = 1080 * (1 - 1 / treatment.HANDHELD_ZOOM) / 2
    assert margin > treatment.HANDHELD_PX
