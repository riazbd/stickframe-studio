"""B4 storytelling fixes from the 2026-12-11 judge: the painted place follows the narration, negated features are not
painted, and on-screen text never repeats the spoken words that the captions already show."""
from tests.rule_storyboard import PROP_KEYWORDS, _ranked, build_rule_based, narration_action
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
    sb = build_rule_based(script, "B4", "short")["storyboard"]
    sb["scenes"][1]["texts"] = [{"ref": "t1", "text": "Lock turned by itself", "role": "headline", "x": 0.5, "y": 0.4},
                                {"ref": "t2", "text": "3:00 AM", "role": "number", "x": 0.5, "y": 0.45}]
    narration = {s["id"]: s["text"] for s in script["segments"]}
    out = builder.finish(sb, "B4", "short", "Basement door", "after midnight", narration=narration)["storyboard"]
    first, second = out["scenes"]
    texts0 = [t["text"] for t in first["texts"]]
    assert "Basement door" not in texts0
    assert [t["text"] for t in second["texts"]] == ["3:00 AM"]
    # without narration nothing changes
    keep = builder.finish(sb, "B4", "short", "Basement door", "after midnight")["storyboard"]
    assert "Basement door" in [t["text"] for t in keep["scenes"][0]["texts"]]


def test_opening_without_titles_has_no_scrim():
    scene = {"narration_segment_ids": ["s1"], "opening": {"template": "b4-portrait-poster-v1"},
             "texts": [{"ref": "open_setup", "text": "Never open the basement door", "role": "setup"}]}
    builder.drop_spoken_texts(scene, {"s1": "Never open the basement door after midnight."})
    assert scene["texts"] == [] and "opening" not in scene


def test_model_slips_no_longer_throw_away_the_ai_storyboard():
    """Live failures on 11 Dec: each of these sent a video to the plainer rule-based storyboard."""
    from backend.storyboard.builder import finish, nearest_transition, sanitize, spread_segments
    from tests.rule_storyboard import build_rule_based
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
    from backend.storyboard.builder import BEAT_POSES, finish
    from tests.rule_storyboard import build_rule_based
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
    from backend.storyboard.builder import finish
    from tests.rule_storyboard import build_rule_based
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


def test_a_place_holding_most_scenes_shares_them_with_next_door():
    # live 2026-12-11: a B1 short spent 7 of 9 scenes at one office entrance, the other two on title cards
    from backend.storyboard.builder import vary_places
    lines = ["You walk into work.", "Everyone is staring.", "You check your shirt.", "Nothing is wrong.",
             "It's the spotlight effect.", "You think people notice more than they do.", "They mostly don't.",
             "Title", "Follow for more."]
    script = {"segments": [{"id": f"s{i}", "text": t} for i, t in enumerate(lines)]}
    bg = lambda i: ({"template": "blank", "location": "title"} if i in (7, 8) else {"template": "office", "location": "office entrance"})
    data = {"scenes": [{"scene_id": f"scene_{i}", "narration_segment_ids": [f"s{i}"], "background": bg(i)} for i in range(9)]}
    out, notes = vary_places(data, script, "B1")
    places = [sc["background"]["location"] for sc in out["scenes"]]
    assert len(set(places[:7])) >= 2 and places[0] == "office entrance", places
    assert places[7:] == ["title", "title"]
    assert vary_places(out, script, "B1")[1] == []


# live 2026-12-12, rejected 3.45: "imagery fails to depict the pillow tag, the eyes or the window reflection"
PILLOW = {"title": "The Pillow Tag Rule", "hook": "Midnight. The pillow tag sticks out. Do not tuck it.", "language": "en",
          "segments": [{"id": "seg_001", "text": "Midnight. The pillow tag sticks out. Do not tuck it.", "beat": "hook"}, {"id": "seg_002", "text": "You lie frozen, streetlight slicing across the pillow seam.", "beat": "setup"}, {"id": "seg_003", "text": "A loose coral tag trembles, begging your fingertips to move.", "beat": "build"}, {"id": "seg_004", "text": "You hover, glove brushing fabric, breath held tight.", "beat": "build"}, {"id": "seg_005", "text": "The tag snaps inward with a wet, silent suction.", "beat": "turn"}, {"id": "seg_006", "text": "The pillow surface ripples like living, breathing skin.", "beat": "build"}, {"id": "seg_007", "text": "A second pair of eyes opens in the fabric.", "beat": "turn"}, {"id": "seg_008", "text": "Your dark window reflection shows two heads sharing one pillow.", "beat": "payoff"}, {"id": "seg_009", "text": "The pillow exhales your rhythm, then inhales when you don't.", "beat": "payoff"}, {"id": "seg_010", "text": "Follow for the next survival rule.", "beat": "cta"}]}


def _pillow_board():
    from backend.storyboard.builder import finish
    from tests.rule_storyboard import build_rule_based
    narr = {s["id"]: s["text"] for s in PILLOW["segments"]}
    return finish(build_rule_based(PILLOW, "B4", "short")["storyboard"], "B4", "short", PILLOW["hook"], "", narration=narr)["storyboard"]


def test_a_lead_lying_in_bed_is_drawn_on_a_bed():
    sb = _pillow_board()
    lying = [sc for sc in sb["scenes"] if sc["characters"][0]["pose"] == "lying"]
    assert len(lying) >= 7  # "You lie frozen" in line 2; nobody gets up after that
    for sc in lying:
        lead = sc["characters"][0]
        beds = [p for p in sc["props"] if p["prop_id"] == "bed"]
        assert beds and abs(beds[0]["x"] - lead["x"]) < 0.05 and lead["y"] < 0.70
        # a step, a turn or a full-body pose would stand the figure up off the bed
        assert all(e["action"] in ("expression", "tremble", "nod", "shake_head", "talk")
                   for e in sc["animation_events"] if e["target"] == lead["ref"])
    eyes = [p for sc in lying for p in sc["props"] if p["prop_id"] == "eye"]
    assert eyes and all(p["y"] is not None and p["y"] < 0.70 for p in eyes)  # in the blanket, not on the floor


def test_a_story_in_bed_changes_view_not_room():
    sb = _pillow_board()
    assert {sc["background"]["template"] for sc in sb["scenes"]} == {"bedroom"}
    assert len({sc["background"].get("location") or "" for sc in sb["scenes"]}) >= 3


def test_close_shots_keep_a_lying_face_in_frame():
    from backend.styles.cartoon.staging import head_x
    for sc in _pillow_board()["scenes"]:
        lead = sc["characters"][0]
        if lead["pose"] != "lying":
            continue
        hx = head_x(lead, "short")
        for sh in sc["shots"]:
            if sh["label"] == "insert":
                continue
            z = sh["zoom"]; cx = min(max(sh["focus_x"], 0.5 / z), 1 - 0.5 / z)
            assert 0.1 <= 0.5 + (hx - cx) * z <= 0.9, (sc["scene_id"], sh)


def test_narration_verbs_match_whole_words():
    from tests.rule_storyboard import build_rule_based
    doc = {"title": "t", "hook": "h", "language": "en", "segments": [
        {"id": "s1", "text": "A white-headed figure waits in the showers.", "beat": "hook"},
        {"id": "s2", "text": "Nothing moves.", "beat": "setup"}]}
    sb = build_rule_based(doc, "B4", "short")["storyboard"]
    assert sb["scenes"][0]["main_action"] not in ("walk_to", "point")


def test_the_room_shakes_when_the_voice_says_so():
    """'The room shudders', 'glass shatters', 'the bulb flickers' got a still picture (judge: no visual for the
    room shuddering). Each now gets its beat; a head shake is not an earthquake."""
    script = {"title": "t", "hook": "Never answer the third knock.", "segments": [
        {"id": "s1", "text": "At midnight the whole room shudders and the bulb flickers."},
        {"id": "s2", "text": "Then the mirror shatters behind you."},
        {"id": "s3", "text": "Your friend just shakes her head and walks to the door."}]}
    sb = build_rule_based(script, "B4", "short")["storyboard"]
    narr = {s["id"]: s["text"] for s in script["segments"]}
    out = builder.finish(sb, "B4", "short", "", "", narration=narr)["storyboard"]
    by = {i: sc for sc in out["scenes"] for i in sc["narration_segment_ids"]}
    acts = lambda sid: [e["action"] for e in by[sid]["animation_events"]]
    assert "camera_shake" in acts("s1")
    if by["s1"].get("lights"):
        assert "light_flicker" in acts("s1")
    assert any(e["action"] == "fx" and e["params"].get("kind") == "impact" for e in by["s2"]["animation_events"])
    if by["s3"] is not by["s1"]:
        assert "camera_shake" not in acts("s3")


def test_a_scene_cuts_to_the_object_the_voice_is_about():
    from backend.styles.cartoon import camera_rules as cr
    # a window that is there from the start: one insert on it, then back
    sc = {"scene_id": "scene_002", "sequence": 2, "duration": 6.0, "camera": {"move": "static"},
          "characters": [{"ref": "hero", "x": 0.4, "pose": "stand"}],
          "props": [{"ref": "p1", "prop_id": "window", "x": 0.7, "y": 0.4, "visible": True}],
          "animation_events": []}
    shots = cr.plan_shots(sc, "short")["shots"]
    ins = [s for s in shots if s["label"] == "insert"]
    assert len(ins) == 1 and 0.1 <= cr._screen_x(0.7, ins[0]["focus_x"], ins[0]["zoom"]) <= 0.9
    assert shots[0]["label"] != "insert" and shots[-1]["label"] != "insert"
    starts = [s["start"] for s in shots] + [6.0]
    assert all(b - a >= 0.79 for a, b in zip(starts, starts[1:]))
    # a threat revealed at 1.4 s: the insert starts as it appears
    sc = {"scene_id": "scene_003", "sequence": 3, "duration": 5.0, "camera": {"move": "static"},
          "characters": [{"ref": "hero", "x": 0.4, "pose": "stand"}],
          "props": [{"ref": "p1", "prop_id": "eye", "x": 0.84, "visible": False}],
          "animation_events": [{"id": "e2", "action": "prop_reveal", "target": "p1", "start": 1.4, "duration": 0.4}]}
    shots = cr.plan_shots(sc, "short")["shots"]
    ins = [s for s in shots if s["label"] == "insert"]
    assert len(ins) == 1 and 1.0 <= ins[0]["start"] <= 1.45
    # nothing to show: no insert, and the bed a lead lies on is not an insert either
    sc["props"] = [{"ref": "b", "prop_id": "bed", "x": 0.5, "visible": True}]
    sc["animation_events"] = []
    assert not [s for s in cr.plan_shots(sc, "short")["shots"] if s["label"] == "insert"]


def test_a_window_hangs_on_the_wall_and_an_insert_never_halves_a_face():
    from backend.styles.cartoon import camera_rules as cr
    scenes = [{"props": [{"ref": "p1", "prop_id": "window", "x": 0.66}, {"ref": "p2", "prop_id": "mirror", "x": 0.3}]}]
    assert builder.hang_wall_props(scenes, 0.70) == 1
    assert scenes[0]["props"][0]["y"] < 0.5 and scenes[0]["props"][1].get("y") is None
    shot = {"start": 0, "focus_x": 0.72, "focus_y": 0.4, "zoom": 1.7, "label": "insert"}
    out = cr.no_half_face(dict(shot), 0.4)
    lo, hi = (cr._screen_x(0.4 + d, out["focus_x"], out["zoom"]) for d in (-cr.BODY_HALF, cr.BODY_HALF))
    assert lo >= cr.EDGE_PAD - 0.01 or hi <= 0.01
    assert 0.12 <= cr._screen_x(0.72, out["focus_x"], out["zoom"]) <= 0.89 and out["zoom"] >= 1.3


def test_a_line_that_says_do_not_run_does_not_draw_a_sprint():
    assert narration_action("back away slowly and do not run") == "step_back"
    assert narration_action("do not look at the glass") == "turn"
    assert narration_action("never run. freeze where you are") == "freeze"
    assert narration_action("she runs to the door") == "run_to"


def test_a_horror_lead_looks_worried_and_changes_pose():
    st = get_style("B4")
    script = {"title": "t", "hook": "h", "segments": [
        {"id": "s1", "text": "Rule one: keep the lamp on all night."},
        {"id": "s2", "text": "Rule two: if you hear a knock, stay quiet."},
        {"id": "s3", "text": "Rule three: if you feel afraid, do not scream."}]}
    sb = build_rule_based(script, "B4", "short")["storyboard"]
    out = builder.finish(sb, "B4", "short", "", "", narration={s["id"]: s["text"] for s in script["segments"]})["storyboard"]
    leads = [sc["characters"][0] for sc in out["scenes"]]
    assert all(c["expression"] in ("worried", "afraid") for c in leads)
    assert leads[-1]["expression"] == "afraid"
    poses = [c["pose"] for c in leads]
    assert all(a != b for a, b in zip(poses, poses[1:])) and not {"talk", "point"} & set(poses)


def test_an_insert_keeps_a_lying_face_and_stage_words_draw_nothing():
    from backend.styles.cartoon import camera_rules as cr
    assert "ruler" not in _ranked("fingers inches away", PROP_KEYWORDS)
    assert "phone" not in _ranked("text overlay: follow for more", PROP_KEYWORDS)
    g = cr.GEOMETRY["short"]
    shot = {"start": 0, "focus_x": 0.85, "focus_y": 0.6, "zoom": 1.7, "label": "insert"}
    out = cr.keep_head_clear(dict(shot), 0.68, g, 0.2, lying=True)
    assert cr.HEAD_X_MARGIN - 0.01 <= cr._screen_x(0.2, out["focus_x"], out["zoom"]) <= 1 - cr.HEAD_X_MARGIN + 0.01


def test_every_b4_cut_changes_shot_size():
    """Judge: "near-identical framing". A cut inside a scene moves the camera by at least a quarter in scale, and no
    shot is a half-second sliver left over from the 3 s cap."""
    from backend.storyboard import builder
    from backend.styles.cartoon.camera_rules import MIN_SCALE_STEP
    from tests.scripts import SCRIPTS

    weak = total = 0
    for script in SCRIPTS.values():
        sb = build_rule_based(script, "B4", "short")["storyboard"]
        out = builder.finish(sb, "B4", "short", "", "", narration={s["id"]: s["text"] for s in script["segments"]})["storyboard"]
        for sc in out["scenes"]:
            sh = sc["shots"]
            ends = [s["start"] for s in sh[1:]] + [sc["duration"]]
            assert all(e - s["start"] >= 0.75 for s, e in zip(sh, ends)), (sc["scene_id"], sh)
            for a, b in zip(sh, sh[1:]):
                total += 1
                r = max(a["zoom"], b["zoom"]) / min(a["zoom"], b["zoom"])
                weak += r < MIN_SCALE_STEP
    assert total > 50 and weak / total < 0.12, (weak, total)
