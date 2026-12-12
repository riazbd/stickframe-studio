"""Hand-built places: every template draws a full-colour set in both looks, one look per place, and it is quick."""
import time

import numpy as np
import pytest

from backend.rendering.sets import SETS, render_set


@pytest.mark.parametrize("look,tod", [("b1", "day"), ("b4", "night"), ("b1", "dusk")])
def test_every_place_is_a_filled_colour_set(look, tod):
    for tpl in SETS:
        im = np.asarray(render_set({"template": tpl, "time_of_day": tod, "location": "x"}, 108, 192, 1080, 1920,
                                   1306, 600, look)).astype(np.float32)
        assert im.std() > 12, tpl                               # not a bare sheet
        sat = (im.max(axis=2) - im.min(axis=2)).mean()
        assert sat > 6, tpl                                     # colour, not grey line sketch


def test_one_look_per_place_and_another_for_another_place():
    a = np.asarray(render_set({"template": "room", "location": "Maya's flat"}, 96, 54, 1920, 1080, 907, 540, "b1"))
    b = np.asarray(render_set({"template": "room", "location": "Maya's flat"}, 96, 54, 1920, 1080, 907, 540, "b1"))
    c = np.asarray(render_set({"template": "room", "location": "the dentist's waiting room"}, 96, 54, 1920, 1080, 907, 540, "b1"))
    assert (a == b).all()
    assert np.abs(a.astype(int) - c.astype(int)).mean() > 3


def test_a_full_size_set_is_quick():
    t = time.time()
    render_set({"template": "street", "time_of_day": "night"}, 1080 * 2, 1920 * 2, 1080, 1920, 1306, 600, "b4")
    assert time.time() - t < 8
