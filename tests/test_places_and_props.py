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
    assert "empty pavement in front" in condense(kit().prompt("street", "quiet street", "night", "", True))
    assert "open clear ground" in condense(kit().prompt("park", "a city park", "day", "", True))
    assert len(condense(kit().prompt("street", "quiet street", "night", "tense", True)).split()) < 74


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


def test_new_props_draw_and_named_props_are_shown():
    from backend.assets.prop_geometry import PROPS
    from backend.storyboard.builder import NAMED_PROPS, named_props, show_named_props
    for pid in ("balloon", "seesaw", "dumbbell", "popcorn", "document", "bricks", "presentation_board", "cake", "dog"):
        pd = PROPS[pid]
        prims = pd.draw(dict(pd.defaults))
        assert prims, pid
    assert len(PROPS["balloon"].draw({"pop": 1})) > 3
    assert all(pid in PROPS for pid in NAMED_PROPS.values())
    assert named_props("We blew up a balloon on the seesaw") == ["balloon", "seesaw"]
    assert named_props("Do not bring your laptop") == []
    assert named_props("The key to saving is to book early") == []
    scenes = [{"scene_id": "s1", "narration_segment_ids": ["a"],
               "characters": [{"ref": "hero", "x": 0.4, "visible": True, "pose": "stand"}],
               "props": []}]
    notes = show_named_props(scenes, {"a": "She spilled coffee on her resume, then grabbed a balloon."}, 0.8)
    ids = [q["prop_id"] for q in scenes[0]["props"]]
    assert ids[:2] == ["cup", "document"] and notes
    doc = next(q for q in scenes[0]["props"] if q["prop_id"] == "document")
    assert doc["state"] == {"stain": 1}
    held = [q for q in scenes[0]["props"] if q.get("held_by")]
    assert len(held) == 1 and held[0]["held_by"] == "hero.f"
    free = [q for q in scenes[0]["props"] if not q.get("held_by")]
    assert all(0.1 <= abs(q["x"] - 0.4) <= 0.3 and 0.15 <= q["x"] <= 0.85 for q in free)  # beside her, in frame
    assert scenes[0]["characters"][0]["pose"] == "hold"


def test_busy_hands_and_loose_props():
    from backend.storyboard.builder import hand_loose_props, show_named_props
    thinker = [{"scene_id": "s1", "narration_segment_ids": ["a"],
                "characters": [{"ref": "hero", "x": 0.4, "visible": True, "pose": "think"}], "props": []}]
    show_named_props(thinker, {"a": "The movie had popcorn."}, 0.8)
    pop = thinker[0]["props"][0]
    assert not pop.get("held_by") and pop["scale"] <= 0.8  # never over a face at the chin
    loose = [{"scene_id": "s1", "characters": [{"ref": "hero", "x": 0.4, "visible": True, "pose": "stand"}],
              "props": [{"ref": "t", "prop_id": "ticket", "x": 0.9, "scale": 1.3}],
              "animation_events": []}]
    hand_loose_props(loose)
    t = loose[0]["props"][0]
    assert t["held_by"] == "hero.f" and t["scale"] <= 1.15
    picked = [{"scene_id": "s1", "characters": [{"ref": "hero", "x": 0.4, "visible": True, "pose": "stand"}],
               "props": [{"ref": "t", "prop_id": "ticket", "x": 0.9, "scale": 1.3}],
               "animation_events": [{"target": "hero", "action": "pick_up", "params": {"prop": "t"}}]}]
    hand_loose_props(picked)
    assert not picked[0]["props"][0].get("held_by")


def test_no_clones_and_no_empty_pictures():
    from backend.storyboard.builder import no_clones, people_in_every_scene
    sc = [{"scene_id": "s1", "characters": [{"ref": "a", "character_id": "juno"}, {"ref": "b", "character_id": "stranger"},
                                            {"ref": "c", "character_id": "stranger"}]},
          {"scene_id": "s2", "characters": []}, {"scene_id": "s3", "characters": []}]
    no_clones(sc, tense=False)
    ids = [c["character_id"] for c in sc[0]["characters"]]
    assert len(set(ids)) == 3 and "stranger" not in ids
    people_in_every_scene(sc, tense=False)
    assert [c["character_id"] for c in sc[1]["characters"]] == ["juno"] and sc[2]["characters"]
    thr = [{"scene_id": "s1", "characters": [{"ref": "a", "character_id": "rowan"}, {"ref": "b", "character_id": "stranger"}]},
           {"scene_id": "s2", "characters": []}, {"scene_id": "s3", "characters": []}]
    no_clones(thr, tense=True)
    assert thr[0]["characters"][1]["character_id"] == "stranger"
    people_in_every_scene(thr, tense=True)
    assert not thr[1]["characters"] and thr[2]["characters"]  # one empty beat in a thriller, never two


def test_close_ups_keep_faces_below_on_screen_text():
    from backend.styles.cartoon.camera_rules import GEOMETRY, _head_of, _screen_y, plan_shots
    sc = {"sequence": 3, "duration": 2.5, "characters": [{"ref": "a", "character_id": "juno", "x": 0.5}],
          "texts": [{"ref": "t", "text": "Q3 Targets", "y": 0.34}], "props": [], "animation_events": []}
    plan_shots(sc, "short")
    shot = sc["shots"][0]
    hy = _head_of(sc["characters"][0], GEOMETRY["short"])[1]
    assert _screen_y(hy, shot["focus_y"], shot["zoom"]) >= 0.34 + 0.1


def test_no_tiny_text():
    from backend.styles.cartoon import typography
    assert typography.ROLE["label"][1] >= typography.MIN_SIZE[True] and typography.MIN_SIZE[True] >= 56


def test_sanitize_reads_other_narration_keys_and_camera_moves():
    from backend.storyboard.builder import sanitize
    data = {"scenes": [{"segment_ids": ["seg_001", "seg_002"], "background": {"template": "room"},
                        "camera": {"move": "zoom-in"}},
                       {"narration_segments": [{"id": "seg_003"}], "background": {"template": "room"},
                        "camera": {"move": "orbit"}}]}
    clean, notes = sanitize(data, "CARTOON", "long")
    assert clean["scenes"][0]["narration_segment_ids"] == ["seg_001", "seg_002"]
    assert clean["scenes"][1]["narration_segment_ids"] == ["seg_003"]
    assert clean["scenes"][0]["camera"]["move"] == "push_in" and clean["scenes"][1]["camera"]["move"] == "static"


def test_only_numbers_and_the_title_stay_as_words_on_the_picture():
    from backend.storyboard.builder import keep_figure_texts
    sc = {"texts": [{"ref": "t1", "text": "Whisper"}, {"ref": "t2", "text": "3 AM"}, {"ref": "open_setup", "text": "Never answer"},
                    {"ref": "t3", "text": "$40 a month"}, {"ref": "t4", "text": "Flex"}]}
    assert keep_figure_texts(sc) == ["Whisper", "Flex"]
    assert [t["ref"] for t in sc["texts"]] == ["t2", "open_setup", "t3"]


def test_the_named_balloon_takes_the_hand_from_an_unnamed_ball():
    from backend.storyboard.builder import show_named_props
    scenes = [{"scene_id": "s1", "narration_segment_ids": ["a"],
               "characters": [{"ref": "hero", "x": 0.4, "visible": True, "pose": "hold"}],
               "props": [{"ref": "p1", "prop_id": "ball", "x": 0.4, "held_by": "hero.f"}]}]
    show_named_props(scenes, {"a": "Inflation is like adding sand to a balloon."}, 0.8)
    held = [q["prop_id"] for q in scenes[0]["props"] if q.get("held_by") == "hero.f"]
    assert held == ["balloon"]


def test_loose_props_are_held_or_left_out_and_one_prop_is_not_in_every_scene():
    from backend.storyboard.builder import cap_repeated_props, fitting_poses, hand_loose_props, no_litter
    def scene(i, props, evs=()):
        return {"scene_id": f"s{i}", "narration_segment_ids": [f"n{i}"],
                "characters": [{"ref": "a", "character_id": "rowan", "pose": "talk", "x": 0.4}],
                "props": props, "animation_events": list(evs)}
    scenes = [scene(i, [{"ref": "p1", "prop_id": "sign", "x": 0.7}]) for i in range(6)]
    cap_repeated_props(scenes, {f"n{i}": "Time is money." for i in range(6)})
    assert sum(1 for sc in scenes if sc["props"]) == 3
    # "hold the calculator": a light-up event on it doesn't keep it on the pavement
    sc = scene(0, [{"ref": "p1", "prop_id": "calculator", "x": 0.5}],
               [{"action": "hold", "target": "a", "params": {"target_ref": "p1"}}, {"action": "prop_state", "target": "p1"},
                {"action": "point", "target": "a", "params": {"target_ref": "p1"}}])
    hand_loose_props([sc])
    assert sc["props"][0]["held_by"] == "a.f"
    assert [e["action"] for e in sc["animation_events"]] == ["hold", "prop_state", "look"]
    # a cup nobody can hold is not left on the floor
    sc = scene(1, [{"ref": "p1", "prop_id": "phone", "held_by": "a.f"}, {"ref": "p2", "prop_id": "cup", "x": 0.7}])
    sc["characters"][0]["pose"] = "hold"
    no_litter([sc])
    assert [q["prop_id"] for q in sc["props"]] == ["phone"]
    # no pointing or waving at empty air
    bare = scene(2, [])
    assert fitting_poses(bare, bare["characters"][0], ["point", "wave", "talk"]) == ["talk"]


def test_a_thing_named_after_a_place_is_not_that_place():
    """Doom-Pile Detour 2026-12-13: "The library book from March" moved a closet story to a classroom."""
    assert narration_place("Forgotten headphones. A single sock. The library book from March.", T) is None
    assert narration_place("You grab your office badge and run.", T) is None
    assert narration_place("You walk into the office.", T)[0] == "office"


def test_a_phone_slid_along_the_floor_goes_in_her_hand():
    from backend.storyboard.builder import no_litter
    sc = {"scene_id": "s15", "characters": [{"ref": "a", "character_id": "juno", "pose": "point", "x": 0.4}],
          "props": [{"ref": "p1", "prop_id": "phone", "x": 0.64}],
          "animation_events": [{"target": "a", "action": "reach"}, {"target": "p1", "action": "prop_move"},
                               {"target": "a", "action": "look"}]}
    no_litter([sc], 0.8)
    q = sc["props"][0]
    assert q["held_by"] == "a.f" and sc["characters"][0]["pose"] == "hold"
    assert not any(e["action"] == "prop_move" for e in sc["animation_events"])


def test_a_kicked_ball_stays_on_the_floor():
    from backend.storyboard.builder import no_litter
    sc = {"scene_id": "s1", "characters": [{"ref": "a", "character_id": "juno", "pose": "stand", "x": 0.4}],
          "props": [{"ref": "p1", "prop_id": "ball", "x": 0.64}],
          "animation_events": [{"target": "a", "action": "kick", "params": {"target_ref": "p1"}},
                               {"target": "p1", "action": "prop_move"}]}
    no_litter([sc], 0.8)
    assert not sc["props"][0].get("held_by")


def test_an_elevator_panel_hangs_on_the_wall():
    from backend.storyboard.builder import hang_wall_props
    sc = {"props": [{"ref": "p1", "prop_id": "elevator_panel", "x": 0.6}]}
    hang_wall_props([sc], 0.8)
    q = sc["props"][0]
    assert q["y"] < 0.8 - 0.1 and q["layer"] == "background"


def _one(text, pose="sit", props=None, evs=None):
    sc = {"scene_id": "s1", "narration_segment_ids": ["n1"], "duration": 3.0,
          "characters": [{"ref": "a", "character_id": "juno", "pose": pose, "x": 0.5}],
          "props": props or [], "animation_events": evs or []}
    return sc, {"n1": text}


def test_tying_a_shoelace_is_down_on_one_knee_not_on_a_chair():
    from backend.storyboard.builder import act_out_lines
    sc, nar = _one("She pauses to tie the loose shoelace before stepping out.",
                   props=[{"ref": "seat_a", "prop_id": "chair", "x": 0.5}],
                   evs=[{"target": "a", "action": "sit"}, {"target": "a", "action": "nod"}])
    act_out_lines([sc], nar, {"crouch", "hold", "sit"})
    assert sc["characters"][0]["pose"] == "crouch"
    assert not sc["props"] and [e["action"] for e in sc["animation_events"]] == ["nod"]


def test_scrolling_puts_the_phone_in_her_hand():
    from backend.storyboard.builder import act_out_lines
    sc, nar = _one("She keeps scrolling while the kettle boils.", pose="point",
                   evs=[{"target": "a", "action": "point"}])
    act_out_lines([sc], nar, {"crouch", "hold"})
    assert sc["characters"][0]["pose"] == "hold"
    assert sc["props"][0]["prop_id"] == "phone" and sc["props"][0]["held_by"] == "a.f"
    assert [e["action"] for e in sc["animation_events"]] == ["look"]


def test_a_walk_is_left_alone_and_a_plain_line_changes_nothing():
    from backend.storyboard.builder import act_out_lines
    sc, nar = _one("She ties her shoes while running out.", pose="stand",
                   evs=[{"target": "a", "action": "run_to"}])
    act_out_lines([sc], nar, {"crouch", "hold"})
    assert sc["characters"][0]["pose"] == "stand"
    sc, nar = _one("She wonders where the morning went.", pose="think")
    act_out_lines([sc], nar, {"crouch", "hold"})
    assert sc["characters"][0]["pose"] == "think" and not sc["props"]


def test_toast_is_a_named_thing():
    from backend.storyboard.builder import named_props
    assert named_props("One shoe untied, toast clamped between teeth.") == ["toast"]


def test_a_verb_that_is_also_a_thing_does_not_bring_the_thing():
    from backend.storyboard.builder import named_props
    # Homework Short 2026-12-13: "Worksheet slides into the real folder" put a presentation board in the kitchen
    assert named_props("Worksheet slides into the real folder. Finally home.") == ["document"]
    assert named_props("She flips through the slides.") == ["presentation_board"]
    assert named_props("Clock in at nine. Map it out. Cup your hands.") == []
    assert named_props("The stove clock reads 7:58. Her coffee cup is cold.") == ["clock", "cup"]
    assert named_props("Zero worksheet.") == []
