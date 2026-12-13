from backend.storyboard.builder import DRIVING, seat_drivers


def test_only_a_person_at_the_wheel_counts_as_driving():
    for yes in ("She was driving home on the highway at midnight.", "He drove to work in the rain.",
                "I sat behind the wheel for an hour.", "We were stuck in my car all night.", "A cop pulled over the van."):
        assert DRIVING.search(yes), yes
    for no in ("What drives you to buy more?", "Ads drive sales up.", "Inflation drives prices higher.",
               "Your hard drive is full."):
        assert not DRIVING.search(no), no


def _scene(template="road"):
    return {"scene_id": "s1", "narration_segment_ids": ["a"], "background": {"template": template, "time_of_day": "night",
            "location": "a quiet highway"},
            "characters": [{"ref": "hero", "character_id": "rowan", "x": 0.3, "pose": "stand", "facing": "right"}],
            "props": [{"ref": "p1", "prop_id": "phone", "held_by": "hero.f"}],
            "animation_events": [{"action": "walk_to", "target": "hero", "start": 0.2}, {"action": "look", "target": "hero", "start": 1}]}


def test_the_driver_sits_in_the_car_and_does_not_walk():
    sc = _scene()
    seat_drivers([sc], {"a": "She was driving home on the highway at midnight."}, "short", 0.7)
    hero = sc["characters"][0]
    assert hero["in_vehicle"] == "drive_car" and hero["pose"] == "drive"
    assert [p["prop_id"] for p in sc["props"]] == ["car_side"] and sc["props"][0]["state"]["lights"] == 1
    assert sc["props"][0]["y"] > 0.7
    assert [e["action"] for e in sc["animation_events"]] == ["look"]
    assert "across the picture" in sc["background"]["location"]


def test_a_kitchen_line_about_driving_stays_on_foot():
    sc = _scene("kitchen")
    seat_drivers([sc], {"a": "She was driving home on the highway at midnight."}, "short", 0.7)
    assert "in_vehicle" not in sc["characters"][0]


def test_the_runtime_seats_the_driver_with_the_car():
    from backend.animation.scene_runtime import SceneRuntime
    from backend.styles.registry import get_style
    sc = _scene()
    seat_drivers([sc], {"a": "She was driving home on the highway."}, "short", 0.7)
    sc.update(duration=3.0, visual_style="CARTOON", texts=[], lights=[], shots=[])
    rt = SceneRuntime(sc, get_style("CARTOON"), "short", 1080, 1920)
    car = rt.props["drive_car"].state(1.0)
    hero = rt.chars["hero"].state(1.0)
    assert abs(hero.x - car.x) < 0.05 * 1080 and hero.y < car.y


def test_every_scene_of_a_drive_keeps_the_driver_in_the_car():
    # the Ohio Short read again 2026-12-13: only the "driving through" line got the car; the rest showed a chair on the road
    nar = {"a": "You are driving through rural Ohio at midnight.", "b": "You keep your foot heavy on the gas pedal.",
           "c": "Then you see it again. Mile marker sixty six.", "d": "You get out and walk toward the trees."}
    scenes = []
    for sid, (tpl, pose) in zip("abcd", [("road", "stand"), ("road", "sit"), ("forest", "sit"), ("forest", "stand")]):
        sc = _scene(tpl)
        sc["narration_segment_ids"] = [sid]
        sc["characters"][0]["pose"] = pose
        sc["props"] = [{"ref": "c1", "prop_id": "chair", "x": 0.3}, {"ref": "s1", "prop_id": "sign", "x": 0.5}]
        scenes.append(sc)
    for sc in scenes:
        seat_drivers([sc], nar, "short", 0.7)
    assert [sc["characters"][0].get("in_vehicle") for sc in scenes] == ["drive_car", "drive_car", "drive_car", None]
    props = {q["prop_id"]: q for q in scenes[2]["props"]}
    assert "chair" not in props and props["sign"]["x"] == 0.86 and "car_side" in props
    assert {q["prop_id"] for q in scenes[3]["props"]} == {"chair", "sign"}


def test_a_rocket_is_not_a_silo():
    from backend.storyboard.builder import cap_repeated_props
    sc = {"scene_id": "s3", "narration_segment_ids": ["a"], "summary": "The massive aluminum cylinder sits in silence",
          "props": [{"ref": "p1", "prop_id": "rocket", "x": 0.5}, {"ref": "p2", "prop_id": "battery", "x": 0.3}],
          "animation_events": [{"action": "prop_shake", "target": "p1"}]}
    sc2 = {"scene_id": "s4", "narration_segment_ids": ["b"], "summary": "She swaps the battery", "props":
           [{"ref": "p3", "prop_id": "battery", "x": 0.3}], "animation_events": []}
    cap_repeated_props([sc, sc2], {"a": "Down at the edge of your property, the cylinder sits.", "b": "Swap it."})
    assert sc["props"] == [] and sc["animation_events"] == [] and [q["prop_id"] for q in sc2["props"]] == ["battery"]


def test_nobody_is_handed_a_camera_for_an_echo():
    from backend.storyboard.builder import cap_repeated_props
    sc = {"scene_id": "s6", "narration_segment_ids": ["a"], "summary": "Rowan holds breath as a dull echo rolls",
          "props": [{"ref": "p1", "prop_id": "camera", "held_by": "a.f"}],
          "animation_events": [{"action": "react", "target": "a"}]}
    cap_repeated_props([sc], {"a": "You hold your breath as a dull echo rolls across the damp grass."})
    assert sc["props"] == [] and sc["animation_events"] == [{"action": "react", "target": "a"}]
