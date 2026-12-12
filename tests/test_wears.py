from backend.animation.timeline import cast_wear_of
from backend.storyboard.schema import CharacterPlacement
from backend.styles.cartoon import character_system as cs


def test_the_story_dresses_the_character():
    base = cs.look_for("stranger", "seed1")
    look = cs.look_for("stranger", "seed1", "a long yellow raincoat")
    assert look.top_style == "coat" and look.top == cs.WEAR_COLOURS["yellow"]
    assert look.skin == base.skin and look.hair == base.hair  # only what the story says changes
    suit = cs.look_for("rowan", "s", "grey suit and a black hat")
    assert suit.top_style == "blazer" and suit.top == cs.WEAR_COLOURS["grey"] and suit.hair_style == "hat"
    assert suit.hair == cs.WEAR_COLOURS["black"]
    red = cs.look_for("mara", "s", "red")
    assert red.top == cs.WEAR_COLOURS["red"]
    jeans = cs.look_for("rowan", "s", "green hoodie and blue jeans")
    assert jeans.top_style == "hoodie" and jeans.bottom == cs.WEAR_COLOURS["blue"] and jeans.bottom_style == "pants"


def test_one_outfit_per_person_for_the_whole_video():
    scenes = [{"sequence": 2, "characters": [{"character_id": "stranger", "wears": "black coat"}]},
              {"sequence": 1, "characters": [{"character_id": "stranger", "wears": "yellow raincoat"},
                                             {"character_id": "rowan"}]}]
    assert cast_wear_of(scenes) == {"stranger": "yellow raincoat"}


def test_wears_is_optional_and_trimmed():
    assert CharacterPlacement(ref="a", character_id="rowan").wears == ""
    assert CharacterPlacement(ref="a", character_id="rowan", wears=" red hoodie ").wears == "red hoodie"
    assert CharacterPlacement(ref="a", character_id="rowan", wears=None).wears == ""


def test_plaid_pajamas_dress_top_and_bottom():
    from backend.styles.cartoon.character_system import look_for, WEAR_COLOURS
    lk = look_for("host", "s1", "plaid pajamas")
    assert lk.top_style == "longsleeve" and lk.top == WEAR_COLOURS["plaid"] and lk.bottom == WEAR_COLOURS["plaid"]
