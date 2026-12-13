from backend.rendering.text import drawable_text, get_font
from backend.rendering.weather import indoor_words


def test_an_arrow_the_font_lacks_is_written_in_words():
    assert drawable_text(get_font("nunito", 40), "$2 → $4") == "$2 to $4"
    assert drawable_text(get_font("nunito", 40), "plain words") == "plain words"


def test_rain_stays_outside_a_kitchen_even_on_a_street_template():
    assert indoor_words("a cozy kitchen") and indoor_words("the office")
    assert not indoor_words("outside the cafe") and not indoor_words("city street") and not indoor_words("")
