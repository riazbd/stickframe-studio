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
