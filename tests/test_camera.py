"""The camera operator: framed shots follow a walker, a held camera drifts a little, impacts jolt it."""
from backend.animation.scene_runtime import SceneRuntime
from backend.styles.registry import get_style

ST = get_style("CARTOON")


def _scene(tod="day", zoom=1.4, events=(), x=0.5, template="room", focus=0.5):
    return {"scene_id": "cam", "duration": 6.0, "background": {"template": template, "time_of_day": tod},
            "camera": {"move": "static"}, "cast_seed": "s1",
            "characters": [{"ref": "a", "character_id": "rowan", "x": x, "facing": "right", "pose": "stand"}],
            "props": [], "texts": [], "lights": [],
            "shots": [{"start": 0.0, "focus_x": focus, "focus_y": 0.55, "zoom": zoom}],
            "animation_events": list(events)}


def _rt(sc):
    return SceneRuntime(sc, ST, "long", 1920, 1080, 24, 0.0)


def test_a_close_shot_keeps_the_walker_in_frame():
    walk = [{"id": "w", "action": "walk_to", "target": "a", "start": 0.8, "duration": 3.2, "params": {"x": 0.7}}]
    rt = _rt(_scene(zoom=1.6, events=walk, x=0.3, template="street", focus=0.3))
    for i in range(0, 145, 6):
        t = i / 24
        cx, cy, z, ox, oy = rt.camera_at(t)
        x = rt.chars["a"].tr.sample(t)["x"]
        sx = (x - cx) * z / 1920 + 0.5
        assert 0.3 < sx < 0.75, (t, sx)
    # and the frame pans smoothly: never faster than the walker moves, no jumps between frames
    xs = [rt.camera_at(i / 24)[0] for i in range(145)]
    ws = [rt.chars["a"].tr.sample(i / 24)["x"] for i in range(145)]
    step = lambda v: max(abs(b - a) for a, b in zip(v, v[1:]))
    assert step(xs) < step(ws) * 0.85
    assert xs[-1] - xs[0] > 300


def test_handheld_drift_only_on_framed_shots_and_more_when_tense():
    def spread(tod, zoom):
        rt = _rt(_scene(tod=tod, zoom=zoom))
        xs = [rt.camera_at(i / 24)[0] for i in range(144)]
        return max(xs) - min(xs)
    assert spread("day", 1.0) == 0.0
    calm, tense = spread("day", 1.4), spread("night", 1.4)
    assert 0.5 < calm < tense < 30


def test_a_fall_jolts_the_camera_briefly():
    rt = _rt(_scene(events=[{"id": "f", "action": "fall", "target": "a", "start": 1.0, "duration": 0.8}]))
    assert rt.camera_at(1.3)[3:] == (0.0, 0.0)
    ox, oy = rt.camera_at(1.4)[3:]
    assert abs(ox) + abs(oy) > 3
    assert rt.camera_at(1.8)[3:] == (0.0, 0.0)


def test_no_jolt_without_an_impact():
    rt = _rt(_scene())
    assert all(rt.camera_at(i / 10)[3:] == (0.0, 0.0) for i in range(60))
