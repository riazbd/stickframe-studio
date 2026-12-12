"""Places: outlined broad colour fields with restrained cel shading. The palette follows each scene's look
(rendering/mood.py): bright warm colours by day, cool muted colours with warm practical lights at night or in tense
moments; never crushed black."""
from __future__ import annotations

import numpy as np
from PIL import Image

from ...rendering import sketch
from ...rendering.canvas import Canvas, rgb, shade
from .color_palette import CONTOUR, env

TEMPLATES = ["blank", "room", "bedroom", "kitchen", "office", "classroom", "hallway", "lab", "store", "street", "city",
             "alley", "road", "forest", "field", "beach", "rooftop", "space", "basement", "elevator", "stairwell", "parking"]


def clip_halfplane(pts, nx, ny, c):
    """Keep the part of polygon pts where nx*x + ny*y >= c (Sutherland-Hodgman)."""
    out = []
    n = len(pts)
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        da, db = nx * a[0] + ny * a[1] - c, nx * b[0] + ny * b[1] - c
        if da >= 0:
            out.append(a)
        if (da >= 0) != (db >= 0):
            u = da / (da - db)
            out.append((a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u))
    return out


def vgrad(img: Image.Image, top: str, bottom: str, y0: int = 0, y1: int | None = None) -> None:
    w, h = img.size
    y1 = h if y1 is None else y1
    if y1 <= y0:
        return
    t = np.linspace(0, 1, y1 - y0, dtype=np.float32)[:, None]
    a, b = np.array(rgb(top), np.float32), np.array(rgb(bottom), np.float32)
    band = (a + (b - a) * t)[:, None, :].repeat(w, axis=1)
    img.paste(Image.fromarray(band.astype(np.uint8), "RGB"), (0, y0))


class Painter:
    def __init__(self, cv: Canvas, W: float, H: float, pal: dict):
        self.cv, self.W, self.H, self.pal = cv, W, H, pal
        self.lw = W * 0.0032 if W < H else H * 0.0032

    def shape(self, pts, fill, shade_side: float = 0.0, shade_amt: float = 0.78, contour: bool = True, width: float = 1.0, opacity=1.0):
        self.cv.polygon(pts, fill=fill, opacity=opacity)
        if shade_side and len(pts) >= 3:
            xs = [p[0] for p in pts]
            cx = sum(xs) / len(xs)
            wspan = (max(xs) - min(xs)) or 1
            cut = cx + 0.12 * wspan * shade_side
            sh = clip_halfplane(pts, shade_side, 0.0, cut * shade_side)
            if len(sh) >= 3:
                self.cv.polygon(sh, fill=shade(fill, shade_amt), opacity=opacity)
        if contour:
            self.cv.ink_closed(pts + [pts[0]], CONTOUR, self.lw * width, opacity=opacity)

    def rect(self, x, y, w, h, fill, **kw):
        self.shape(sketch.rect_pts(x, y, w, h)[:-1], fill, **kw)

    def line(self, pts, w=1.0, color=CONTOUR, op=1.0):
        self.cv.ink(pts, color, self.lw * w, opacity=op, taper=0.0)

    def window(self, x, y, w, h, lit: bool, frame="#30384f"):
        self.rect(x, y, w, h, frame)
        inner = self.pal["window_lit"] if lit else self.pal["window_dark"]
        self.cv.polygon(sketch.rect_pts(x + w * 0.1, y + h * 0.1, w * 0.8, h * 0.8)[:-1], fill=inner)
        if lit:
            self.cv.polygon(sketch.rect_pts(x + w * 0.1, y + h * 0.62, w * 0.8, h * 0.28)[:-1], fill=shade(inner, 0.86))
        self.line([(x + w / 2, y + h * 0.1), (x + w / 2, y + h * 0.9)], 0.6)


def render(spec: dict, w: int, h: int, design_w: int, design_h: int, seed: int, fmt: str, ground_y: float,
           salt: str = "") -> Image.Image:
    """The place as a full-colour cartoon set (rendering/sets.py), in the palette the scene's look calls for."""
    from ...rendering.mood import scene_look
    from ...rendering.sets import render_set
    from .character_system import BASE_HEIGHT
    palette = "b4" if scene_look(spec) == "dark" else "b1"
    return render_set(spec, w, h, design_w, design_h, design_h * ground_y, BASE_HEIGHT.get(fmt, 660.0), palette, salt=salt,
                      default_tod="day")


def render_flat(spec: dict, w: int, h: int, design_w: int, design_h: int, seed: int, fmt: str, ground_y: float) -> Image.Image:
    pal = env(spec.get("time_of_day", "night"))
    img = Image.new("RGB", (w, h), rgb(pal["sky_bottom"]))
    tpl = spec.get("template", "blank")
    gy = design_h * ground_y
    s = w / design_w
    if tpl in ("street", "alley", "forest", "road", "rooftop", "parking"):
        vgrad(img, pal["sky_top"], pal["sky_bottom"], 0, int(gy * s))
    else:
        vgrad(img, pal["wall_dark"], pal["wall"], 0, int(gy * s))
    cv = Canvas(img, design_w, design_h, screen_space=True)
    p = Painter(cv, design_w, design_h, pal)
    _DRAW.get(tpl, _blank)(p, design_w, design_h, gy, seed, spec)
    cv.flush()
    return img


def _floor(p: Painter, W, H, gy, color=None, lines=True):
    col = color or p.pal["floor"]
    p.shape([(0, gy), (W, gy), (W, H), (0, H)], col, contour=False)
    p.line([(0, gy), (W, gy)], 1.2)
    if lines:
        vx = W / 2
        for i in range(-4, 5):
            p.line([(vx + i * W * 0.08, gy), (vx + i * W * 0.32, H)], 0.45, shade(col, 0.7), 0.7)


def _blank(p, W, H, gy, seed, spec):
    _floor(p, W, H, gy, lines=False)


def _street(p, W, H, gy, seed, spec):
    pal = p.pal
    # far skyline
    x = -W * 0.02
    i = 0
    while x < W:
        bw = W * (0.1 + 0.05 * ((seed + i) % 3))
        bh = H * (0.18 + 0.07 * ((seed * 3 + i) % 4)) * (0.6 if W > H else 1.0)
        p.shape([(x, gy - H * 0.05), (x, gy - bh), (x + bw, gy - bh), (x + bw, gy - H * 0.05)], pal["far"], contour=False)
        for r in range(3):
            for c in range(2):
                if (seed + i + r * 3 + c) % 4 == 0:
                    cv_x = x + bw * (0.2 + c * 0.4)
                    cv_y = gy - bh + H * 0.03 + r * H * 0.04
                    p.cv.polygon(sketch.rect_pts(cv_x, cv_y, bw * 0.18, H * 0.018)[:-1], fill=pal["window_lit"], opacity=0.75)
        x += bw + W * 0.015
        i += 1
    # midground facade with door + windows
    fx0, fx1 = W * 0.52, W * 1.02
    top = gy - H * (0.34 if H > W else 0.5)
    p.shape([(fx0, gy), (fx0, top), (fx1, top), (fx1, gy)], pal["mid"], shade_side=-1)
    p.window(fx0 + (fx1 - fx0) * 0.12, top + (gy - top) * 0.12, (fx1 - fx0) * 0.25, (gy - top) * 0.2, (seed % 2) == 0)
    p.window(fx0 + (fx1 - fx0) * 0.55, top + (gy - top) * 0.12, (fx1 - fx0) * 0.25, (gy - top) * 0.2, False)
    dx = fx0 + (fx1 - fx0) * 0.42
    p.rect(dx, gy - (gy - top) * 0.45, (fx1 - fx0) * 0.2, (gy - top) * 0.45, shade(pal["wood"], 0.9))
    # sidewalk + road
    p.shape([(0, gy), (W, gy), (W, gy + H * 0.05), (0, gy + H * 0.05)], pal["ground"], contour=True)
    p.shape([(0, gy + H * 0.05), (W, gy + H * 0.05), (W, H), (0, H)], pal["road"], contour=False)
    for k in range(4):
        x0 = W * (0.05 + k * 0.28)
        p.cv.polygon([(x0, gy + H * 0.12), (x0 + W * 0.12, gy + H * 0.12), (x0 + W * 0.13, gy + H * 0.125), (x0 + W * 0.01, gy + H * 0.125)], fill="#c9b98f", opacity=0.55)


def _alley(p, W, H, gy, seed, spec):
    pal = p.pal
    p.shape([(0, 0), (W * 0.32, H * 0.12), (W * 0.32, gy), (0, H)], pal["wall_dark"], contour=True)
    p.shape([(W, 0), (W * 0.68, H * 0.12), (W * 0.68, gy), (W, H)], pal["wall"], contour=True)
    p.shape([(W * 0.32, gy), (W * 0.68, gy), (W, H), (0, H)], pal["road"], contour=False)
    p.line([(W * 0.32, gy), (W * 0.68, gy)], 1.0)
    p.window(W * 0.76, H * 0.25, W * 0.12, H * 0.08, True)
    p.rect(W * 0.08, gy + H * 0.02, W * 0.14, H * 0.09, pal["metal"], shade_side=1)
    for i in range(3):
        y = H * (0.2 + i * 0.12)
        p.line([(W * 0.33, y), (W * 0.67, y + H * 0.01)], 0.4, "#0e1018", 0.5)


def _hallway(p, W, H, gy, seed, spec):
    pal = p.pal
    vx, vy = W * 0.5, gy - (gy * 0.42)
    bw, bh = W * 0.26, (gy - vy) * 1.0
    back = (vx - bw / 2, gy - bh, bw, bh)
    p.shape([(0, 0), (back[0], back[1]), (back[0], gy), (0, H)], pal["wall"], contour=True)
    p.shape([(W, 0), (back[0] + bw, back[1]), (back[0] + bw, gy), (W, H)], shade(pal["wall"], 0.82), contour=True)
    p.shape([(0, 0), (W, 0), (back[0] + bw, back[1]), (back[0], back[1])], shade(pal["wall_dark"], 0.9), contour=True)
    p.shape([(back[0], gy), (back[0] + bw, gy), (W, H), (0, H)], pal["floor"], contour=True)
    p.rect(*back, pal["wall_dark"])
    p.rect(vx - bw * 0.18, gy - bh * 0.72, bw * 0.36, bh * 0.72, shade(pal["wood"], 0.8))
    for side in (0, 1):
        for k, t in enumerate((0.25, 0.6)):
            x0 = (back[0] * t) if side == 0 else W - (W - back[0] - bw) * t
            x1 = (back[0] * (t + 0.18)) if side == 0 else W - (W - back[0] - bw) * (t + 0.18)
            top0 = gy - (gy - back[1]) * (0.75 + 0.25 * (1 - t))
            p.shape([(x0, gy + (H - gy) * (1 - t) * 0.3), (x0, top0), (x1, top0 + H * 0.02), (x1, gy + (H - gy) * (1 - t - 0.18) * 0.3)],
                    pal["wood"], shade_side=1 if side == 0 else -1)
    for k in range(3):
        y = (back[1]) * (0.3 + k * 0.25)
        p.cv.ellipse(vx, y + H * 0.01, W * 0.05 * (1 - k * 0.2), H * 0.008, fill="#e8dcb0", opacity=0.85)


def _room(p, W, H, gy, seed, spec):
    pal = p.pal
    p.rect(0, 0, W, gy, pal["wall"], contour=False)
    for i in range(1, 8):
        p.line([(W * i / 8, 0), (W * i / 8, gy)], 0.35, shade(pal["wall"], 0.85), 0.8)
    _floor(p, W, H, gy)
    p.rect(0, gy - H * 0.02, W, H * 0.02, shade(pal["wall"], 0.7))
    night = spec.get("time_of_day", "night") == "night"
    wx, wy, ww, wh = W * 0.6, gy * (0.28 if H > W else 0.18), W * 0.28, gy * 0.32
    p.rect(wx - W * 0.01, wy - H * 0.005, ww + W * 0.02, wh + H * 0.01, pal["wood"])
    p.rect(wx, wy, ww, wh, pal["window_dark"] if night else pal["sky_bottom"])
    if night:
        p.cv.ellipse(wx + ww * 0.7, wy + wh * 0.3, ww * 0.08, ww * 0.08, fill="#e9e4c9", opacity=0.9)
    p.line([(wx + ww / 2, wy), (wx + ww / 2, wy + wh)], 0.8)
    p.line([(wx, wy + wh / 2), (wx + ww, wy + wh / 2)], 0.8)
    p.rect(W * 0.08, gy - H * 0.1, W * 0.18, H * 0.1, pal["wood"], shade_side=1)
    p.rect(W * 0.1, gy - H * 0.16, W * 0.03, H * 0.06, pal["metal"])


def _bedroom(p, W, H, gy, seed, spec):
    _room(p, W, H, gy, seed, spec)
    pal = p.pal
    bx = W * 0.02
    p.rect(bx, gy - H * 0.07, W * 0.42, H * 0.07, "#3d4a6b", shade_side=1)
    p.rect(bx, gy - H * 0.12, W * 0.025, H * 0.12, pal["wood"])
    p.shape(sketch.round_rect_pts(bx + W * 0.04, gy - H * 0.095, W * 0.1, H * 0.03, W * 0.012)[:-1], "#d8d2c4")


def _kitchen(p, W, H, gy, seed, spec):
    pal = p.pal
    p.rect(0, 0, W, gy, pal["wall"], contour=False)
    _floor(p, W, H, gy)
    ct = gy - H * 0.13
    p.rect(0, ct, W * 0.55, gy - ct, pal["wood"], shade_side=1)
    p.rect(0, ct - H * 0.012, W * 0.57, H * 0.014, "#c9c3b4")
    for i in range(3):
        p.rect(W * (0.02 + i * 0.18), ct + H * 0.02, W * 0.15, (gy - ct) * 0.75, shade(pal["wood"], 0.92))
    p.rect(W * 0.7, gy - H * 0.36, W * 0.22, H * 0.36, "#b8bcc2", shade_side=1)
    p.line([(W * 0.7, gy - H * 0.22), (W * 0.92, gy - H * 0.22)], 0.8)
    p.rect(W * 0.08, H * 0.12 if H > W else H * 0.1, W * 0.3, H * 0.14, pal["window_dark"])


def _office(p, W, H, gy, seed, spec):
    pal = p.pal
    p.rect(0, 0, W, gy, pal["wall"], contour=False)
    _floor(p, W, H, gy)
    for i in range(3):
        p.window(W * (0.06 + i * 0.32), gy * 0.2, W * 0.26, gy * 0.3, (seed + i) % 3 == 0)
    p.rect(W * 0.5, gy - H * 0.11, W * 0.45, H * 0.02, pal["wood"], shade_side=1)
    p.rect(W * 0.53, gy - H * 0.09, W * 0.02, H * 0.09, pal["metal"])
    p.rect(W * 0.9, gy - H * 0.09, W * 0.02, H * 0.09, pal["metal"])
    p.rect(W * 0.62, gy - H * 0.19, W * 0.16, H * 0.08, "#20242e")
    p.cv.polygon(sketch.rect_pts(W * 0.63, gy - H * 0.182, W * 0.14, H * 0.064)[:-1], fill="#6d9cc4", opacity=0.9)


def _forest(p, W, H, gy, seed, spec):
    pal = p.pal
    p.shape([(0, gy), (W, gy), (W, H), (0, H)], pal["ground"], contour=False)
    p.line([(0, gy), (W, gy)], 0.8)
    for layer, (col, n, wmul) in enumerate(((pal["foliage"], 9, 0.035), (pal["foliage2"], 6, 0.05), (shade(pal["foliage"], 0.7), 4, 0.07))):
        for i in range(n):
            x = ((seed * (layer + 3) * 37 + i * 911) % 1000) / 1000 * W
            tw = W * wmul
            top = -H * 0.05
            base = gy + H * 0.02 * layer
            p.shape([(x - tw / 2, base), (x - tw * 0.4, top), (x + tw * 0.4, top), (x + tw / 2, base)], col, shade_side=1, width=0.8)
    p.cv.polygon([(0, gy - H * 0.04), (W, gy - H * 0.06), (W, gy + H * 0.02), (0, gy + H * 0.03)], fill="#8aa0b8", opacity=0.18)


def _road(p, W, H, gy, seed, spec):
    pal = p.pal
    hy = gy - H * (0.12 if H > W else 0.18)
    p.shape([(0, hy), (W, hy), (W, H), (0, H)], pal["ground"], contour=False)
    p.line([(0, hy), (W, hy)], 0.8)
    p.shape([(W * 0.46, hy), (W * 0.54, hy), (W * 0.95, H), (W * 0.05, H)], pal["road"], contour=True)
    for k in range(5):
        t0, t1 = k / 5, k / 5 + 0.08
        y0, y1 = hy + (H - hy) * t0 ** 1.6, hy + (H - hy) * t1 ** 1.6
        p.cv.polygon([(W / 2 - W * 0.004 * (1 + t0 * 4), y0), (W / 2 + W * 0.004 * (1 + t0 * 4), y0), (W / 2 + W * 0.004 * (1 + t1 * 4), y1),
                      (W / 2 - W * 0.004 * (1 + t1 * 4), y1)], fill="#d8c98a", opacity=0.7)
    for i in range(6):
        x = W * (0.05 + i * 0.18)
        p.line([(x, hy + H * 0.01), (x, hy - H * 0.04)], 0.9, pal["wood"])
    p.line([(0, hy - H * 0.03), (W, hy - H * 0.03)], 0.6, pal["wood"])


def _rooftop(p, W, H, gy, seed, spec):
    pal = p.pal
    x = 0
    i = 0
    while x < W:
        bw = W * (0.1 + 0.04 * ((seed + i) % 3))
        bh = H * (0.12 + 0.06 * ((seed + i * 5) % 3))
        p.shape([(x, gy - H * 0.08), (x, gy - H * 0.08 - bh), (x + bw, gy - H * 0.08 - bh), (x + bw, gy - H * 0.08)], pal["far"], contour=False)
        x += bw + W * 0.02
        i += 1
    p.rect(0, gy - H * 0.08, W, H * 0.08, pal["concrete"], shade_side=0)
    p.line([(0, gy - H * 0.08), (W, gy - H * 0.08)], 1.0)
    p.shape([(0, gy), (W, gy), (W, H), (0, H)], shade(pal["concrete"], 0.8), contour=True)
    tx = W * 0.78
    p.rect(tx, gy - H * 0.3, W * 0.14, H * 0.12, pal["wood"], shade_side=1)
    for k in (0.02, 0.11):
        p.line([(tx + W * k, gy - H * 0.18), (tx + W * k, gy - H * 0.08)], 1.0)
    p.line([(W * 0.15, gy - H * 0.08), (W * 0.15, gy - H * 0.3)], 0.9)


def _basement(p, W, H, gy, seed, spec):
    pal = p.pal
    p.rect(0, 0, W, gy, pal["concrete"], contour=False)
    for r in range(6):
        for c in range(5):
            x = W * (c / 5) + (W * 0.1 if r % 2 else 0)
            y = gy * r / 6
            p.line([(x, y), (x + W * 0.18, y)], 0.3, shade(pal["concrete"], 0.8), 0.6)
    _floor(p, W, H, gy, shade(pal["concrete"], 0.75), lines=False)
    for k in range(6):
        y0 = gy - k * H * 0.035
        x0 = W * 0.06 + k * W * 0.045
        p.rect(x0, y0 - H * 0.035, W * 0.22, H * 0.035, pal["wood"], shade_side=1)
    p.line([(0, H * 0.08), (W, H * 0.07)], 1.6, pal["metal"])
    p.line([(W * 0.6, H * 0.075), (W * 0.6, gy)], 1.4, pal["metal"])


def _elevator(p, W, H, gy, seed, spec):
    pal = p.pal
    p.rect(0, 0, W, gy, pal["metal"], contour=False)
    for i in range(1, 4):
        p.line([(W * i / 4, 0), (W * i / 4, gy)], 0.6, shade(pal["metal"], 0.75))
    _floor(p, W, H, gy, "#3c3a3a", lines=False)
    p.rect(W * 0.25, gy * 0.12, W * 0.5, gy * 0.88, shade(pal["metal"], 0.85))
    p.line([(W * 0.5, gy * 0.12), (W * 0.5, gy)], 1.0)
    p.rect(W * 0.08, gy * 0.4, W * 0.06, gy * 0.18, "#2a2d34")
    p.cv.polygon(sketch.rect_pts(W * 0.35, H * 0.01, W * 0.3, H * 0.015)[:-1], fill="#e9e2c4", opacity=0.9)


def _stairwell(p, W, H, gy, seed, spec):
    pal = p.pal
    p.rect(0, 0, W, gy, pal["wall"], contour=False)
    _floor(p, W, H, gy, lines=False)
    for k in range(8):
        x0 = W * 0.45 + k * W * 0.07
        y0 = gy - k * H * 0.045
        p.rect(x0, y0 - H * 0.045, W, H * 0.045, shade(pal["concrete"], 0.95 - k * 0.03), shade_side=0)
    p.line([(W * 0.45, gy - H * 0.08), (W, gy - H * 0.08 - H * 0.045 * 8 * (W * 0.55) / (W * 0.56))], 1.4, pal["metal"])
    p.rect(W * 0.06, gy - H * 0.32, W * 0.2, H * 0.32, shade(pal["wood"], 0.85), shade_side=1)
    p.cv.polygon(sketch.rect_pts(W * 0.11, gy - H * 0.37, W * 0.1, H * 0.03)[:-1], fill="#57c27a", opacity=0.9)


def _parking(p, W, H, gy, seed, spec):
    pal = p.pal
    p.rect(0, 0, W, gy, pal["concrete"], contour=False)
    p.rect(0, 0, W, H * 0.06, shade(pal["concrete"], 0.7))
    for i in range(3):
        p.rect(W * (0.1 + i * 0.35), H * 0.06, W * 0.06, gy - H * 0.06, shade(pal["concrete"], 0.88), shade_side=1)
    _floor(p, W, H, gy, shade(pal["concrete"], 0.7), lines=False)
    for i in range(5):
        x = W * (0.05 + i * 0.22)
        p.line([(x, gy + H * 0.02), (x - W * 0.05, H)], 0.8, "#d7cf9f", 0.6)


def _store(p, W, H, gy, seed, spec):
    pal = p.pal
    p.rect(0, 0, W, gy, pal["wall"], contour=False)
    _floor(p, W, H, gy)
    for k in range(4):
        y = gy - H * (0.05 + k * 0.08)
        p.rect(W * 0.04, y, W * 0.5, H * 0.012, pal["metal"])
        for i in range(6):
            col = ["#b85a4a", "#5c7e6a", "#c99a4a", "#6a7aa0"][(i + k) % 4]
            p.rect(W * (0.05 + i * 0.08), y - H * 0.05, W * 0.06, H * 0.05, col, width=0.6)
    p.rect(W * 0.66, gy - H * 0.12, W * 0.3, H * 0.12, pal["wood"], shade_side=1)


_DRAW = {"blank": _blank, "street": _street, "alley": _alley, "hallway": _hallway, "room": _room, "bedroom": _bedroom,
         "kitchen": _kitchen, "office": _office, "forest": _forest, "road": _road, "rooftop": _rooftop,
         "basement": _basement, "elevator": _elevator, "stairwell": _stairwell, "parking": _parking, "store": _store}


# Places next to each place, in the order a story walks into them (builder.vary_places).
NEIGHBOURS: dict[str, list[tuple[str, str]]] = {
    "bedroom": [("hallway", "the hallway outside the bedroom"), ("room", "the living room")],
    "room": [("kitchen", "the kitchen"), ("hallway", "the hallway"), ("street", "the street outside the house")],
    "kitchen": [("room", "the living room"), ("hallway", "the hallway"), ("store", "the corner shop")],
    "hallway": [("room", "the room at the end of the hallway"), ("stairwell", "the stairwell"), ("street", "the street outside")],
    "office": [("hallway", "the office corridor"), ("elevator", "the office elevator"), ("street", "the street outside the office")],
    "classroom": [("hallway", "the school corridor"), ("field", "the school field")],
    "lab": [("hallway", "the lab corridor"), ("office", "the office next to the lab")],
    "street": [("store", "a shop on the street"), ("alley", "the alley off the street"), ("city", "the city square")],
    "city": [("street", "a side street"), ("rooftop", "a rooftop over the city")],
    "alley": [("street", "the street"), ("parking", "the parking garage")],
    "forest": [("road", "the road through the forest"), ("field", "the meadow past the trees")],
    "field": [("forest", "the edge of the forest"), ("road", "the road beside the field")],
    "beach": [("street", "the seaside street"), ("field", "the grassy dunes")],
    "road": [("forest", "the trees beside the road"), ("parking", "a rest stop parking lot")],
    "basement": [("stairwell", "the basement stairs"), ("hallway", "the hallway upstairs")],
    "elevator": [("hallway", "the hallway outside the elevator"), ("stairwell", "the stairwell")],
    "stairwell": [("hallway", "the hallway"), ("basement", "the basement")],
    "parking": [("elevator", "the parking garage elevator"), ("street", "the street")],
    "store": [("street", "the street outside the shop"), ("parking", "the store parking lot")],
    "rooftop": [("stairwell", "the roof stairwell"), ("city", "the city below")],
}

# Views inside one place, for a story that never leaves it: each view is its own painting, so the frames change
# without the voice and the picture disagreeing about where we are. No time words: the scene's time of day decides.
VIEWS: dict[str, list[str]] = {
    "bedroom": ["the bedroom window", "the bedroom doorway", "the bedroom corner by the closet", "the desk by the bedroom window"],
    "room": ["the living room window", "the living room doorway", "the corner of the living room by the bookshelf"],
    "kitchen": ["the kitchen window over the sink", "the kitchen counter", "the kitchen table by the window"],
    "office": ["the office window over the desks", "the rows of office desks", "the office door to the corridor"],
    "classroom": ["the front of the classroom by the board", "the back of the classroom with shelves"],
    "basement": ["the basement stairs seen from below", "the furnace corner of the basement", "the small high basement window"],
    "hallway": ["the far end of the hallway", "a closed door halfway down the hallway"],
}

# ----------------------------------------------------------------------------------------------- painted places
PAINT_CONTRAST = 0.95      # contrast kept around mid-grey (the prompt already asks for a calm picture)
PAINT_LIFT = {"day": 0.0, "dusk": 4.0, "night": 6.0}   # shadow lift in 0..255


def grade_painting(img: Image.Image, time_of_day: str) -> Image.Image:
    from PIL import ImageFilter
    lift = PAINT_LIFT.get(time_of_day, 0.0)
    lut = []
    for v in range(256):
        x = 128 + (v - 128) * PAINT_CONTRAST
        x = x + lift * (1 - x / 255.0)          # lift darks more than lights
        lut.append(int(max(0, min(255, round(x)))))
    out = img.convert("RGB").point(lut * 3)
    return out.filter(ImageFilter.GaussianBlur(radius=max(0.6, img.width * 0.0008)))
