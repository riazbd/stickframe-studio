from backend.assets.prop_geometry import PROPS
from backend.storyboard.builder import named_props, swap_stand_ins


def test_a_named_parking_meter_replaces_the_warning_sign_stand_in():
    assert "parking_meter" in PROPS and named_props("She feeds the parking meter a coin.") == ["parking_meter", "coin"]
    sc = {"props": [{"ref": "p1", "prop_id": "sign", "x": 0.6}, {"ref": "p2", "prop_id": "coin"}],
          "animation_events": [{"action": "prop_state", "target": "p1", "params": {"state": {"label": "Paid", "glow": True}}}]}
    swap_stand_ins(sc, set(named_props("She feeds the parking meter a coin.")))
    assert sc["props"][0]["prop_id"] == "parking_meter" and sc["props"][0]["x"] == 0.6
    assert sc["animation_events"][0]["params"] == {"state": {"paid": 1}}


def test_a_real_sign_the_line_names_stays_a_sign():
    sc = {"props": [{"ref": "p1", "prop_id": "sign"}], "animation_events": []}
    swap_stand_ins(sc, {"parking_meter", "sign"})
    assert sc["props"][0]["prop_id"] == "sign"
    assert "parking_meter" not in named_props("The electric meter ticks.")


def test_the_meter_in_a_parking_story_is_a_parking_meter():
    from backend.storyboard.builder import show_named_props
    sc = {"scene_id": "s1", "narration_segment_ids": ["a"], "characters": [],
          "props": [{"ref": "p1", "prop_id": "sign", "x": 0.6}], "animation_events": []}
    show_named_props([sc], {"a": "The meter charges 3 cents a minute.", "b": "You park and walk off."}, 0.8)
    assert sc["props"][0]["prop_id"] == "parking_meter"


def test_cash_leaves_the_pavement_and_a_price_tag_floats_like_a_label():
    from backend.storyboard.builder import no_litter
    sc = {"scene_id": "s", "characters": [{"ref": "a", "pose": "point"}],
          "props": [{"ref": "p1", "prop_id": "cash", "x": 0.7}, {"ref": "p2", "prop_id": "price_tag", "x": 0.3},
                    {"ref": "named_cash", "prop_id": "cash", "x": 0.2}],
          "animation_events": [{"action": "prop_state", "target": "p1", "params": {"state": {"fill": 1}}}]}
    no_litter([sc], 0.8)
    assert [q["ref"] for q in sc["props"]] == ["p2", "named_cash"] and sc["props"][0]["y"] == 0.5
    assert sc["animation_events"] == []


def test_a_receipt_printer_is_not_the_money_press():
    from backend.storyboard.builder import fix_misread_props
    sc = {"props": [{"ref": "p1", "prop_id": "printer", "x": 0.6}]}
    fix_misread_props(sc, "You glance at the receipt printer humming nearby.")
    assert sc["props"][0]["prop_id"] == "receipt"
    sc = {"props": [{"ref": "p1", "prop_id": "printer"}]}
    fix_misread_props(sc, "The government starts printing money.")
    assert sc["props"][0]["prop_id"] == "printer"


def test_a_dryer_is_a_washing_machine():
    from backend.assets.prop_geometry import PROPS
    assert named_props("A token slips under a humming dryer.") == ["washing_machine"]
    PROPS["washing_machine"].draw({"running": 1, "_t": 0.5})
