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
