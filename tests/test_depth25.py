import numpy as np
import pytest
from PIL import Image, ImageDraw

cv2 = pytest.importorskip("cv2")
from backend.rendering import depth  # noqa: E402


def _corridor(w=720, h=1280, vx=360, vy=640):
    """A plain one-point-perspective corridor: floor, ceiling and wall edges all meet at (vx, vy)."""
    im = Image.new("RGB", (w, h), (90, 100, 110))
    d = ImageDraw.Draw(im)
    bw, bh = 120, 160
    d.rectangle((vx - bw, vy - bh, vx + bw, vy + bh), fill=(150, 150, 140))
    for (x, y) in ((vx - bw, vy - bh), (vx + bw, vy - bh), (vx - bw, vy + bh), (vx + bw, vy + bh)):
        ex, ey = vx + (x - vx) * 9, vy + (y - vy) * 9
        d.line((x, y, ex, ey), fill=(240, 240, 230), width=4)
    for k in (2.0, 3.0, 4.5):  # door frames along the walls, receding
        for sgn in (-1, 1):
            x = vx + sgn * bw * k
            d.line((x, vy - bh * k, x, vy + bh * k), fill=(30, 30, 30), width=3)
    for i in range(-3, 4):  # floor boards running to the vanishing point
        d.line((vx + i * 20, vy + bh, vx + i * 20 * 9, vy + bh * 9), fill=(60, 60, 60), width=3)
    return im


def test_room_found_at_the_corridors_vanishing_point():
    room = depth.find_room(_corridor(), 1080, 1920)
    assert room is not None
    assert abs(room.vx - 540) < 30 and abs(room.vy - 960) < 30
    # the back wall is flat and far; the frame's bottom edge is nearest
    assert float(room.d(np.float64(540), np.float64(960))) == pytest.approx(depth.BACK_WALL)
    assert float(room.d(np.float64(540), np.float64(1919))) > 0.8


def test_a_flat_picture_has_no_room():
    assert depth.find_room(Image.new("RGB", (720, 1280), (120, 140, 160)), 1080, 1920) is None


def test_inverse_move_undoes_the_forward_move():
    room = depth.Room(540, 960, 1000.0, 1.2, 0.9, 0.7)
    mv = depth.Move(dz=0.25, tx=-40)
    pts = [(100.0, 1800.0), (900.0, 1500.0), (540.0, 300.0), (60.0, 900.0)]
    X = np.array([mv.point(room, x, y)[0] for x, y in pts])
    Y = np.array([mv.point(room, x, y)[1] for x, y in pts])
    sx, sy = mv.inverse(room, X, Y, iters=12)
    assert np.allclose(sx, [p[0] for p in pts], atol=1.5) and np.allclose(sy, [p[1] for p in pts], atol=1.5)


def test_near_things_move_more_than_far_things():
    room = depth.Room(540, 960, 1000.0)
    mv = depth.move_at("push_in", 0.06, 1.0)
    near = mv.point(room, 540, 1900)
    far = mv.point(room, 540, 1000)
    assert near[2] > far[2] > 1.0
    assert near[1] - 1900 > far[1] - 1000


def test_painted_b4_scene_renders_with_a_depth_camera(monkeypatch):
    import backend.painting.service as ps
    from backend.rendering.compositor import SceneRenderer
    from backend.styles.registry import get_style
    src = _corridor()
    monkeypatch.setattr(ps, "load_for_render", lambda pid, w, h: src.resize((w, h)))
    scene = {"scene_id": "d25", "duration": 2.0, "background": {"template": "hallway", "painting": "p1"},
             "camera": {"move": "push_in", "intensity": 0.08}, "shots": [],
             "characters": [{"ref": "a", "character_id": "rowan", "x": 0.45, "y": None, "scale": 1.0,
                             "facing": "right", "pose": "stand", "visible": True}],
             "props": [], "texts": [], "animation_events": []}
    r = SceneRenderer(scene, get_style("B4"), "short", out_w=270, fps=10)
    a, b = np.asarray(r.render(0.0, 0)), np.asarray(r.render(1.99, 19))
    assert r._room is not None
    assert a.shape == b.shape == (480, 270, 3)
    assert np.abs(a.astype(int) - b.astype(int)).mean() > 2  # the camera moved through the room


def test_flat_painting_keeps_the_2d_move(monkeypatch):
    import backend.painting.service as ps
    from backend.rendering.compositor import SceneRenderer
    from backend.styles.registry import get_style
    monkeypatch.setattr(ps, "load_for_render", lambda pid, w, h: Image.new("RGB", (w, h), (100, 120, 140)))
    scene = {"scene_id": "d26", "duration": 2.0, "background": {"template": "hallway", "painting": "p1"},
             "camera": {"move": "push_in", "intensity": 0.1}, "shots": [], "characters": [], "props": [],
             "texts": [], "animation_events": []}
    r = SceneRenderer(scene, get_style("B4"), "short", out_w=270, fps=10)
    r.render(0.0, 0)
    assert r._room is None and r.rt.max_zoom() > 1.05


def test_a_close_shot_keeps_its_person_in_frame_through_a_push(monkeypatch):
    """The Swing Set Short: a push through the painted place carried the person to the bottom left and made her
    bigger, while the close shot stayed aimed where she had stood, so the frame showed empty trees."""
    import backend.painting.service as ps
    from backend.rendering.compositor import SceneRenderer
    from backend.styles.registry import get_style
    src = _corridor()
    monkeypatch.setattr(ps, "load_for_render", lambda pid, w, h: src.resize((w, h)))
    scene = {"scene_id": "d27", "duration": 4.0, "background": {"template": "hallway", "painting": "p1"},
             "camera": {"move": "push_in", "intensity": 0.15},
             "shots": [{"start": 0.0, "focus_x": 0.3, "focus_y": 0.494, "zoom": 1.0, "label": "wide"},
                       {"start": 1.96, "focus_x": 0.3, "focus_y": 0.494, "zoom": 1.9, "label": "close"}],
             "characters": [{"ref": "a", "character_id": "rowan", "x": 0.3, "y": None, "scale": 1.0,
                             "facing": "right", "pose": "stand", "visible": True}],
             "props": [], "texts": [], "animation_events": []}
    r = SceneRenderer(scene, get_style("B4"), "short", out_w=270, fps=10)
    r.render(3.9, 39)
    assert r._room is not None
    fs = r.rt.frame(3.9, 39)
    r._depth_frame(fs, 3.9)
    cx, cy, z, _, _ = fs.camera
    a = fs.characters[0]
    half_w = r.design_w / (2 * z)
    assert abs(a.x - cx) < half_w * 0.6          # the person is inside the frame, not cut off at its edge
    assert z < 1.9                               # and the push's growth is not stacked on top of the close shot
