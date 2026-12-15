"""Hard scenes the frame check must catch and repair: each one is a fault a real video showed (2026-12-12/13).
They run on every change, so a fixed fault cannot quietly come back."""
import pytest

from backend.rendering.frame_check import check, repair
from backend.styles.cartoon.staging import stage_sitting
from backend.styles.registry import get_style

W, H = 1080, 1920
LANE = {"feet_y": 0.8, "person_h": 0.3, "horizon": 0.45, "clear_left": 0.45, "clear_right": 0.9}


def _scene(chars, props, template="bedroom", floor=None, top=None, events=None):
    pnt = {}
    if floor:
        pnt["floor"] = floor
    if top:
        pnt["floor_top"] = top
    return {"scene_id": "s", "duration": 3.0, "background": {"template": template, "painting": pnt},
            "camera": {"move": "static"}, "characters": chars, "props": props, "texts": [],
            "animation_events": events or []}


def _sitter(**kw):
    c = {"ref": "a", "character_id": "juno", "x": 0.34, "facing": "right", "pose": "sit", "visible": True}
    c.update(kw)
    return c


def _codes(sc):
    return {i["code"] for i in check(sc, get_style("CARTOON"), "short", W, H)}


HARD = {
    # The Open Tab Trail: sat 0.3 back, the chair at the front line at full size
    "sitter_set_back": _scene([_sitter(depth=0.3)], [{"ref": "seat_a", "prop_id": "chair", "x": 0.3278}]),
    # fitted onto the painted open floor, the sitter moved and the chair stayed
    "sitter_moved_to_open_floor": _scene([_sitter()], [{"ref": "seat_a", "prop_id": "chair", "x": 0.3278}], floor=LANE),
    # a sitter with no chair at all
    "sitter_without_chair": _scene([_sitter()], []),
    # "the campfire chorus" lit a fire on a bedroom floor
    "campfire_in_bedroom": _scene([_sitter(pose="stand")], [{"ref": "named_campfire", "prop_id": "campfire", "x": 0.7}]),
    # Whispering into Bathroom Vent: a figure standing in the air
    "person_in_the_air": _scene([_sitter(pose="stand", y=0.3)], []),
    # a box drawn on the back wall
    "box_in_the_air": _scene([_sitter(pose="stand")], [{"ref": "b", "prop_id": "box", "x": 0.7, "y": 0.25}]),
    # a TV standing on the grass
    "tv_outdoors": _scene([_sitter(pose="stand")], [{"ref": "t", "prop_id": "tv", "x": 0.7}], template="field"),
    # The Three-Trip Departure: a walk to x 0.9 left her half out of the Short's frame
    "walked_off_the_side": dict(_scene([_sitter(pose="stand", x=0.5)], [], template="hallway",
                                       events=[{"id": "e1", "action": "walk_to", "target": "a", "start": 0.0,
                                                "duration": 1.5, "params": {"x": 0.9}}]),
                                shots=[{"start": 0.0, "focus_x": 0.711, "focus_y": 0.494, "zoom": 1.9, "label": "close"},
                                       {"start": 1.7, "focus_x": 0.5, "focus_y": 0.494, "zoom": 1.0, "label": "wide"}]),
    # an insert on the cat at the far side left a frame with nobody in it
    "insert_without_her": dict(_scene([_sitter(pose="stand", x=0.3)], [{"ref": "c", "prop_id": "cat", "x": 0.75}],
                                      template="hallway"),
                               shots=[{"start": 0.0, "focus_x": 0.75, "focus_y": 0.52, "zoom": 2.0, "label": "insert"}]),
    # Cursor Blink War (2026-12-15): an open laptop glowing on the floor in front of the sitter
    "laptop_on_the_floor": _scene([_sitter()], [{"ref": "seat_a", "prop_id": "chair", "x": 0.3278},
                                                {"ref": "lap", "prop_id": "laptop", "x": 0.45}]),
}

EXPECT = {"sitter_set_back": "off_the_seat", "sitter_moved_to_open_floor": None, "sitter_without_chair": "off_the_seat",
          "campfire_in_bedroom": "wrong_place", "person_in_the_air": "person_in_air", "box_in_the_air": "thing_in_air",
          "tv_outdoors": "wrong_place", "walked_off_the_side": "person_off_side", "insert_without_her": "person_off_side",
          "laptop_on_the_floor": "thing_on_floor"}


@pytest.mark.parametrize("name", sorted(HARD))
def test_a_hard_scene_is_caught_and_repaired(name):
    sc = HARD[name]
    if EXPECT[name]:
        assert EXPECT[name] in _codes(sc)
    fixed, made, left = repair(sc, get_style("CARTOON"), "short", W, H)
    assert left == [], left
    assert not _codes(fixed)


@pytest.mark.parametrize("depth", [0.0, 0.3, 0.6])
@pytest.mark.parametrize("floor", [None, LANE])
def test_staging_puts_the_chair_under_a_sitter_at_any_depth_and_floor(depth, floor):
    sc = _scene([_sitter(depth=depth, facing="left", x=0.6)], [], floor=floor)
    stage_sitting(sc, "short")
    assert "off_the_seat" not in _codes(sc)


def test_a_clean_scene_is_left_alone():
    sc = _scene([_sitter(pose="stand", x=0.5)], [{"ref": "p", "prop_id": "book", "x": 0.6, "held_by": "a.f"}])
    out, made, left = repair(sc, get_style("CARTOON"), "short", W, H)
    assert out is sc and made == [] and left == []


def test_a_film_of_one_pose_gets_varied_end_pictures():
    """The Doom-Pile Detour 2026-12-13: "identical poses across multiple frames". No end pose repeats in a row, none
    more than twice, and a happy lead never slumps or cowers."""
    from backend.rendering.frame_check import _look, _runtime, same_look, vary_film, LOW_GESTURES
    st = get_style("CARTOON")
    film = [dict(_scene([_sitter(pose="stand", x=0.5, expression="happy")], [{"ref": "b", "prop_id": "box", "x": 0.75}]),
                 scene_id=f"s{i}", duration=3.5) for i in range(8)]
    out, report = vary_film(film, st, "short", W, H)
    assert report and all(r["gesture"] for r in report)
    looks = [_look(_runtime(sc, st, "short", W, H), sc, W) for sc in out]
    assert not any(same_look(a, b) for a, b in zip(looks, looks[1:]))
    for i, lk in enumerate(looks):
        assert sum(same_look(lk, o) for o in looks) <= 2
    assert not {r["gesture"] for r in report} & LOW_GESTURES


def test_feet_on_the_screen_edge_and_words_on_the_head_are_caught_and_repaired():
    """Judge 2026-12-13/14: "floating in mid-air"; a close at 1.9x with a push left the soles on the bottom edge, and
    the close lifted the head into the words' line."""
    sc = _scene([_sitter(pose="stand", x=0.4)], [])
    sc.update(duration=4.0, camera={"move": "push_in", "intensity": 0.1},
              shots=[{"start": 0.0, "zoom": 1.32, "focus_x": 0.45, "focus_y": 0.48},
                     {"start": 1.6, "zoom": 1.9, "focus_x": 0.42, "focus_y": 0.494, "label": "close"}],
              texts=[{"ref": "t1", "text": "2:00", "role": "headline", "x": 0.5, "y": 0.3, "start": 0.2}])
    assert "feet_on_edge" in _codes(sc)
    fixed, made, left = repair(sc, get_style("CARTOON"), "short", W, H)
    assert left == [] and "shot_keeps_feet_and_words_clear" in made, (made, left)


def test_the_face_is_measured_on_the_side_the_person_faces():
    from backend.rendering.frame_check import _face_box, _overlap
    face = _face_box(300, 800, 60, 1.0)
    assert face[0] == 300 and face[2] > 300          # the face is on the side the person looks to
    assert _overlap(face, (290, 760, 420, 900)) > 0.9 and _overlap(face, (100, 760, 290, 900)) == 0


def test_hands_hold_one_thing_each_at_a_size_a_hand_can_hold():
    st = get_style("CARTOON")
    two = _scene([_sitter(pose="stand", x=0.5)], [{"ref": "cup", "prop_id": "cup", "x": 0.5, "held_by": "a.f"},
                                                   {"ref": "ph", "prop_id": "phone", "x": 0.5, "held_by": "a.f"}])
    assert "two_in_one_hand" in _codes(two)
    fixed, made, left = repair(two, st, "short", W, H)
    assert "held_in_the_other_hand" in made and not left
    assert {q["held_by"] for q in fixed["props"]} == {"a.f", "a.b"}
    big = _scene([_sitter(pose="stand", x=0.5)], [{"ref": "d", "prop_id": "door", "x": 0.5, "held_by": "a.f"}])
    assert "too_big_to_hold" in _codes(big)
    fixed, made, left = repair(big, st, "short", W, H)
    assert "held_thing_hand_sized" in made and "too_big_to_hold" not in {i["code"] for i in left}


def test_a_thing_in_a_hand_leaves_with_the_person():
    from backend.animation.scene_runtime import SceneRuntime
    sc = _scene([_sitter(pose="stand", x=0.5)], [{"ref": "cup", "prop_id": "cup", "x": 0.5, "held_by": "a.f"}],
                events=[{"id": "e", "action": "prop_hide", "target": "a", "start": 1.0, "duration": 0.5, "params": {}}])
    rt = SceneRuntime(sc, get_style("CARTOON"), "short", W, H, 24, 0.0)
    assert rt.frame(0.5).props[0].opacity == 1.0
    assert rt.frame(2.5).props[0].opacity < 0.05


def test_a_sitter_stays_on_the_seat_through_a_step_back_and_a_sit_event_needs_a_seat():
    """2026-12-14, "Stop Using Time Reminders for ADHD": an automatic step back slid a seated man off his chair,
    and a man who sat by an event, with no chair, was never checked."""
    from backend.animation.scene_runtime import _seated
    from backend.rendering.frame_check import _runtime
    sc = _scene([_sitter(x=0.4)], [{"ref": "seat_a", "prop_id": "chair", "x": 0.3962, "scale": 1.0, "layer": "main"}],
                events=[{"id": "e", "action": "step_back", "target": "a", "start": 2.0, "duration": 0.7, "params": {}}])
    stage_sitting(sc, "short")
    rt = _runtime(sc, get_style("CARTOON"), "short", W, H)
    xs = [rt.frame(t).characters[0].x for t in (0.5, 2.3, 2.9)]
    assert max(xs) - min(xs) < 2 and all(_seated(rt.chars["a"].poses.at(t)) for t in (0.5, 2.3, 2.9))
    assert "off_the_seat" not in _codes(sc)
    ev = _scene([_sitter(pose="talk", x=0.5)], [], events=[
        {"id": "s", "action": "sit", "target": "a", "start": 0.2, "duration": 0.5, "params": {}},
        {"id": "r", "action": "react", "target": "a", "start": 1.5, "duration": 0.6, "params": {}}])
    assert "off_the_seat" in _codes(ev)
    rt = _runtime(ev, get_style("CARTOON"), "short", W, H)
    assert _seated(rt.chars["a"].poses.at(1.7)) and _seated(rt.chars["a"].poses.at(2.9))


def test_a_long_video_shot_frames_the_feet_and_keeps_a_walker_in():
    """2026-12-14, "Stop Using Time Reminders for ADHD": 46 of 89 scenes put the feet on the screen's bottom edge
    (the Shorts rule never ran for a long video), and a close shot aimed at where a walk ends lost the walker."""
    st = get_style("CARTOON")
    def codes(sc):
        return {i["code"] for i in check(sc, st, "long", 1920, 1080)}
    feet = {"scene_id": "f", "duration": 4.0, "background": {"template": "street",
            "painting": {"floor": {"feet_y": 0.93, "person_h": 0.45, "horizon": 0.55}}}, "camera": {"move": "static"},
            "characters": [{"ref": "a", "character_id": "juno", "x": 0.5, "facing": "right", "pose": "stand"}],
            "props": [], "texts": [], "animation_events": [],
            "shots": [{"start": 0.0, "focus_x": 0.5, "focus_y": 0.553, "zoom": 1.32, "label": "medium"}]}
    assert "feet_on_edge" in codes(feet)
    fixed, made, left = repair(feet, st, "long", 1920, 1080)
    assert "shot_frames_the_feet" in made and "feet_on_edge" not in {i["code"] for i in left}
    walk = {"scene_id": "w", "duration": 4.5, "background": {"template": "street"}, "camera": {"move": "static"},
            "characters": [{"ref": "a", "character_id": "juno", "x": 0.3, "facing": "right", "pose": "stand"}],
            "props": [], "texts": [],
            "animation_events": [{"id": "w", "action": "walk_to", "target": "a", "start": 0.2, "duration": 3.5,
                                  "params": {"x": 0.7}}],
            "shots": [{"start": 0.0, "focus_x": 0.7, "focus_y": 0.5, "zoom": 1.9, "label": "close"}]}
    assert "person_off_side" in codes(walk)
    fixed, made, left = repair(walk, st, "long", 1920, 1080)
    assert "person_off_side" not in {i["code"] for i in left}


def test_a_long_video_moves_short_words_off_a_head_in_a_close_shot():
    """2026-12-14, "Stop Using Time Reminders for ADHD": a close shot lifted the man's head under the number "2"
    at the top middle; nothing moved it, because only Shorts had a rule for words over a head."""
    st = get_style("CARTOON")
    sc = {"scene_id": "n", "duration": 4.5, "background": {"template": "street"}, "camera": {"move": "static"},
          "characters": [{"ref": "a", "character_id": "rowan", "x": 0.5, "facing": "right", "pose": "stand"}],
          "props": [], "animation_events": [],
          "texts": [{"ref": "t1", "text": "2", "role": "number", "x": 0.5, "y": 0.14, "size": 1.0, "start": 0.3}],
          "shots": [{"start": 0.0, "focus_x": 0.5, "focus_y": 0.553, "zoom": 1.9, "label": "close"}]}
    assert "words_on_face" in {i["code"] for i in check(sc, st, "long", 1920, 1080)}
    fixed, made, left = repair(sc, st, "long", 1920, 1080)
    assert "words_moved_off_the_head" in made and "words_on_face" not in {i["code"] for i in left}
    assert fixed["texts"][0]["x"] in (0.78, 0.22) and fixed["texts"][0]["y"] == 0.14


def test_a_shot_frames_two_people_far_apart_and_an_insert_may_leave_them_out():
    """2026-12-14, long video: a medium shot aimed at one of two people stood the other at the picture's edge, and
    each person's quick fix undid the other's; the shots are now measured with both in them. An insert in the
    middle of a scene may leave people out (the scene's last picture may not)."""
    st = get_style("CARTOON")
    sc = {"scene_id": "p", "duration": 6.0, "background": {"template": "street"}, "camera": {"move": "static"},
          "characters": [{"ref": "a1", "character_id": "rowan", "x": 0.25, "facing": "right", "pose": "stand"},
                         {"ref": "a2", "character_id": "mara", "x": 0.75, "facing": "left", "pose": "stand"}],
          "props": [], "texts": [], "animation_events": [],
          "shots": [{"start": 0.0, "focus_x": 0.25, "focus_y": 0.553, "zoom": 1.32, "label": "medium"},
                    {"start": 3.0, "focus_x": 0.7, "focus_y": 0.6, "zoom": 2.0, "label": "insert"},
                    {"start": 4.5, "focus_x": 0.5, "focus_y": 0.5, "zoom": 1.0, "label": "wide"}]}
    issues = check(sc, st, "long", 1920, 1080)
    assert [i.get("shot") for i in issues if i["code"] == "person_off_side"] == [0]   # the insert is a thing's shot
    fixed, made, left = repair(sc, st, "long", 1920, 1080)
    assert "person_off_side" not in {i["code"] for i in left}
    assert fixed["shots"][1]["focus_x"] == 0.7      # the insert still shows its thing


def test_a_film_of_side_on_ends_turns_its_lead_to_the_camera():
    """Cursor Blink War 2026-12-15: "the same side profile across almost every frame"."""
    from backend.rendering.frame_check import _look, _runtime, vary_film, SIDE_RUN
    st = get_style("CARTOON")
    film = [dict(_scene([_sitter(pose="stand", x=0.5, facing="right")], []), scene_id=f"s{i}", duration=3.5) for i in range(6)]
    out, report = vary_film(film, st, "short", W, H)
    faces = [abs(_look(_runtime(sc, st, "short", W, H), sc, W)["facing"]) for sc in out]
    run = 0
    for f in faces:
        run = run + 1 if f > 0.5 else 0
        assert run <= SIDE_RUN, faces
