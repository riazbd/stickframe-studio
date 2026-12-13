"""Fixes from the frames of "Why a Bigger Tip Saves Money" (2026-12-13)."""
from backend.animation.rig import POSE_DEFAULTS
from backend.animation.scene_runtime import _seated
from backend.painting import scene_fit
from backend.storyboard.builder import no_litter
from backend.styles.cartoon import staging
from backend.styles.cartoon.character_system import POSES


def _scene(chars, props, evs):
    return {"scene_id": "s1", "characters": chars, "props": props, "animation_events": evs}


def test_a_chair_under_a_sitter_is_drawn_over_a_painting():
    sc = _scene([{"ref": "a", "pose": "sit", "x": 0.4}], [{"ref": "seat_a", "prop_id": "chair", "x": 0.38},
                                                         {"ref": "d", "prop_id": "door", "x": 0.8}], [])
    assert scene_fit.hidden_prop_refs(sc) == {"d"}
    sc["characters"][0]["pose"] = "stand"
    assert scene_fit.hidden_prop_refs(sc) == {"seat_a", "d"}


def test_picked_up_cash_ends_in_the_hand_not_on_the_floor():
    sc = _scene([{"ref": "a", "pose": "hold", "x": 0.64, "visible": True}],
                [{"ref": "p_folder", "prop_id": "document", "x": 0.45, "held_by": "a.f"},
                 {"ref": "p_cash", "prop_id": "cash", "x": 0.45, "y": None}],
                [{"action": "reach", "target": "a", "start": 0.2, "params": {"target_ref": "p_cash"}},
                 {"action": "pick_up", "target": "a", "start": 0.8, "params": {"prop_ref": "p_cash"}},
                 {"action": "prop_move", "target": "p_cash", "start": 1.2, "params": {"x": 0.55}},
                 {"action": "prop_reveal", "target": "p_cash", "start": 1.8, "params": {}}])
    no_litter([sc], 0.8)
    cash = next(p for p in sc["props"] if p["ref"] == "p_cash")
    assert cash["held_by"] == "a.b" and cash["scale"] <= 0.42
    assert [e["action"] for e in sc["animation_events"]] == ["prop_reveal"]


def test_a_moved_candle_nobody_picks_up_leaves_the_floor():
    sc = _scene([{"ref": "a", "pose": "sit", "x": 0.3, "visible": True}],
                [{"ref": "p_candle", "prop_id": "candle", "x": 0.74, "y": None}],
                [{"action": "prop_move", "target": "p_candle", "start": 1.0, "params": {}}])
    no_litter([sc], 0.8)
    assert sc["props"] == [] and sc["animation_events"] == []


def test_a_book_on_the_floor_that_is_only_reached_for_goes_into_the_hand():
    sc = _scene([{"ref": "a", "pose": "sit", "x": 0.3, "visible": True}],
                [{"ref": "p_menu", "prop_id": "book", "x": 0.5, "y": None}],
                [{"action": "reach", "target": "a", "start": 0.2, "params": {"target_ref": "p_menu"}}])
    no_litter([sc], 0.8)
    assert sc["props"][0]["held_by"] == "a.f" and sc["animation_events"] == []


def test_the_sitting_pose_counts_as_seated_and_a_crouch_does_not():
    assert _seated(POSES["sit"]) and not _seated(POSES["crouch"]) and not _seated(dict(POSE_DEFAULTS))


def test_a_walk_stops_short_of_someone_standing_there():
    sc = _scene([{"ref": "a", "x": 0.3, "visible": True}, {"ref": "b", "x": 0.7, "visible": True}], [],
                [{"action": "walk_to", "target": "a", "start": 0.5, "params": {"x": 0.6}}])
    staging.space_people(sc)
    assert abs(sc["animation_events"][0]["params"]["x"] - (0.7 - staging.PEOPLE_GAP)) < 1e-6


def test_a_packed_restaurant_gets_people_and_a_home_does_not():
    from backend.storyboard.builder import populate_places
    def sc(i, loc, n=1):
        return {"scene_id": f"s{i}", "narration_segment_ids": [f"g{i}"], "background": {"location": loc},
                "characters": [{"ref": f"a{k}", "x": 0.4 + 0.2 * k, "visible": True} for k in range(n)]}
    scenes = [sc(0, "restaurant dining area"), sc(1, "restaurant booth"), sc(2, "street"), sc(3, "restaurant booth"),
              sc(4, "restaurant booth", 3), sc(5, "home kitchen")]
    narr = {"g0": "Next Friday, the place is packed.", "g1": "You sit.", "g2": "Outside.", "g3": "Back in.",
            "g4": "Friends.", "g5": "A packed kitchen at home."}
    populate_places(scenes, narr)
    crowd = [sum(c["ref"].startswith("crowd_") for c in s["characters"]) for s in scenes]
    assert crowd == [2, 2, 0, 2, 0, 0]
    extra = scenes[0]["characters"][1]
    assert extra["depth"] > 0.5 and abs(extra["x"] - 0.4) >= 0.2
