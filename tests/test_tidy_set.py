from backend.styles.cartoon.staging import tidy_set


def _p(ref, pid, x=0.5, **kw):
    return {"ref": ref, "prop_id": pid, "x": x, "y": None, "visible": True, "layer": "main", **kw}


def test_painted_place_keeps_no_drawn_door_or_table():
    sc = {"characters": [{"ref": "rowan", "x": 0.4, "pose": "stand", "visible": True}],
          "props": [_p("p1", "door"), _p("p2", "table", 0.7), _p("p3", "box", 0.7)],
          "animation_events": [{"action": "prop_shake", "target": "p1"}]}
    tidy_set(sc)
    assert [q["prop_id"] for q in sc["props"]] == ["box"]
    assert sc["animation_events"] == []


def test_a_sitter_keeps_the_chair():
    sc = {"characters": [{"ref": "rowan", "x": 0.4, "pose": "sit", "visible": True}], "props": [_p("p1", "chair", 0.4)]}
    tidy_set(sc)
    assert sc["props"][0]["prop_id"] == "chair"


def test_a_scene_with_nobody_keeps_one_story_thing_that_can_move():
    sc = {"characters": [], "props": [_p("p1", "box"), _p("p2", "sign", 0.7), _p("p3", "door", 0.3)]}
    tidy_set(sc)
    assert [q["prop_id"] for q in sc["props"]] == ["sign"]
    sc = {"characters": [], "props": [_p("p1", "door"), _p("p2", "box", 0.6)]}
    tidy_set(sc)
    assert [q["prop_id"] for q in sc["props"]] == ["box"]  # the gap filler moves the light when nothing is left


def test_paper_plane_goes_in_a_hand_and_stacks_spread():
    sc = {"characters": [{"ref": "rowan", "x": 0.3, "pose": "stand", "visible": True}],
          "props": [_p("p1", "box", 0.6), _p("p2", "paper_plane", 0.6), _p("p3", "bottle", 0.6), _p("p4", "lock", 0.62)]}
    tidy_set(sc)
    plane = next(q for q in sc["props"] if q["prop_id"] == "paper_plane")
    assert plane["held_by"] == "rowan.f"
    xs = sorted(q["x"] for q in sc["props"] if not q.get("held_by"))
    assert all(b - a >= 0.14 - 1e-9 for a, b in zip(xs, xs[1:]))


def test_a_sitting_person_gets_a_chair_under_them():
    from backend.styles.cartoon.staging import stage_sitting
    sc = {"characters": [{"ref": "rowan", "x": 0.4, "pose": "sit", "facing": "left", "visible": True}], "props": []}
    assert stage_sitting(sc, "short")
    chair = sc["props"][0]
    assert chair["prop_id"] == "chair" and chair["flip"] is True and abs(chair["x"] - 0.4) < 0.03


def test_a_place_name_beats_the_stock_room_and_the_story_world_carries():
    from backend.painting.kit import story_world
    from backend.painting.service import kit_for
    kit = kit_for("CARTOON")
    p = kit.prompt("room", "cabin hearth", "night", "tense", True, world=story_world(["cabin hearth", "snowy cabin roof", "the kitchen"]))
    assert "the words that matter most: cabin, hearth" in p
    q = kit.prompt("kitchen", "the kitchen", "night", "tense", True, world=["cabin", "snowy"])
    assert "same story world: cabin snowy" in q


def test_a_campfire_is_never_drawn_through_the_person():
    sc = {"characters": [{"ref": "rowan", "x": 0.45, "pose": "stand", "facing": "right", "visible": True}],
          "props": [_p("p1", "campfire", 0.47)]}
    tidy_set(sc)
    assert abs(sc["props"][0]["x"] - 0.45) >= 0.13


def test_a_board_close_up_is_repainted():
    from backend.painting import picture_check as pc
    assert pc._parse('{"person": false, "text": false, "no_place": true}')["no_place"] is True


def test_a_far_off_view_with_no_near_ground_is_repainted(monkeypatch):
    from PIL import Image
    from backend.painting import picture_check as pc
    assert pc._parse('{"person": false, "text": false, "no_ground": true}')["no_ground"] is True
    monkeypatch.setattr(pc, "check", lambda img: {"person": False, "text": False, "no_ground": True})
    ok, why = pc.acceptable(Image.new("RGB", (8, 8)))
    assert not ok and "near ground" in why


def test_groq_reads_the_picture_when_gemini_cannot(monkeypatch):
    from PIL import Image
    from backend.painting import picture_check as pc
    monkeypatch.setattr(pc, "_groq_ask", lambda img, prompt, n: '```json\n{"person": false, "text": true}\n```')
    monkeypatch.setattr(pc, "_client", lambda: None)
    monkeypatch.setattr(pc, "_testing", lambda: False)
    r = pc.check(Image.new("RGB", (8, 8)))
    assert r["text"] is True and r["model"] == pc.GROQ_VISION


def test_photo_or_brushy_painting_is_turned_down(monkeypatch):
    from PIL import Image
    from backend.painting import picture_check as pc
    assert pc._parse('{"person": false, "text": false, "not_flat": true}')["not_flat"] is True
    monkeypatch.setattr(pc, "check", lambda img: {"person": False, "text": False, "not_flat": True})
    ok, why = pc.acceptable(Image.new("RGB", (8, 8)))
    assert not ok and "wrong look" in why


def test_a_lone_drawn_door_in_an_empty_field_goes():
    from backend.styles.cartoon.staging import tidy_set
    sc = {"characters": [], "props": [{"ref": "p1", "prop_id": "door", "x": 0.5}], "animation_events": []}
    tidy_set(sc)
    assert sc["props"] == []
    sc = {"characters": [{"ref": "a", "x": 0.4}], "props": [{"ref": "p1", "prop_id": "rocket", "x": 0.5}]}
    tidy_set(sc)
    assert sc["props"] == []


def test_stacked_panels_are_turned_down(monkeypatch):
    from PIL import Image
    from backend.painting import picture_check as pc
    monkeypatch.setattr(pc, "check", lambda img: {"person": False, "text": False, "split": True})
    ok, why = pc.acceptable(Image.new("RGB", (8, 8)))
    assert not ok and "stacked" in why
