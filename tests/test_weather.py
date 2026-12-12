"""Weather in the air (rendering/weather.py), the story cues that call it up, and its sounds."""
import numpy as np
from PIL import Image

from backend.audio import synth
from backend.rendering import weather
from backend.storyboard.builder import weather_beats


def _frame():
    a = np.zeros((360, 640, 3), np.uint8)
    a[:200] = (120, 160, 210)
    a[200:] = (110, 100, 90)
    return Image.fromarray(a)


def _arr(img):
    return np.asarray(img).astype(int)


def test_every_weather_shows_outdoors_and_is_the_same_for_the_same_moment():
    base = _arr(_frame())
    for kind in ("sun", "moon", "rain", "drizzle", "storm", "snow", "fog", "wind"):
        w1 = weather.Weather(kind, "day", True, "street|x", 640, 360, 0.8, bolt_key="s1", open_sky=True)
        w2 = weather.Weather(kind, "day", True, "street|x", 640, 360, 0.8, bolt_key="s1", open_sky=True)
        a, b = _arr(w1.apply(_frame(), 1.3)), _arr(w2.apply(_frame(), 1.3))
        assert np.abs(a - base).mean() > (0.2 if kind == "wind" else 1.0), kind
        assert (a == b).all(), kind
    clear = weather.Weather("clear", "day", True, "k", 640, 360)
    assert (_arr(clear.apply(_frame(), 1.0)) == base).all()


def test_rain_moves_and_stays_out_of_rooms():
    out = weather.Weather("rain", "day", True, "k", 640, 360)
    assert np.abs(_arr(out.apply(_frame(), 1.0)) - _arr(out.apply(_frame(), 1.1))).sum() > 0
    room = weather.Weather("rain", "day", False, "k", 640, 360)
    a, b = _arr(room.apply(_frame(), 1.0)), _arr(room.apply(_frame(), 1.1))
    assert (a == b).all()  # only the grey light reaches inside: no streaks


def test_lightning_flashes_and_thunder_follows():
    w = weather.Weather("storm", "night", True, "k", 640, 360, bolt_key="sc9", open_sky=True)
    b = weather.lightning_times("sc9", 30.0)[0]
    lit, dark = _arr(w.apply(_frame(), b + 0.01)).mean(), _arr(w.apply(_frame(), b - 0.3)).mean()
    assert lit > dark + 20
    cues = weather.thunder_cues("sc9", 30.0, True)
    assert cues and all(c["sfx"] == "thunder" for c in cues)
    assert cues[0]["at"] > b + 0.4


def test_the_story_brings_weather_and_it_holds_in_one_place():
    scenes = [{"scene_id": "a", "background": {"template": "street"}, "narration_segment_ids": ["1"]},
              {"scene_id": "b", "background": {"template": "street"}, "narration_segment_ids": ["2"]},
              {"scene_id": "c", "background": {"template": "room"}, "narration_segment_ids": ["3"]},
              {"scene_id": "d", "background": {"template": "field", "time_of_day": "night"}, "narration_segment_ids": ["4"]}]
    narr = {"1": "The rain hammered the empty street.", "2": "She kept walking.", "3": "Inside, it was quiet.",
            "4": "The night was clear and the sunlight long gone; a breeze moved the grass."}
    weather_beats(scenes, narr)
    assert scenes[0]["background"]["weather"] == "rain" and scenes[1]["background"]["weather"] == "rain"
    assert "weather" not in scenes[2]["background"]
    assert scenes[3]["background"]["weather"] == "wind"


def test_weather_sounds_render():
    for name in ("amb_rain", "amb_storm", "amb_day_out"):
        x = synth.ambience(name, 10.0)
        assert np.isfinite(x).all() and np.abs(x).max() > 0.01
    th = synth.sfx("thunder")
    assert np.isfinite(th).all() and len(th) > synth.n_of(3.0)


def test_a_place_keeps_its_layout_in_any_weather():
    from backend.rendering.sets import render_set
    imgs = {}
    for wx in ("clear", "rain"):
        imgs[wx] = np.asarray(render_set({"template": "field", "weather": wx}, 480, 270, 1920, 1080, 900, 480, "b1")).astype(int)
    # the ground half is the same place (only lighter or darker): its edges line up
    a, b = imgs["clear"][150:], imgs["rain"][150:]
    ea, eb = np.abs(np.diff(a.mean(axis=2), axis=1)) > 18, np.abs(np.diff(b.mean(axis=2), axis=1)) > 18
    assert (ea & eb).sum() > 0.6 * ea.sum()
    sky_clear, sky_rain = imgs["clear"][:40].mean(axis=(0, 1)), imgs["rain"][:40].mean(axis=(0, 1))
    assert sky_clear[2] - sky_clear[0] > sky_rain[2] - sky_rain[0] + 10  # rain: a grey sky, not blue


def test_every_place_has_a_bed_that_fits_day_and_night():
    from backend.styles.cartoon import sound_design as sd
    from backend.styles.cartoon.backgrounds import TEMPLATES
    for tod in ("day", "night"):
        for t in TEMPLATES:
            name, db = sd.ambience_for(t, {"template": t, "time_of_day": tod})
            assert name in synth.AMBIENCES and -42 <= db <= -28
    day = {t: sd.ambience_for(t, {"template": t, "time_of_day": "day"})[0] for t in TEMPLATES}
    assert day["kitchen"] == "amb_kitchen" and day["city"] == "amb_city_day" and day["alley"] != "amb_city_night"
    assert sd.ambience_for("kitchen", {"template": "kitchen", "location": "a busy café", "time_of_day": "day"})[0] == "amb_walla"
    assert sd.ambience_for("classroom", {"template": "classroom", "location": "school", "time_of_day": "night"})[0] != "amb_school"


def test_duck_holds_through_pauses_between_words():
    from backend.audio import mixer
    sr = synth.SR
    rng = np.random.default_rng(1)
    parts = []
    for _ in range(6):
        parts += [rng.standard_normal(int(0.35 * sr)) * 0.1, np.zeros(int(0.18 * sr))]
    v = np.concatenate(parts + [np.zeros(int(1.5 * sr))]).astype(np.float32)
    g = mixer.duck_curve(v, len(v), -8.0)
    inside = 20 * np.log10(g[int(0.5 * sr):int(2.9 * sr)])
    assert inside.max() - inside.min() < 0.3  # no pumping inside the sentence
    assert g[-int(0.3 * sr):].max() > 0.9      # the music comes back in the real pause
