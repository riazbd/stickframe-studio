"""B1 backgrounds: warm near-white paper, an extremely faint broad grid and minimal
sketched context. The scenery stays light so characters, props and text carry focus."""
from __future__ import annotations

from functools import lru_cache

import numpy as np
from PIL import Image

from ...rendering import sketch
from ...rendering.canvas import Canvas, rgb
from .color_palette import GRID_RGBA, INK, INK_SOFT, MARKER, PAPER

TEMPLATES = ["blank", "room", "bedroom", "office", "kitchen", "classroom", "hallway", "street", "city",
             "forest", "field", "beach", "space", "lab", "rooftop", "store"]


@lru_cache(maxsize=4)
def paper(w: int, h: int, design_w: int) -> Image.Image:
    """Paper with the faint broad square grid; bottom caption band stays solid paper."""
    base = np.zeros((h, w, 3), dtype=np.float32)
    base[:] = np.array(rgb(PAPER), dtype=np.float32)
    s = w / design_w
    spacing = 0.05 * design_w * s  # 64px at 1280 wide
    lw = max(1, int(round(0.8 * (w / 1280))))
    r, g, b, a = GRID_RGBA
    grid_rgb = np.array([r, g, b], dtype=np.float32)
    band = h - int((110 / 720) * h) if w > h else int(h * 0.86)
    xs = np.arange(0, w, spacing)
    ys = np.arange(0, band, spacing)
    for x in xs:
        xi = int(x)
        base[:band, xi:xi + lw] = base[:band, xi:xi + lw] * (1 - a) + grid_rgb * a
    for y in ys:
        yi = int(y)
        base[yi:yi + lw, :] = base[yi:yi + lw, :] * (1 - a) + grid_rgb * a
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB")


def render(spec: dict, w: int, h: int, design_w: int, design_h: int, seed: int, fmt: str, salt: str = "") -> Image.Image:
    """The place as a full-colour cartoon set (rendering/sets.py)."""
    from ...rendering.sets import render_set
    from .character_system import BASE_HEIGHT
    gy = design_h * (0.68 if design_h > design_w else 0.84) + design_w * 0.006
    return render_set(spec, w, h, design_w, design_h, gy, BASE_HEIGHT.get(fmt, 600.0), "b1", salt=salt, default_tod="day")


def render_sketch(spec: dict, w: int, h: int, design_w: int, design_h: int, seed: int, fmt: str) -> Image.Image:
    """The old pencil-on-paper sketch of the place (kept for the whiteboard-like previews)."""
    img = paper(w, h, design_w).copy()
    cv = Canvas(img, design_w, design_h, screen_space=True)
    tpl = spec.get("template", "blank")
    gy = design_h * (0.68 if design_h > design_w else 0.84) + design_w * 0.006
    fn = _DRAW.get(tpl, _blank)
    fn(cv, design_w, design_h, gy, seed, spec)
    cv.flush()
    return img


def _ink(cv, pts, w, seed, op=0.75, color=INK):
    cv.ink(sketch.wobble(pts, w * 0.35, seed), color, w, opacity=op, taper=0.3, pressure=0.15, pressure_seed=seed % 5)


def _ground(cv, W, H, gy, seed, op=0.55, extent=(0.04, 0.96)):
    _ink(cv, [(W * extent[0], gy), (W * 0.5, gy + 2), (W * extent[1], gy - 1)], W * 0.0028, seed, op)


def _blank(cv, W, H, gy, seed, spec):
    pass


def _room(cv, W, H, gy, seed, spec):
    lw = W * 0.0026
    _ground(cv, W, H, gy, seed)
    # window
    wx, wy, ww, wh = W * 0.66, H * 0.3, W * 0.22, H * 0.15
    pts = sketch.rect_pts(wx, wy, ww, wh)
    _ink(cv, pts, lw, seed + 1, 0.6)
    _ink(cv, [(wx + ww / 2, wy), (wx + ww / 2, wy + wh)], lw * 0.8, seed + 2, 0.5)
    _ink(cv, [(wx, wy + wh / 2), (wx + ww, wy + wh / 2)], lw * 0.8, seed + 3, 0.5)
    if spec.get("time_of_day") == "night":
        cv.ellipse(wx + ww * 0.72, wy + wh * 0.28, ww * 0.08, ww * 0.08, fill=MARKER["yellow"], opacity=0.7)
    # picture frame + plant
    _ink(cv, sketch.rect_pts(W * 0.12, H * 0.33, W * 0.12, H * 0.07), lw, seed + 4, 0.5)
    _ink(cv, sketch.quad((W * 0.14, H * 0.39), (W * 0.18, H * 0.35), (W * 0.22, H * 0.38), 8), lw * 0.7, seed + 5, 0.45)
    px = W * 0.9
    _ink(cv, [(px - W * 0.025, gy), (px - W * 0.03, gy - H * 0.05), (px + W * 0.03, gy - H * 0.05), (px + W * 0.025, gy)], lw, seed + 6, 0.55)
    for i, a in enumerate((-30, 0, 30)):
        _ink(cv, sketch.quad((px, gy - H * 0.05), (px + a * W * 0.0012, gy - H * 0.09), (px + a * W * 0.002, gy - H * 0.12), 6), lw * 0.9, seed + 7 + i, 0.55, MARKER["green"])


def _bedroom(cv, W, H, gy, seed, spec):
    _room(cv, W, H, gy, seed, spec)
    lw = W * 0.0026
    bx = W * 0.08
    _ink(cv, sketch.rect_pts(bx, gy - H * 0.06, W * 0.34, H * 0.035), lw, seed + 20, 0.6)
    _ink(cv, [(bx, gy - H * 0.11), (bx, gy)], lw, seed + 21, 0.6)
    _ink(cv, sketch.round_rect_pts(bx + W * 0.01, gy - H * 0.085, W * 0.08, H * 0.025, W * 0.01), lw * 0.8, seed + 22, 0.55)


def _office(cv, W, H, gy, seed, spec):
    lw = W * 0.0026
    _ground(cv, W, H, gy, seed)
    dx, dy = W * 0.56, gy - H * 0.11
    _ink(cv, [(dx, dy), (dx + W * 0.36, dy)], lw * 1.2, seed + 1, 0.65)
    _ink(cv, [(dx + W * 0.02, dy), (dx + W * 0.02, gy)], lw, seed + 2, 0.6)
    _ink(cv, [(dx + W * 0.34, dy), (dx + W * 0.34, gy)], lw, seed + 3, 0.6)
    _ink(cv, sketch.rect_pts(dx + W * 0.12, dy - H * 0.09, W * 0.14, H * 0.075), lw, seed + 4, 0.6)
    _ink(cv, [(dx + W * 0.19, dy - H * 0.015), (dx + W * 0.19, dy)], lw, seed + 5, 0.6)
    cv.polygon(sketch.rect_pts(dx + W * 0.13, dy - H * 0.082, W * 0.12, H * 0.06), fill="#dbeaf6", opacity=0.6)
    _ink(cv, sketch.rect_pts(W * 0.1, H * 0.28, W * 0.18, H * 0.1), lw, seed + 6, 0.45)
    for i in range(3):
        _ink(cv, [(W * 0.12, H * 0.3 + i * H * 0.025), (W * 0.24 - i * W * 0.02, H * 0.3 + i * H * 0.025)], lw * 0.7, seed + 7 + i, 0.35)


def _kitchen(cv, W, H, gy, seed, spec):
    lw = W * 0.0026
    _ground(cv, W, H, gy, seed)
    cy = gy - H * 0.12
    _ink(cv, sketch.rect_pts(W * 0.05, cy, W * 0.45, H * 0.12), lw, seed + 1, 0.6)
    for i in range(3):
        _ink(cv, sketch.rect_pts(W * 0.07 + i * W * 0.145, cy + H * 0.02, W * 0.12, H * 0.08), lw * 0.7, seed + 2 + i, 0.4)
    _ink(cv, sketch.round_rect_pts(W * 0.72, gy - H * 0.3, W * 0.16, H * 0.3, W * 0.015), lw, seed + 6, 0.6)
    _ink(cv, [(W * 0.72, gy - H * 0.19), (W * 0.88, gy - H * 0.19)], lw * 0.8, seed + 7, 0.5)
    _ink(cv, sketch.rect_pts(W * 0.12, H * 0.3, W * 0.25, H * 0.12), lw, seed + 8, 0.5)


def _classroom(cv, W, H, gy, seed, spec):
    lw = W * 0.0026
    _ground(cv, W, H, gy, seed)
    bx, by, bw, bh = W * 0.12, H * 0.24, W * 0.76, H * 0.2
    cv.polygon(sketch.rect_pts(bx, by, bw, bh), fill="#2f4a3f", opacity=0.85)
    _ink(cv, sketch.rect_pts(bx, by, bw, bh), lw * 1.2, seed + 1, 0.7, "#8a6a42")
    for i in range(3):
        _ink(cv, [(bx + bw * 0.08, by + bh * (0.25 + i * 0.22)), (bx + bw * (0.5 - i * 0.1), by + bh * (0.25 + i * 0.22))], lw * 0.8, seed + 2 + i, 0.6, "#e9eee9")


def _hallway(cv, W, H, gy, seed, spec):
    lw = W * 0.0026
    vx, vy = W * 0.5, H * 0.45
    bw, bh = W * 0.24, H * 0.22
    rect = sketch.rect_pts(vx - bw / 2, vy - bh / 2, bw, bh)
    _ink(cv, rect, lw, seed, 0.55)
    for (cx, cy) in ((vx - bw / 2, vy - bh / 2), (vx + bw / 2, vy - bh / 2), (vx - bw / 2, vy + bh / 2), (vx + bw / 2, vy + bh / 2)):
        tx = 0 if cx < vx else W
        ty = 0 if cy < vy else gy + H * 0.12
        _ink(cv, [(cx, cy), (tx, ty)], lw, seed + int(cx), 0.5)
    for i, x in enumerate((0.18, 0.78)):
        _ink(cv, sketch.rect_pts(W * x - W * 0.04, vy - bh * 0.25, W * 0.08, bh * 1.1), lw * 0.9, seed + 10 + i, 0.45)


def _street(cv, W, H, gy, seed, spec):
    lw = W * 0.0026
    _ground(cv, W, H, gy, seed, 0.6, (0.0, 1.0))
    _ink(cv, [(0, gy + H * 0.05), (W, gy + H * 0.05)], lw * 0.8, seed + 1, 0.35)
    x = W * 0.02
    i = 0
    while x < W * 0.98:
        bw = W * (0.12 + 0.06 * ((seed + i) % 3))
        bh = H * (0.16 + 0.05 * ((seed + i * 7) % 4))
        _ink(cv, [(x, gy - H * 0.02), (x, gy - bh), (x + bw, gy - bh), (x + bw, gy - H * 0.02)], lw, seed + 3 + i, 0.4, INK_SOFT)
        for k in range(2):
            wy = gy - bh + H * 0.03 + k * H * 0.05
            _ink(cv, sketch.rect_pts(x + bw * 0.2, wy, bw * 0.2, H * 0.025), lw * 0.6, seed + 30 + i * 3 + k, 0.3, INK_SOFT)
            _ink(cv, sketch.rect_pts(x + bw * 0.6, wy, bw * 0.2, H * 0.025), lw * 0.6, seed + 60 + i * 3 + k, 0.3, INK_SOFT)
        x += bw + W * 0.04
        i += 1


def _city(cv, W, H, gy, seed, spec):
    _street(cv, W, H, gy, seed, spec)
    cv.ellipse(W * 0.82, H * 0.16, W * 0.05, W * 0.05, fill=MARKER["yellow"], opacity=0.55)


def _forest(cv, W, H, gy, seed, spec):
    lw = W * 0.0026
    _ground(cv, W, H, gy, seed, 0.55, (0.0, 1.0))
    for i, x in enumerate((0.08, 0.27, 0.73, 0.92)):
        tx = W * x
        th = H * (0.22 + 0.05 * (i % 2))
        _ink(cv, [(tx, gy), (tx, gy - th)], lw * 1.3, seed + i, 0.55)
        pts = sketch.wobble(sketch.ellipse_pts(tx, gy - th - H * 0.06, W * 0.07, H * 0.07, 30), W * 0.006, seed + 10 + i)
        cv.polygon(pts, fill=MARKER["green"], opacity=0.18)
        _ink(cv, pts, lw, seed + 20 + i, 0.5)


def _field(cv, W, H, gy, seed, spec):
    lw = W * 0.0026
    _ink(cv, sketch.quad((0, gy - H * 0.05), (W * 0.35, gy - H * 0.13), (W * 0.7, gy - H * 0.04), 20), lw, seed, 0.45)
    _ink(cv, sketch.quad((W * 0.45, gy - H * 0.03), (W * 0.8, gy - H * 0.1), (W, gy - H * 0.05), 20), lw, seed + 1, 0.45)
    _ground(cv, W, H, gy, seed + 2, 0.55, (0.0, 1.0))
    if spec.get("time_of_day") != "night":
        cv.ellipse(W * 0.8, H * 0.17, W * 0.055, W * 0.055, fill=MARKER["yellow"], opacity=0.75)
        _ink(cv, sketch.ellipse_pts(W * 0.8, H * 0.17, W * 0.055, W * 0.055, 24), lw, seed + 3, 0.6)
    for i in range(2):
        cx = W * (0.2 + i * 0.35)
        _ink(cv, sketch.arc(cx, H * 0.18 + i * H * 0.03, W * 0.06, H * 0.02, 180, 360, 10) + sketch.arc(cx + W * 0.06, H * 0.18 + i * H * 0.03, W * 0.04, H * 0.016, 180, 360, 8), lw * 0.8, seed + 5 + i, 0.4)


def _beach(cv, W, H, gy, seed, spec):
    lw = W * 0.0026
    _ink(cv, [(0, gy - H * 0.08), (W, gy - H * 0.08)], lw, seed, 0.45, MARKER["blue"])
    for i in range(3):
        y = gy - H * (0.06 - i * 0.015)
        _ink(cv, [(W * (0.1 + i * 0.2), y), (W * (0.2 + i * 0.2), y)], lw * 0.7, seed + 1 + i, 0.4, MARKER["blue"])
    _ground(cv, W, H, gy, seed + 5)
    cv.ellipse(W * 0.2, H * 0.17, W * 0.05, W * 0.05, fill=MARKER["yellow"], opacity=0.7)


def _space(cv, W, H, gy, seed, spec):
    lw = W * 0.0026
    for i in range(26):
        x = (seed * 37 + i * 131) % 1000 / 1000 * W
        y = (seed * 53 + i * 197) % 1000 / 1000 * H * 0.8
        s = W * 0.006
        _ink(cv, [(x - s, y), (x + s, y)], lw * 0.6, seed + i, 0.5)
        _ink(cv, [(x, y - s), (x, y + s)], lw * 0.6, seed + i + 50, 0.5)
    cv.ellipse(W * 0.78, H * 0.22, W * 0.1, W * 0.1, fill=MARKER["orange"], opacity=0.35)
    _ink(cv, sketch.ellipse_pts(W * 0.78, H * 0.22, W * 0.1, W * 0.1, 30), lw, seed + 90, 0.6)
    _ink(cv, sketch.ellipse_pts(W * 0.78, H * 0.22, W * 0.16, W * 0.03, 30), lw * 0.8, seed + 91, 0.5)


def _lab(cv, W, H, gy, seed, spec):
    _office(cv, W, H, gy, seed, spec)
    lw = W * 0.0026
    for i in range(3):
        x = W * (0.1 + i * 0.08)
        _ink(cv, [(x, gy - H * 0.16), (x, gy - H * 0.12), (x - W * 0.02, gy - H * 0.11), (x + W * 0.02, gy - H * 0.11), (x, gy - H * 0.12)], lw, seed + 40 + i, 0.5)
        cv.ellipse(x, gy - H * 0.105, W * 0.018, H * 0.006, fill=[MARKER["green"], MARKER["blue"], MARKER["pink"]][i], opacity=0.5)


def _rooftop(cv, W, H, gy, seed, spec):
    lw = W * 0.0026
    _ink(cv, [(0, gy - H * 0.06), (W, gy - H * 0.06)], lw * 1.2, seed, 0.6)
    _ink(cv, [(0, gy), (W, gy)], lw, seed + 1, 0.5)
    for i in range(5):
        x = W * (0.05 + i * 0.2)
        bh = H * (0.08 + 0.04 * (i % 3))
        _ink(cv, [(x, gy - H * 0.06), (x, gy - H * 0.06 - bh), (x + W * 0.12, gy - H * 0.06 - bh), (x + W * 0.12, gy - H * 0.06)], lw * 0.8, seed + 2 + i, 0.35, INK_SOFT)


def _store(cv, W, H, gy, seed, spec):
    lw = W * 0.0026
    _ground(cv, W, H, gy, seed)
    for k in range(3):
        y = gy - H * (0.08 + k * 0.08)
        _ink(cv, [(W * 0.05, y), (W * 0.45, y)], lw, seed + k, 0.55)
        for i in range(4):
            cv.polygon(sketch.rect_pts(W * (0.07 + i * 0.095), y - H * 0.045, W * 0.06, H * 0.045), fill=list(MARKER.values())[(i + k) % 6], opacity=0.35)


_DRAW = {"blank": _blank, "room": _room, "bedroom": _bedroom, "office": _office, "kitchen": _kitchen,
         "classroom": _classroom, "hallway": _hallway, "street": _street, "city": _city, "forest": _forest,
         "field": _field, "beach": _beach, "space": _space, "lab": _lab, "rooftop": _rooftop, "store": _store}


# Places next to each place, in the order a story walks into them (builder.vary_places): a short that would spend
# most of its scenes at one place moves its later stretches next door.
NEIGHBOURS: dict[str, list[tuple[str, str]]] = {
    "room": [("kitchen", "the kitchen next to the living room"), ("street", "the street outside the house")],
    "bedroom": [("hallway", "the hallway outside the bedroom"), ("room", "the living room")],
    "office": [("hallway", "the office corridor"), ("street", "the street outside the office")],
    "kitchen": [("room", "the living room"), ("store", "the corner shop")],
    "classroom": [("hallway", "the school corridor"), ("field", "the school field")],
    "hallway": [("room", "the room at the end of the hallway"), ("street", "the street outside")],
    "street": [("store", "a shop on the street"), ("city", "the city square")],
    "city": [("street", "a side street"), ("rooftop", "a rooftop over the city")],
    "store": [("street", "the street outside the shop"), ("room", "the living room at home")],
    "lab": [("hallway", "the lab corridor"), ("office", "the office next to the lab")],
    "forest": [("field", "the meadow past the trees"), ("street", "the road back to town")],
    "field": [("forest", "the edge of the forest"), ("street", "the road beside the field")],
    "beach": [("street", "the seaside street"), ("field", "the grassy dunes")],
    "rooftop": [("city", "the city square below"), ("hallway", "the stairs down from the roof")],
}

# Views inside one place, for a story that never leaves it.
VIEWS: dict[str, list[str]] = {
    "room": ["the sunny window side of the living room", "the bookshelf corner of the living room"],
    "bedroom": ["the desk by the bedroom window", "the bedroom door and the wardrobe"],
    "office": ["the office desks by the big windows", "the office meeting corner"],
    "kitchen": ["the kitchen table by the window", "the kitchen counter and fridge"],
    "classroom": ["the front of the classroom by the board", "the back of the classroom with shelves"],
}
