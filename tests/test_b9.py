"""B9 Whiteboard Animation: one pen, editor drags, pen lettering and captions."""
from __future__ import annotations

import copy

import pytest
import numpy as np

from backend.animation.scene_runtime import SceneRuntime, drag_phases
from backend.captions.engine import CaptionDrawer, Cue
from backend.config.settings import FORMATS
from backend.rendering.compositor import SceneRenderer
from backend.storyboard.builder import sanitize, vocabulary
from backend.styles.b9 import motion_rules, pen_plan
from backend.styles.kit import lettering, pen_schedule
from backend.styles.registry import get_style

SCENE = {
    "scene_id": "scene_001", "sequence": 1, "visual_style": "B9", "duration": 9.0,
    "background": {"template": "board"},
    "characters": [{"ref": "ben", "character_id": "b9_ben", "x": 0.25, "pose": "stand", "expression": "neutral"}],
    "props": [{"ref": "coin", "prop_id": "coin", "x": 0.55, "y": 0.6, "scale": 1.6, "visible": False},
              {"ref": "arr", "prop_id": "arrow", "x": 0.7, "y": 0.5, "scale": 1.3, "visible": False}],
    "texts": [{"ref": "t1", "text": "Save a little", "role": "headline", "x": 0.5, "y": 0.14, "start": 0.2},
              {"ref": "t2", "text": "every day", "role": "label", "x": 0.4, "y": 0.72, "start": 3.0}],
    "animation_events": [
        {"id": "e1", "action": "draw_on", "target": "coin", "start": 2.0, "duration": 0.8},
        {"id": "e2", "action": "draw_on", "target": "arr", "start": 4.0, "duration": 0.6},
        {"id": "e3", "action": "drag", "target": "t2", "start": 6.0, "duration": 1.5, "params": {"x": 0.55, "y": 0.78}},
    ],
}


def _scene():
    return copy.deepcopy(SCENE)


def test_one_pen_for_the_whole_canvas():
    st = get_style("B9")
    sp = pen_plan.build(_scene(), st, "long")
    strokes = sp.plan.strokes
    kinds = {o.kind for o in sp.owners}
    assert {"char", "prop", "text"} <= kinds
    assert len(strokes) > 30
    n, pairs = pen_schedule.max_concurrency(strokes)
    assert n == 1, pairs[:3]
    # the pen never writes during the editor operation
    for s in strokes:
        assert not (s.start < 7.5 and s.end > 6.0), s.sid
    # no owner starts before its semantic onset
    for o in sp.owners:
        assert o.strokes[0].start >= o.onset - 1e-9
    ledger = sp.ledger("scene_001")
    assert ledger and {"scene", "stroke", "gid", "start", "end"} <= set(ledger[0])


def test_one_tight_beat_does_not_rush_the_scene():
    st = get_style("B9")
    sc = _scene()
    sc["duration"] = 30.0
    sc["texts"][0]["start"] = 3.0
    sc["texts"][1]["start"] = 10.0
    sc["animation_events"] = [{"id": "a", "action": "draw_on", "target": "coin", "start": 6.0, "duration": 0.8},
                              {"id": "b", "action": "draw_on", "target": "arr", "start": 14.0, "duration": 0.6},
                              {"id": "c", "action": "draw_on", "target": "late", "start": 20.0, "duration": 0.6}]
    sc["props"].append({"ref": "late", "prop_id": "box", "x": 0.85, "y": 0.6, "visible": False})
    sp = pen_plan.build(sc, st, "long")
    assert sp.plan.speedup == 1.0
    # a crowded final beat speeds up only itself
    sc["duration"] = 21.0
    sp = pen_plan.build(sc, st, "long")
    first = sp.owner("ben").strokes
    assert abs((first[-1].end - first[0].start) - (sp.owner("ben").finish - first[0].start)) < 1e-9
    base = pen_plan.build({**sc, "duration": 30.0}, st, "long").owner("ben")
    assert abs(base.finish - sp.owner("ben").finish) < 1e-6


def test_drag_moves_the_same_owner_and_shows_ui_only_during_it():
    st = get_style("B9")
    spec = FORMATS["long"]
    rt = SceneRuntime(_scene(), st, "long", spec.width, spec.height)
    m0, m1 = drag_phases(6.0, 1.5)
    x_before = next(t for t in rt.frame(6.0).texts if t.ref == "t2").x
    x_mid = next(t for t in rt.frame((m0 + m1) / 2).texts if t.ref == "t2").x
    x_after = next(t for t in rt.frame(8.5).texts if t.ref == "t2").x
    assert abs(x_before - 0.4 * spec.width) < 1 and abs(x_after - 0.55 * spec.width) < 1
    assert x_before < x_mid < x_after  # continuous movement, no teleport

    r = SceneRenderer(_scene(), st, "long", out_w=640)

    def blue(t):
        a = np.asarray(r.render(t, int(t * 30))).astype(int)
        return int(((a[..., 2] - a[..., 0] > 60) & (a[..., 2] > 150)).sum())
    assert blue(5.5) == 0
    assert blue((m0 + m1) / 2) > 20      # selection box attached while moving
    assert blue(8.6) == 0                # released: no lingering UI


def test_drag_is_a_b9_only_action():
    assert "drag" in vocabulary("B9")["actions"]
    assert "drag" not in vocabulary("B1")["actions"]
    data = {"scenes": [{"duration": 4, "background": {"template": "blank"}, "characters": [],
                        "props": [{"ref": "c", "prop_id": "coin"}], "texts": [],
                        "animation_events": [{"action": "drag", "target": "c", "start": 1, "duration": 1}]}]}
    clean, notes = sanitize(data, "B1", "long")
    assert clean["scenes"][0]["animation_events"] == [] and any("drag" in n for n in notes)
    clean, _ = sanitize(data, "B9", "long")
    assert clean["scenes"][0]["animation_events"][0]["action"] == "drag"


def test_lettering_coverage_and_validator():
    assert lettering.covers("Save $5 today!")
    assert not lettering.covers("টাকা")
    st = get_style("B9")
    sc = _scene()
    sc["texts"].append({"ref": "bn", "text": "টাকা", "role": "label", "x": 0.5, "y": 0.5, "start": 1})
    codes = {i["code"] for i in st.validate_scene(sc, "long")}
    assert "b9_text_glyphs" in codes
    assert not [i for i in st.validate_scene(_scene(), "long") if i["level"] == "error"]


def test_balanced_wrap_has_no_orphan_word():
    lines = lettering.wrap("If you save one dollar every day,", 44, 1080 * 0.84 * 0.62)
    assert len(lines) == 2
    w = [lettering.measure(x, 44) for x in lines]
    assert min(w) > 0.6 * max(w)


def test_captions_are_written_by_the_pen():
    st = get_style("B9")
    spec = FORMATS["short"]
    sc = _scene()
    cd = CaptionDrawer([Cue(0.0, 9.0, "a year later you have 365 dollars.")], st, "short", spec.width, spec.height)
    r = SceneRenderer(sc, st, "short", out_w=540, caption_drawer=cd)
    a = np.asarray(r.render(0.05, 1)).astype(int)
    band = a[int(a.shape[0] * 0.74):int(a.shape[0] * 0.82)]
    gray = ((abs(band[..., 0] - 86) < 40) & (abs(band[..., 1] - 86) < 40) & (abs(band[..., 2] - 86) < 40)).sum()
    assert gray > 200
    from backend.styles.base_style import RenderContext
    ctx = RenderContext("short", spec.width, spec.height, 30, 0, 0.0, 0.0, 1, sc)
    assert st.draw_caption(r.render(0.0), "Bonjour", 0.0, ctx) is True
    assert st.draw_caption(r.render(0.0), "টাকা", 0.0, ctx) is False  # falls back to the TTF caption style


def test_motion_density_fills_long_still_windows():
    st = get_style("B9")
    sc = _scene()
    sc["duration"] = 20.0
    sc["animation_events"] = [e for e in sc["animation_events"] if e["action"] != "drag"]
    sc["texts"].append({"ref": "t3", "text": "habit", "role": "label", "x": 0.75, "y": 0.3, "start": 5.0})
    st.ensure_motion_density(sc, "long")
    sp = pen_plan.build(sc, st, "long")
    assert all(b - a <= motion_rules.MAX_STATIC + 1e-6 for a, b in motion_rules.gaps(sc, sp))
    assert sc["transition"]["type"] == "cut" and sc["camera"]["move"] == "static"
    assert any(e["action"] == "drag" for e in sc["animation_events"])


def test_frames_are_white_canvas_with_ink_and_music_profile():
    st = get_style("B9")
    r = SceneRenderer(_scene(), st, "long", out_w=480)
    first = np.asarray(r.render(0.0, 0))
    late = np.asarray(r.render(8.8, 264))
    assert first.mean() > 252                      # a fresh white canvas
    assert (late < 100).sum() > (first < 100).sum() + 500  # ink accumulates
    from backend.audio import synth
    m = synth.music("tiptoe", 4.0, "t")
    assert np.isfinite(m).all() and np.abs(m).max() > 0


def test_continued_canvas_keeps_finished_ink_where_it_ended():
    st = get_style("B9")
    a = _scene()
    b = {"scene_id": "scene_002", "sequence": 2, "visual_style": "B9", "duration": 5.0,
         "background": {"template": "board", "continue_canvas": True},
         "characters": [{"ref": "ben", "character_id": "b9_ben", "x": 0.25, "pose": "stand", "expression": "neutral"}],
         "props": [{"ref": "box", "prop_id": "box", "x": 0.85, "visible": False}], "texts": [],
         "animation_events": [{"id": "w", "action": "wave", "target": "ben", "start": 1.0, "duration": 1.0},
                              {"id": "d", "action": "draw_on", "target": "box", "start": 0.5, "duration": 0.6}]}
    c = {**copy.deepcopy(b), "scene_id": "scene_003", "background": {"template": "board"}}
    scenes = [a, b, c]
    st.link_scenes(scenes, "long")
    st.link_scenes(scenes, "long")  # idempotent
    refs = [x["ref"] for x in b["characters"]]
    assert refs == ["ben"]                                       # the same figure continues, not a second copy
    assert b["characters"][0]["predrawn"]
    kept = {t["ref"]: t for t in b["texts"]}
    assert kept["t2"]["predrawn"] and abs(kept["t2"]["x"] - 0.55) < 1e-3  # where the drag left it
    assert {p["ref"] for p in b["props"]} == {"coin", "arr", "box"}
    sp = pen_plan.build(b, st, "long")
    assert {o.gid for o in sp.owners if o.strokes and o.strokes[0].start >= 0} == {"box"}  # only new ink is drawn
    assert not any(x.get("predrawn") for k in ("characters", "props", "texts") for x in c[k])  # a cut is a fresh canvas
    r = SceneRenderer(b, st, "long", out_w=480)
    first = np.asarray(r.render(0.0, 0))
    assert (first < 100).sum() > 500                              # the kept drawing is there from the first frame


def test_rule_labels_come_from_the_narration():
    # live judge: "Placeholder text labels ('chart', 'laptop') look unpolished"
    from backend.storyboard.builder import build_rule_based
    from backend.styles.b9.rule_layout import keyword_label
    from tests.scripts import SCRIPTS
    assert keyword_label("A penny doubled for 30 days becomes 5 million dollars.", "chart") == "30 days"
    assert keyword_label("Your phone is warm, and it is not broken.", "phone") == "phone"  # a denied word is never written
    assert keyword_label("Moving charge leaves heat behind.", "chart", avoid="moving") == "charge"
    sb = build_rule_based(SCRIPTS["phone"], "B9", "short")["storyboard"]
    labels = [t["text"] for sc in sb["scenes"] for t in sc["texts"] if t.get("role") == "label"]
    assert "millions" in labels and "charge" in labels  # the word that drew the battery
    assert all(not lab.startswith("more ") for lab in labels)


def test_second_label_stays_for_the_whole_scene():
    # the Shorts close-up cleared texts half way through every second scene, but B9's camera never moves, so the
    # result's label vanished half written
    from backend.storyboard.builder import build_rule_based, finish
    from tests.scripts import SCRIPTS
    sb = finish(build_rule_based(SCRIPTS["phone"], "B9", "short")["storyboard"], "B9", "short", "", "")["storyboard"]
    lab2 = [t for t in sb["scenes"][1]["texts"] if t["ref"] == "lab2"]
    assert lab2 and lab2[0].get("end") is None


def test_spelled_numbers_are_written_as_numbers():
    """The board labelled 'the ruler shortens to eleven inches' with 'shortens'; the number is the point."""
    from backend.styles.b9.rule_layout import digits, keyword_label
    assert keyword_label("Prices climb and the ruler shortens to eleven inches.", "ruler") == "11 inches"
    assert keyword_label("Twenty five people saw it happen.", "x") == "25 people"
    assert digits("It happens often, one at a time.") == "It happens often, one at a time."


def test_board_labels_say_what_the_drawing_does():
    """A price tag labelled 'shortens' (the line's longest word) now reads 'prices climb'; a measure in inches only
    labels the ruler; '12-inch' is written as a number."""
    from backend.styles.b9.rule_layout import drawn_word, keyword_label
    line = "Prices climb and the ruler shortens to eleven inches."
    assert drawn_word(line, "price_tag") == "prices climb"
    assert keyword_label(line, "ruler", prop_id="ruler") == "11 inches"
    assert keyword_label(line, "tag", prop_id="price_tag") != "11 inches"
    assert keyword_label("A dollar bill rests beside a twelve‑inch ruler.", "ruler", prop_id="ruler") == "12 inch"


def test_a_short_scene_finishes_its_label_before_the_cut():
    """Each beat used to take the calmest pace that kept it on time, so a 4.3 s board drew the figure and object
    slowly and its label was still being written at the cut (or never showed). Beats now share a faster floor pace
    when that makes the whole scene fit."""
    from backend.styles.kit import pen_schedule
    st = get_style("B9")
    sc = _scene()
    sc["duration"] = 6.5
    calm = pen_plan.build({**sc, "duration": 30.0}, st, "long")
    if calm.plan.finish <= 6.5 - pen_plan.END_HOLD:
        pytest.skip("the test scene fits at a calm pace")
    sp = pen_plan.build(sc, st, "long")
    assert sp.plan.overflow == 0 or sp.plan.finish < calm.plan.finish
    assert pen_schedule.KMIN_STEPS[0] == 1.0


def test_every_other_board_swaps_presenter_and_drawing():
    from backend.storyboard.builder import build_rule_based
    script = {"title": "t", "hook": "h", "segments": [{"id": f"s{i}", "text": t} for i, t in enumerate(
        ["Your wallet feels light.", "Prices climb at the store.", "The bank pays interest.", "Your savings grow.",
         "A receipt shows the fee.", "The calculator says no."])]}
    sb = build_rule_based(script, "B9", "short")["storyboard"]
    heroes = [next(c for c in sc["characters"] if c["ref"] == "hero") for sc in sb["scenes"]]
    props = [next(p for p in sc["props"] if p["prop_id"] != "arrow") for sc in sb["scenes"]]
    for i, (h, p) in enumerate(zip(heroes, props)):
        flipped = (i // 2) % 2 == 1
        assert (h["x"] > 0.5) == flipped and (p["x"] < 0.5) == flipped
        assert h["facing"] == ("left" if flipped else "right")


def test_long_whiteboard_drawings_fill_the_board_and_keep_their_dots():
    """16:9 boards: drawings were a fifth of the board's height with its top bare; a big "?" lost its dot (it was
    judged a colour field at its drawn size) and the label of a grown drawing sat on top of it."""
    from backend.animation.state import PropState
    from backend.assets.prop_geometry import PROPS
    from backend.storyboard.builder import build_rule_based, finish
    from backend.styles.b9 import props as b9_props
    from tests.scripts import SCRIPTS

    qid = next(k for k in PROPS if "question" in k)
    st = get_style("B9")
    marks = [s for s in b9_props.strokes(PropState("q", qid, 500, 500, 3.0, 0.0), st.char_base_height("long")) if s.kind == "mark"]
    assert marks, "the dot of a large question mark is drawn"
    sb = finish(build_rule_based(SCRIPTS["phone"], "B9", "long")["storyboard"], "B9", "long", "", "")["storyboard"]
    H = FORMATS["long"].height
    for sc in sb["scenes"]:
        for p in sc["props"]:
            if p["prop_id"] == "arrow":
                continue
            box = [s.bounds() for s in b9_props.strokes(PropState(p["ref"], p["prop_id"], p["x"] * FORMATS["long"].width, p["y"] * H,
                                                                   p["scale"], 0.0), st.char_base_height("long"))]
            top, bottom = min(b[1] for b in box) / H, max(b[3] for b in box) / H
            assert bottom - top > 0.2 or p["prop_id"] in ("ruler", "arrow")
            lab = next((t for t in sc["texts"] if t["ref"] == ("lab" if p["ref"] == "p1" else "lab2")), None)
            if lab is None:
                continue
            drag = next((e for e in sc["animation_events"] if e.get("action") == "drag" and e.get("target") == lab["ref"]), None)
            final_y = drag["params"]["y"] if drag else lab["y"]  # an auto-drag writes the label aside, then moves it home
            assert final_y < top, (sc["scene_id"], p["prop_id"], lab, top)
