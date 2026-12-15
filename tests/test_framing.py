"""2026-12-15: shots cut people at the shins and knees, read by the judge as floating. A shot shows a person head to
feet, or, in a true close-up only, cuts above the hips with the head high in the picture."""
from backend.storyboard import builder as B


def _scene(zoom, focus):
    return {"characters": [{"ref": "a", "visible": True, "scale": 1.0}], "texts": [], "duration": 4.0,
            "camera": {"move": "static"}, "shots": [{"start": 0.0, "zoom": zoom, "focus_y": focus, "label": "medium"}]}


def _on_screen(sh, gy, hy):
    z, f = float(sh["zoom"]), float(sh["focus_y"])
    return 0.5 + (gy - f) * z, 0.5 + (gy - B.HIP_K * hy - f) * z, 0.5 + (gy - hy - f) * z


def test_a_shin_cut_becomes_head_to_feet():
    gy, hy = 0.90, B.FIGURE_H_Y
    sc = _scene(1.4, 0.45)   # soles off screen, hips still on it: a cut at the shins
    feet, hips, _ = _on_screen(sc["shots"][0], gy, hy)
    assert feet > 1.0 and hips < 1.0
    B.feet_clear(sc, gy)
    feet, _hips, head = _on_screen(sc["shots"][0], gy, hy)
    assert feet <= B.FEET_SHOWN_MAX + 1e-3 and head >= B.HEAD_TOP_MIN - 1e-3


def test_too_close_a_shot_opens_to_show_them_whole():
    gy, hy = 0.70, B.FIGURE_H_Y
    sc = _scene(2.6, 0.55)
    B.feet_clear(sc, gy)
    sh = sc["shots"][0]
    feet, _hips, head = _on_screen(sh, gy, hy)
    assert sh["zoom"] < 2.6 and feet <= B.FEET_SHOWN_MAX + 1e-3 and head >= B.HEAD_TOP_MIN - 1e-3


def test_a_true_close_up_keeps_its_cut():
    gy, hy = 0.70, B.FIGURE_H_Y
    sc = _scene(6.0, round(gy - hy + 0.25 / 6.0, 4))   # head and shoulders: hips far below the picture, head high
    before = dict(sc["shots"][0])
    B.feet_clear(sc, gy)
    assert sc["shots"][0] == before
