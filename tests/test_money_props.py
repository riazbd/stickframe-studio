"""Money videos need more than a coin (owner 2026-12-12: "same coin drawing every place")."""
from backend.assets.prop_geometry import PROPS
from backend.storyboard.builder import finish
from tests.rule_storyboard import build_rule_based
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
    for style in ("CARTOON",):
        ids = [p["prop_id"] for sc in _board(style)["scenes"] for p in sc.get("props", []) if p["prop_id"] != "arrow"]
        assert len(set(ids)) >= 4, (style, ids)
        assert ids.count("coin") <= 1, (style, ids)


def test_money_props_have_drawings():
    for pid in NEW:
        prims = PROPS[pid].draw(dict(PROPS[pid].defaults))
        assert len([p for p in prims if p.stroke]) >= 3, pid


def test_inflation_metaphor_props_are_drawn():
    # live 2026-12-12 "Inflation: The Shrinking Ruler": the ruler, the scissors and the printer had no drawing, so
    # the board showed price tags and notes under labels like "scissors"
    from backend.assets.prop_geometry import PROPS
    from tests.rule_storyboard import PROP_KEYWORDS, _pick
    for pid, line in (("ruler", "The ruler shortens to eleven inches."), ("scissors", "A hand with scissors pauses mid-snip."),
                      ("printer", "The money printer pauses.")):
        assert pid in PROPS and PROPS[pid].draw({})
        assert _pick(line, PROP_KEYWORDS) == pid, line
    long_, short_ = PROPS["ruler"].draw({"length": 1}), PROPS["ruler"].draw({"length": 0.5})
    assert len(short_) < len(long_)  # fewer ticks: a shorter ruler, not a smaller one


def test_a_line_naming_two_things_draws_the_new_one():
    from tests.rule_storyboard import build_rule_based
    doc = {"title": "t", "hook": "h", "language": "en", "segments": [
        {"id": "s1", "text": "A ruler sits on the table.", "beat": "hook"},
        {"id": "s2", "text": "The ruler shrinks while prices climb on every tag.", "beat": "setup"}]}
    sb = build_rule_based(doc, "B1", "short")["storyboard"]
    assert [sc["props"][0]["prop_id"] for sc in sb["scenes"]] == ["ruler", "price_tag"]


def test_a_note_that_reads_is_not_a_book():
    """'A sticky note reads $20/hr' drew a red book: 'reads' matched the book keyword."""
    from tests.rule_storyboard import PROP_KEYWORDS, _ranked
    ranked = _ranked("Your wage sticky stays twenty. A yellow sticky note reads $20/hr", PROP_KEYWORDS)
    assert "book" not in ranked and ranked.index("note") < 2
