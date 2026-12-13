"""2026-12-12: figures stood on beds and tables (in the air) because every picture got the style's one feet line."""
from backend.animation.floor_fit import FEET_MAX, FIT_MAX, fit_scene, plan


def _scene(floor):
    return {"scene_id": "s1", "duration": 3.0,
            "background": {"template": "room", "painting": {"id": "p", "path": "x.png", "floor": floor}},
            "characters": [{"ref": "a", "character_id": "c", "x": 0.4}, {"ref": "b", "character_id": "c", "x": 0.6,
                                                                             "y": 0.6, "scale": 0.8}],
            "props": [{"ref": "box", "prop_id": "box", "x": 0.5, "y": 0.70}],
            "animation_events": [{"id": "e", "target": "a", "action": "walk_to", "start": 0, "duration": 1,
                                  "params": {"x": 0.7, "y": 0.70}}],
            "shots": [{"start": 0, "zoom": 1.3, "focus_y": 0.5}]}


def test_people_and_objects_move_onto_the_painted_floor():
    sc, p = fit_scene(_scene({"feet_y": 0.9, "person_h": 0.4, "horizon": 0.5}), 0.70, 0.46, 660 / 1920)
    assert p["ground"] == 0.9 and p["fit"] == 1.05
    assert sc["props"][0]["y"] == 0.9 and sc["animation_events"][0]["params"]["y"] == 0.9
    b = sc["characters"][1]
    assert 0.5 < b["y"] < 0.9 and b["scale"] < sc["characters"][0]["scale"]  # further back stays further back
    assert sc["shots"][0]["focus_y"] == 0.7


def test_a_wild_reading_is_clamped_and_none_changes_nothing():
    p = plan({"feet_y": 0.99, "person_h": 0.95, "horizon": 0.9}, 0.82, 0.46, 480 / 1080)
    assert p["ground"] == FEET_MAX and p["fit"] <= FIT_MAX and p["horizon"] <= p["ground"] - 0.18
    assert plan({"feet_y": 0.3, "person_h": 0.4}, 0.82, 0.46, 0.44)["ground"] >= 0.76  # never far above the style's
    s = _scene(None)
    assert fit_scene(s, 0.7, 0.46, 0.34) == (s, None)


def test_runtime_uses_the_fitted_floor():
    from backend.animation.scene_runtime import SceneRuntime
    from backend.styles.registry import get_style
    st = get_style("CARTOON")
    sc = _scene({"feet_y": 0.88, "person_h": 0.36, "horizon": 0.5})
    sc.update(visual_style="CARTOON", texts=[], lights=[])
    rt = SceneRuntime(sc, st, "short", 1080, 1920)
    assert rt.ground == 0.88 and rt.floor and rt.scene["props"][0]["y"] == 0.88


def test_floors_are_read_once_per_picture_and_shape(monkeypatch, tmp_path):
    from backend.painting import service, picture_check
    from backend.database.db import session_scope
    from backend.database.models import Asset
    from backend.core.paths import project_dir
    from PIL import Image
    pid = "prj_floor"
    d = project_dir(pid) / "paintings"
    d.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64), "gray").save(d / "a.png")
    from backend.core.paths import rel_to_root
    from backend.core.ids import new_id
    aid = new_id("pnt")
    with session_scope() as s:
        s.add(Asset(id=aid, project_id=pid, kind="painting", name="a.png", path=rel_to_root(d / "a.png"), sha256="0",
                    origin="generated-image", meta={"key": "room@day", "template": "room", "active": True}))
    calls = []
    monkeypatch.setattr(picture_check, "floor", lambda img: calls.append(img.size) or
                        {"feet_y": 0.9, "person_h": 0.4, "horizon": 0.5, "clear_left": 0.2, "clear_right": 0.8, "model": "m"})
    assert service.measure_floors(pid, "short") == 1 and calls == [(540, 960)]
    assert service.measure_floors(pid, "short") == 0
    out = service.attach(pid, [{"background": {"template": "room", "time_of_day": "day"}}], "CARTOON", "short")
    assert out[0]["background"]["painting"]["floor"]["feet_y"] == 0.9


def test_people_stay_on_the_open_floor_the_reading_found():
    # owner's screenshots 2026-12-13: a man stood on a painted shelf and on the checkout counter
    from backend.animation.floor_fit import BODY_HALF, clear_lane
    floor = {"feet_y": 0.72, "person_h": 0.5, "horizon": 0.45, "clear_left": 0.35, "clear_right": 0.85}
    sc = {"background": {"painting": {"floor": floor}},
          "characters": [{"ref": "a", "x": 0.2, "scale": 1.0}, {"ref": "b", "x": 0.45, "scale": 1.0},
                         {"ref": "car", "x": 0.1, "in_vehicle": "c"}],
          "props": [{"ref": "box", "prop_id": "box", "x": 0.05}, {"ref": "cup", "prop_id": "cup", "x": 0.05, "held_by": "a.f"}],
          "animation_events": [{"action": "walk_to", "target": "b", "params": {"x": 0.97}}],
          "shots": [{"start": 0, "focus_x": 0.22, "zoom": 1.6}], "camera": {"focus_x": 0.5}}
    out, p = fit_scene(sc, 0.70, 0.45, 0.5)
    xs = {c["ref"]: c["x"] for c in out["characters"]}
    assert 0.35 + BODY_HALF - 1e-6 <= xs["a"] < xs["b"] <= 0.85 - BODY_HALF + 1e-6 and xs["b"] - xs["a"] >= 0.14 - 1e-6
    assert xs["car"] == 0.1 and out["props"][1]["x"] == 0.05 and out["props"][0]["x"] >= 0.35
    assert out["animation_events"][0]["params"]["x"] <= 0.85 - BODY_HALF + 1e-6
    assert abs(out["shots"][0]["focus_x"] - (0.22 + xs["a"] - 0.2)) < 1e-3
    assert clear_lane({"clear_left": 0.0, "clear_right": 1.0}) is None and clear_lane({"clear_left": 0.4, "clear_right": 0.5}) is None


# the aisle of "The Supermarket Floor Rule" as floor_mask reads it: a counter's base at 0.65 across the middle
AISLE = [0.559, 0.559, 0.559, 0.662, 0.681, 0.681, 0.644, 0.644, 0.641, 0.641, 0.647] + [0.65] * 16 + \
        [0.534, 0.534, 0.0, 0.0, 0.0, 0.659, 0.662, 0.678, 0.694]


def test_people_set_back_in_the_room_step_in_front_of_painted_furniture():
    # owner's screenshots 2026-12-13: depth 0.4 put the man's feet at 0.642, above the counter's base - he stood on it
    from backend.animation.floor_fit import MARGIN, _depth_k
    sc = {"background": {"painting": {"floor_top": AISLE}},
          "characters": [{"ref": "a", "x": 0.5, "depth": 0.4, "scale": 1.0}, {"ref": "b", "x": 0.85, "scale": 1.0},
                         {"ref": "s", "x": 0.3, "y": 0.6, "scale": 1.0}],
          "animation_events": [{"action": "walk_to", "target": "a", "params": {"x": 0.4, "depth": 0.6}}]}
    out, p = fit_scene(sc, 0.70, 0.46, 0.5)
    assert p is None  # no vision reading: the style's feet line stays
    a, b, s = out["characters"]
    assert 0.46 + 0.24 * _depth_k(a["depth"]) >= 0.65 + MARGIN - 1e-3 and a["depth"] > 0.1 and a["x"] == 0.5
    assert b == {"ref": "b", "x": 0.85, "scale": 1.0} and s["y"] == 0.6  # already in front; set on something on purpose
    prm = out["animation_events"][0]["params"]
    assert 0.46 + 0.24 * _depth_k(prm["depth"]) >= 0.65 + MARGIN - 1e-3


def test_a_person_too_far_behind_furniture_moves_sideways_to_open_floor():
    from backend.animation.floor_fit import BODY_HALF, _need
    top = [0.2] * 12 + [0.9] * 12 + [0.2] * 12  # a big counter in front, across the middle third
    sc = {"background": {"painting": {"floor_top": top}},
          "characters": [{"ref": "a", "x": 0.5, "scale": 1.0}], "props": [{"ref": "cart", "prop_id": "cart", "x": 0.55}],
          "shots": [{"start": 0, "focus_x": 0.5}]}
    out, _ = fit_scene(sc, 0.70, 0.46, 0.5)
    x = out["characters"][0]["x"]
    assert _need(top, x, BODY_HALF) <= 0.70 and abs(x - 0.5) < 0.3
    assert _need(top, out["props"][0]["x"], 0.04) <= 0.70
    assert abs(out["shots"][0]["focus_x"] - x) < 1e-6


def test_a_bad_floor_profile_is_ignored():
    sc = {"background": {"painting": {"floor_top": [2.0] * 36}}, "characters": [{"ref": "a", "x": 0.5}]}
    assert fit_scene(sc, 0.70, 0.46, 0.5)[0] is sc


def test_landmarks_a_scene_names_go_into_the_painting():
    from backend.painting.scene_fit import landmark_words
    sc = [{"summary": "The heavy metal door of the silo rattles", "background": {"location": "the dark farmyard"}},
          {"summary": "The cabin plunges into darkness as well", "background": {"location": "a road"}},
          {"summary": "He waits at the bus stop", "background": {"location": "a bus stop"}}]
    assert landmark_words(sc) == ["silo"]


def _short_two(lane=None, back=None, close=False):
    floor = {"feet_y": 0.72, "person_h": 0.34, "horizon": 0.46}
    if lane:
        floor.update(clear_left=lane[0], clear_right=lane[1])
    sc = {"scene_id": "s", "duration": 4.0,
          "background": {"template": "room", "painting": {"id": "p", "path": "x.png", "floor": floor}},
          "characters": [{"ref": "ada", "character_id": "ada", "x": 0.3, "pose": "lean_in"},
                         {"ref": "rowan", "character_id": "rowan", "x": 0.65, "pose": "stand"}],
          "props": [], "animation_events": [{"id": "e", "target": "ada", "action": "embrace" if close else "talk",
                                             "start": 0, "duration": 1}],
          "shots": [{"start": 0, "zoom": 2.0, "focus_x": 0.3, "focus_y": 0.4}]}
    if back is not None:
        sc["characters"].append({"ref": "extra", "character_id": "crowd_1", "x": back, "depth": 0.62})
    return sc


def test_a_short_keeps_people_a_body_apart_even_in_a_narrow_open_floor():
    """"Why Free Water Costs $20", 2026-12-13: the open floor read 0.3 to 0.6 wide, both people were pulled into it
    0.14 apart, and in the narrow Short frame the barista was drawn inside the customer (judge 4.42)."""
    from backend.animation.floor_fit import people_gap
    aspect = 1080 / 1920
    gap = people_gap(660 / 1920, 1.0, aspect)
    assert gap > 0.2
    out, _ = fit_scene(_short_two(lane=(0.3, 0.6)), 0.70, 0.46, 660 / 1920, aspect)
    xs = sorted(float(c["x"]) for c in out["characters"])
    assert xs[1] - xs[0] >= gap * 0.98
    assert all(0.09 <= x <= 0.91 for x in xs)
    # the close-up on the moved person follows her
    ada = next(c for c in out["characters"] if c["ref"] == "ada")
    assert abs(out["shots"][0]["focus_x"] - float(ada["x"])) < 0.02


def test_a_person_further_back_never_stands_over_someone_in_front():
    """Same Short, "how rare it is": an extra set back at the lead's x was drawn smaller and higher, on her head."""
    aspect = 1080 / 1920
    out, _ = fit_scene(_short_two(back=0.32), 0.70, 0.46, 660 / 1920, aspect)
    from backend.animation.floor_fit import people_gap
    gap = people_gap(660 / 1920, 1.0, aspect)
    extra = next(c for c in out["characters"] if c["ref"] == "extra")
    front = [float(c["x"]) for c in out["characters"] if c["ref"] != "extra"]
    assert extra.get("visible", True) is False or all(abs(float(extra["x"]) - x) >= gap * 0.75 - 1e-6 for x in front)


def test_spacing_leaves_a_long_video_and_a_hug_alone():
    s = _short_two()
    assert fit_scene(s, 0.82, 0.46, 480 / 1080, 1920 / 1080)[0]["characters"][0]["x"] == 0.3
    hug = _short_two(lane=None, close=True)
    hug["characters"][1]["x"] = 0.36
    out, _ = fit_scene(hug, 0.70, 0.46, 660 / 1920, 1080 / 1920)
    assert [c["x"] for c in out["characters"]] == [0.3, 0.36]


def test_a_wall_clock_given_a_height_hangs_behind_people_and_a_card_stays_card_sized():
    """"Why Free Water Costs $20": the model put the wall clock at y 0.44 on the main layer, so it hung in mid-air
    between two faces, and a payment card in a hand was drawn the size of a torso."""
    from backend.storyboard.builder import cap_prop_sizes, hang_wall_props
    sc = {"props": [{"ref": "p1", "prop_id": "clock", "x": 0.5, "y": 0.5, "scale": 1.0, "layer": "main"},
                    {"ref": "p2", "prop_id": "credit_card", "x": 0.3, "scale": 1.0, "held_by": "ada.f"},
                    {"ref": "p3", "prop_id": "credit_card", "x": 0.6, "scale": 1.0}]}
    cap_prop_sizes([sc])
    hang_wall_props([sc], 0.70)
    clock, held, loose = sc["props"]
    assert clock["layer"] == "background" and clock["y"] <= 0.44
    assert held["scale"] <= 0.55 and loose["scale"] == 1.0
    assert hang_wall_props([sc], 0.70) == 0  # settled: a second pass changes nothing


def test_unnamed_places_stay_where_the_story_is_and_calm_stories_lose_threat_figures():
    """Sandcastle Short 2026-12-13: ten unnamed scenes jumped to rooms, a classroom and a shop; a gull's shadow became
    a dark figure; a TV stood on the grass."""
    from backend.storyboard.builder import follow_unnamed_places, calm_threats, indoor_things_inside
    beach = {"template": "beach", "location": "the sunset beach", "time_of_day": "evening"}
    scenes = [{"scene_id": "s1", "background": dict(beach), "narration_segment_ids": ["a"]},
              {"scene_id": "s2", "background": {"template": "classroom", "location": ""}, "narration_segment_ids": ["b"]},
              {"scene_id": "s3", "background": {"template": "store"}, "narration_segment_ids": ["c"]}]
    nar = {"a": "One grain each sunset.", "b": "Ninety days. You can't see the top.", "c": "Then you walk into the kitchen."}
    follow_unnamed_places(scenes, nar, ["room", "kitchen", "beach", "classroom", "store"])
    assert scenes[1]["background"]["template"] == "beach" and scenes[1]["background"]["location"] == "the sunset beach"
    assert scenes[1]["background"]["time_of_day"] == "evening"
    assert scenes[2]["background"]["template"] == "kitchen"
    sc = {"scene_id": "s", "background": {"template": "field"},
          "props": [{"ref": "p1", "prop_id": "shadow_figure"}, {"ref": "p2", "prop_id": "tv"}, {"ref": "p3", "prop_id": "ball"}],
          "animation_events": [{"target": "p1", "action": "prop_reveal"}, {"target": "a", "action": "look"}]}
    calm_threats([sc]); indoor_things_inside([sc])
    assert [p["prop_id"] for p in sc["props"]] == ["ball"] and [e["target"] for e in sc["animation_events"]] == ["a"]
    room = {"scene_id": "r", "background": {"template": "room"}, "props": [{"ref": "p1", "prop_id": "tv"}]}
    indoor_things_inside([room])
    assert room["props"]


def test_a_moving_prop_never_gets_the_close_up():
    from backend.styles.cartoon.camera_rules import _insert_subject
    sc = {"props": [{"ref": "p1", "prop_id": "dog", "x": 0.7}, {"ref": "p2", "prop_id": "bricks", "x": 0.5}],
          "animation_events": [{"action": "prop_move", "target": "p1", "start": 0.5, "params": {"x": 0.1}}]}
    assert _insert_subject(sc)[0]["ref"] == "p2"


def test_a_swing_set_story_draws_the_swing_set_behind_the_people_and_keeps_it_rusty():
    from backend.storyboard.builder import place_landmarks
    scenes = [{"scene_id": "s1", "background": {"template": "field", "location": "park swing set"}, "narration_segment_ids": ["a"],
               "characters": [{"ref": "a", "x": 0.3}], "props": []},
              {"scene_id": "s2", "background": {"template": "field", "location": "park swing set"}, "narration_segment_ids": ["b"],
               "characters": [{"ref": "a", "x": 0.7}], "props": []},
              {"scene_id": "s3", "background": {"template": "room", "location": "kitchen"}, "narration_segment_ids": ["c"],
               "characters": [{"ref": "a", "x": 0.5}], "props": []}]
    nar = {"a": "Rusted A-frame. Wrench slipping.", "b": "The frame leans, crooked and unsafe.", "c": "You make tea."}
    place_landmarks(scenes, nar, 0.8)
    p1, p2 = scenes[0]["props"][0], scenes[1]["props"][0]
    assert p1["prop_id"] == "swing_set" and p1["layer"] == "background" and p1["x"] > 0.5 and p2["x"] < 0.5
    assert p1["state"]["rust"] == 1 and p2["state"]["rust"] == 1 and p2["state"]["lean"] > 0
    assert scenes[2]["props"] == []


def test_a_short_stays_where_it_is_unless_the_line_moves_it():
    from backend.storyboard.builder import stay_unless_moved
    park = {"template": "field", "location": "park swing set"}
    scenes = [{"scene_id": "s1", "background": dict(park), "narration_segment_ids": ["a"]},
              {"scene_id": "s2", "background": {"template": "forest", "location": "the edge of the forest"}, "narration_segment_ids": ["b"]},
              {"scene_id": "s3", "background": {"template": "road", "location": "the road"}, "narration_segment_ids": ["c"]},
              {"scene_id": "s4", "background": {"template": "room", "location": "your kitchen"}, "narration_segment_ids": ["d"]}]
    nar = {"a": "Forty hours on this swing.", "b": "A kid on a bike stops.", "c": "You walk away down the road.",
           "d": "That night you count the hours."}
    stay_unless_moved(scenes, nar, ["field", "forest", "road", "room", "kitchen"])
    assert scenes[1]["background"]["location"] == "park swing set"
    assert scenes[2]["background"]["template"] == "road" and scenes[3]["background"]["location"] == "your kitchen"


def test_the_same_words_on_the_picture_show_once():
    from backend.storyboard.builder import texts_once
    scenes = [{"texts": [{"ref": "t1", "text": "40 HR"}]}, {"texts": []}, {"texts": [{"ref": "t2", "text": "40 hr"}]},
              {"texts": [{"ref": "t3", "text": "41 HR"}]}]
    assert texts_once(scenes) == ["40 hr"]
    assert [len(s["texts"]) for s in scenes] == [1, 0, 0, 1]


def test_a_wrench_in_the_line_is_a_wrench_in_the_hand():
    from backend.assets.prop_geometry import PROPS
    from backend.storyboard.builder import named_props, swap_stand_ins
    assert "wrench" in PROPS and PROPS["wrench"].handheld
    assert named_props("Rusted A-frame. Wrench slipping.") == ["wrench"]
    sc = {"props": [{"ref": "p1", "prop_id": "hammer", "x": 0.55, "y": None}], "animation_events": []}
    swap_stand_ins(sc, {"wrench"})
    assert sc["props"][0]["prop_id"] == "wrench"


def test_a_tool_on_the_ground_lies_down_unless_someone_picks_it_up():
    from backend.storyboard.builder import FLAT_ROTATION, lay_tools_down
    scenes = [{"props": [{"ref": "p1", "prop_id": "wrench", "x": 0.5}, {"ref": "p2", "prop_id": "hammer", "x": 0.6},
                         {"ref": "p3", "prop_id": "pen", "held_by": "a.f"}],
               "animation_events": [{"action": "pick_up", "target": "a", "params": {"prop": "p2"}}]}]
    lay_tools_down(scenes)
    p1, p2, p3 = scenes[0]["props"]
    assert p1["rotation"] == FLAT_ROTATION and "rotation" not in p2 and "rotation" not in p3


def test_outdoor_things_stay_out_of_rooms():
    """The Open Tab Trail 2026-12-13: "the campfire chorus" lit a campfire on a bedroom floor."""
    from backend.storyboard.builder import indoor_things_inside
    room = {"scene_id": "r", "background": {"template": "bedroom"},
            "props": [{"ref": "named_campfire", "prop_id": "campfire"}, {"ref": "p1", "prop_id": "book"}],
            "animation_events": [{"target": "named_campfire", "action": "prop_reveal"}]}
    indoor_things_inside([room])
    assert [p["prop_id"] for p in room["props"]] == ["book"] and not room["animation_events"]
    garage = {"scene_id": "g", "background": {"template": "parking"}, "props": [{"ref": "c", "prop_id": "car"}]}
    indoor_things_inside([garage])
    assert garage["props"]


def test_a_chair_moves_with_the_person_sitting_on_it():
    """The Open Tab Trail 2026-12-13: fitted onto the painted open floor, the woman moved and her chair did not."""
    from backend.animation.floor_fit import fit_scene
    sc = {"background": {"painting": {"floor": {"feet_y": 0.8, "person_h": 0.3, "horizon": 0.45,
                                               "clear_left": 0.45, "clear_right": 0.9}}},
          "characters": [{"ref": "a", "x": 0.34, "pose": "sit", "facing": "right"}],
          "props": [{"ref": "seat_a", "prop_id": "chair", "x": 0.3278, "scale": 1.0}, {"ref": "p1", "prop_id": "book", "x": 0.3}]}
    out, _ = fit_scene(sc, 0.7, 0.45, 0.34, 9 / 16)
    a, seat = out["characters"][0], out["props"][0]
    assert a["x"] > 0.45
    assert abs(seat["x"] - (a["x"] - 0.0122 * a["scale"])) < 1e-3 and seat["scale"] == a["scale"] and seat.get("y") is None
