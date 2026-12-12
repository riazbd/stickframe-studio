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
    assert p["ground"] == 0.9 and abs(p["fit"] - 0.4 / (660 / 1920)) < 0.01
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
