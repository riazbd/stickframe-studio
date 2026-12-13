from backend.storyboard.builder import feeling_of


def test_money_lines_carry_a_feeling_even_without_feeling_words():
    assert feeling_of("Stay five minutes late and that's a forty dollar fine.") == "worried"
    assert feeling_of("That's 16 cents gone.") == "worried"
    assert feeling_of("It saves both time and money.") == "happy"
    assert feeling_of("She was terrified of losing it.") == "afraid"  # a named feeling still wins
    assert feeling_of("Parking meters take coins.") is None
