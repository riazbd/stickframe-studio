"""Money videos need more than a coin (owner 2026-12-12: "same coin drawing every place")."""
from backend.assets.prop_geometry import PROPS
from backend.storyboard.builder import build_rule_based, finish
from tests.scripts import _doc

MONEY = _doc("Why payday never lasts", [
    "Your paycheck lands on Friday and it already feels smaller by Sunday.",
    "First you buy groceries, then a few things you never planned to get at the store.",
    "That price looked cheap, but it was the third deal this week.",
    "Every swipe of your credit card hides how much you really spent.",
    "Keep the receipt for one week and add it all up on a budget.",
    "Then move ten dollars into savings before you spend anything else.",
])
NEW = ["wallet", "credit_card", "cash", "piggy_bank", "receipt", "shopping_cart", "price_tag", "calculator", "bank"]


def _board(style):
    return finish(build_rule_based(MONEY, style, "short")["storyboard"], style, "short", "", "")["storyboard"]


def test_money_lines_draw_different_things():
    for style in ("B1", "B4", "B9"):
        ids = [p["prop_id"] for sc in _board(style)["scenes"] for p in sc.get("props", []) if p["prop_id"] != "arrow"]
        assert len(set(ids)) >= 4, (style, ids)
        assert ids.count("coin") <= 1, (style, ids)


def test_whiteboard_is_never_empty():
    for sc in _board("B9")["scenes"]:
        assert sc.get("props") or sc.get("texts"), sc["scene_id"]


def test_money_props_have_drawings():
    for pid in NEW:
        prims = PROPS[pid].draw(dict(PROPS[pid].defaults))
        assert len([p for p in prims if p.stroke]) >= 3, pid


def test_board_labels_name_what_is_drawn():
    labels = [t["text"] for sc in _board("B9")["scenes"] for t in sc.get("texts", []) if t.get("role") == "label"]
    assert "cheap" in labels and "looked" not in labels, labels
