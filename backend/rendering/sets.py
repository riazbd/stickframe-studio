"""Full-colour cartoon sets drawn in code: the place a scene falls back to when no painting can be had.

Every place is built like a stage set. Rooms are a box seen from the audience: a back wall, side walls running to
one vanishing point, a floor and a strip of ceiling, dressed with furniture that has a front, a top and a side.
Outdoor places are layered from the sky down: far shapes in haze, a middle row, and the ground the cast stands on.
Light comes from somewhere (a window, a lamp, the sun), objects throw contact shadows, and the time of day grades
the whole picture. The same place in one video always looks the same (its look is seeded from the place, not the
scene); two different places, or the same kind of place in another video, get other colours and furniture.

Shared by B1 (bright cartoon) and B4 (night thriller); each passes its own look.
"""
from __future__ import annotations

import math
import random
import zlib

import numpy as np
from PIL import Image

from . import sketch
from .canvas import Canvas, mix, rgb, shade

Pt = tuple[float, float]

INTERIORS = {"blank", "room", "bedroom", "office", "kitchen", "classroom", "hallway", "lab", "store", "basement",
             "elevator", "stairwell", "parking"}
EXTERIORS = {"street", "city", "forest", "field", "beach", "space", "rooftop", "alley", "road"}

LOOKS: dict[str, dict] = {
    "b1": {
        "ink": "#3b2d28", "line": 1.0, "night_mult": (0.70, 0.74, 0.92), "dusk_tint": (1.0, 0.88, 0.76),
        "walls": ["#f4dcb4", "#cfe5d4", "#d6e4f3", "#f3cbb9", "#e6dcf0", "#f6e8a9", "#d9ecec", "#f1d7d7"],
        "accent_walls": ["#5f8fb8", "#d77a61", "#6da77f", "#c9a24a", "#8a6fb0", "#3f7f86"],
        "woods": ["#c48c5a", "#a8754c", "#d6a675", "#8f5f3c"],
        "tiles": ["#ece6da", "#d3dde2", "#e8d8c4", "#d9e4d3"],
        "carpets": ["#8ea8c6", "#c98f8f", "#9db99b", "#c4ab83", "#a59cc7"],
        "fabrics": ["#e07a5f", "#3d8eb9", "#7fb39a", "#f0c27b", "#9c6fb6", "#e9a23b", "#5c7fa8", "#c4566b"],
        "metal": "#aab3bd", "plant": "#5aa35b", "plant2": "#3f8a4d", "glass": "#bfe0f2",
        "sky": {"day": ("#62aee8", "#cdeaf8"), "dusk": ("#5a5aa0", "#f6b47c"), "night": ("#17244a", "#3a4f88")},
        "ground": {"grass": "#8cc867", "grass2": "#6fb257", "sand": "#f1d9a2", "road": "#74787f", "walk": "#d5cfc4",
                   "dirt": "#c79a63", "far": "#a9c6de", "mid": "#9fbfa6"},
        "buildings": ["#e8a07c", "#f2d18b", "#9cc3d9", "#c7a7d6", "#e7c3a5", "#a9cfa5", "#f0b5b5", "#d8d0c0"],
    },
    "b4": {
        "ink": "#15161d", "line": 1.1, "night_mult": (0.86, 0.9, 1.0), "dusk_tint": (1.0, 0.9, 0.82),
        "walls": ["#4a5670", "#56495e", "#4a5a58", "#62554a", "#474b60", "#5a5048"],
        "accent_walls": ["#3c4a66", "#6b3f3c", "#3f5a52", "#5a4a30"],
        "woods": ["#6e5240", "#5a4434", "#7a5a44"],
        "tiles": ["#6c6f78", "#5e6670", "#77706a"],
        "carpets": ["#4e4a66", "#5e3f44", "#3f5550"],
        "fabrics": ["#7a3b3b", "#3b4f6e", "#4f6e5c", "#8a6a3a", "#5a4470", "#6e4a3a"],
        "metal": "#7d8592", "plant": "#3c5e48", "plant2": "#2f4c3c", "glass": "#7f98ad",
        "sky": {"day": ("#7fa8c9", "#cfe0e8"), "dusk": ("#3a3560", "#d0826a"), "night": ("#121a30", "#2b3a5c")},
        "ground": {"grass": "#3f5a44", "grass2": "#344c3a", "sand": "#8a7c62", "road": "#2c313d", "walk": "#4b4f58",
                   "dirt": "#5a4a3a", "far": "#2a3550", "mid": "#33405f"},
        "buildings": ["#3e4a63", "#4a4256", "#3f4f4f", "#55483e", "#424760", "#4f4a44"],
    },
}


def _hex(c) -> str:
    r, g, b = rgb(c)
    return "#%02x%02x%02x" % (r, g, b)


def lit(c, t: float):
    return mix(rgb(c), (255, 255, 255), t)


def dark(c, t: float):
    return shade(c, 1 - t)


OVERCAST = {"rain", "drizzle", "storm", "snow", "fog"}
OVERCAST_SKY = {
    "grey": {"day": ("#8f99a6", "#c5cbd2"), "dusk": ("#6f6876", "#b09ea0"), "night": ("#161a22", "#262b35")},
    "storm": {"day": ("#4c5464", "#7d8592"), "dusk": ("#3e3a48", "#6e6470"), "night": ("#0e1016", "#1c2029")},
    "snow": {"day": ("#aeb7c2", "#e1e5ea"), "dusk": ("#8d8796", "#c9bfc2"), "night": ("#1e2330", "#34394a")},
}


def _snowy(look: dict) -> dict:
    """The same place under snow: the ground goes white, roads and paths a little."""
    lk = dict(look)
    g = dict(look["ground"])
    for k, v in g.items():
        amt = 0.25 if k in ("road",) else 0.62
        g[k] = "#%02x%02x%02x" % mix(rgb(v), (236, 241, 247), amt)
    lk["ground"] = g
    return lk


def place_seed(spec: dict, salt: str = "") -> int:
    """One look per place: the template, the place's words and the view, plus the video's own salt."""
    key = "|".join([str(spec.get("template") or ""), str(spec.get("location") or "").lower(),
                    str(spec.get("view") or "").lower(), salt])
    return zlib.crc32(key.encode())


class Stage:
    def __init__(self, cv: Canvas, W: float, H: float, gy: float, ch: float, seed: int, look: dict, tod: str):
        self.cv, self.W, self.H, self.gy, self.ch = cv, W, H, gy, ch
        self.r = random.Random(seed)
        self.r_sky = random.Random(seed ^ 0x5CA1AB1E)  # weather's own draws: the place itself looks the same in any weather
        self.look, self.tod = look, tod
        self.wx = "clear"  # the weather (rendering/weather.py): a grey sky with no sun under rain, snow or fog
        self.ink = look["ink"]
        self.lw = min(W, H) * 0.0024 * look.get("line", 1.0)
        self.portrait = H > W
        self.lights: list[tuple[float, float, float, tuple, float]] = []  # x, y, radius, colour, strength
        self.sun_dir = -1.0 if self.r.random() < 0.5 else 1.0
        # the room box (filled by shell())
        self.bx0 = self.bx1 = self.cy = self.by = 0.0
        self.vp: Pt = (W / 2, gy)
        self.wall = look["walls"][0]
        self.kb = 0.92  # scale of things standing at the back wall

    # ---- primitives ---------------------------------------------------------------
    def pick(self, seq):
        return seq[self.r.randrange(len(seq))]

    def poly(self, pts, fill, line: float = 1.0, op: float = 1.0):
        if line > 0:
            self.cv.polygon(pts, fill=fill, stroke=self.ink, width=self.lw * line, opacity=op)
        else:
            self.cv.polygon(pts, fill=fill, opacity=op)

    def rect(self, x, y, w, h, fill, line: float = 1.0, op: float = 1.0):
        self.poly([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], fill, line, op)

    def rrect(self, x, y, w, h, r, fill, line: float = 1.0, op: float = 1.0):
        self.poly(sketch.round_rect_pts(x, y, w, h, r)[:-1], fill, line, op)

    def ln(self, pts, w: float = 1.0, color=None, op: float = 1.0):
        self.cv.line(pts, color if color is not None else self.ink, self.lw * w, opacity=op)

    def ell(self, cx, cy, rx, ry, fill, line: float = 1.0, op: float = 1.0):
        if line > 0:
            self.cv.ellipse(cx, cy, rx, ry, fill=fill, stroke=self.ink, width=self.lw * line, opacity=op)
        else:
            self.cv.ellipse(cx, cy, rx, ry, fill=fill, opacity=op)

    def shadow(self, cx, cy, rx, ry, op: float = 0.22):
        self.cv.ellipse(cx, cy, rx, ry, fill=(20, 18, 30), opacity=op)

    def toward(self, p: Pt, d: float) -> Pt:
        return (p[0] + (self.vp[0] - p[0]) * d, p[1] + (self.vp[1] - p[1]) * d)

    def light(self, x, y, radius, color, strength: float = 0.5):
        self.lights.append((x, y, radius, rgb(color), strength))

    def box(self, x, base, w, h, d, fill, top=None, side=None, line: float = 1.0):
        """A box standing on the floor, front face toward us; we see its top (below eye level) and the side that
        faces the vanishing point. d is how deep it runs toward the vanishing point (0..1)."""
        f = [(x, base - h), (x + w, base - h), (x + w, base), (x, base)]
        topc = top if top is not None else lit(fill, 0.18)
        sidec = side if side is not None else shade(fill, 0.78)
        if d > 0:
            vx = self.vp[0]
            if x + w < vx:      # right side shows
                s = [f[1], self.toward(f[1], d), self.toward(f[2], d), f[2]]
                self.poly(s, sidec, line)
            elif x > vx:        # left side shows
                s = [f[0], self.toward(f[0], d), self.toward(f[3], d), f[3]]
                self.poly(s, sidec, line)
            if base - h > self.vp[1]:  # top shows below eye level
                t = [f[0], f[1], self.toward(f[1], d), self.toward(f[0], d)]
                self.poly(t, topc, line)
        self.poly(f, fill, line)
        return f

    def floor_quad(self, cx, cy, rw, depth, fill, line: float = 0.8, op: float = 1.0, round_: bool = False):
        """A flat shape lying on the floor (a rug), drawn in perspective."""
        near, far = cy + depth * 0.5, cy - depth * 0.5
        k = 1 - (cy - far) / max(1.0, (cy - self.vp[1])) * 0.6
        pts = [(cx - rw * k, far), (cx + rw * k, far), (cx + rw, near), (cx - rw, near)]
        if round_:
            self.ell(cx, cy, rw * (1 + k) / 2, depth * 0.5, fill, line, op)
        else:
            self.poly(pts, fill, line, op)
        return pts

    # ---- sky and window views ------------------------------------------------------------
    @property
    def overcast(self) -> bool:
        return self.wx in OVERCAST

    def sky_cols(self):
        if self.overcast:
            key = "storm" if self.wx == "storm" else ("snow" if self.wx == "snow" else "grey")
            return OVERCAST_SKY[key].get(self.tod, OVERCAST_SKY[key]["day"])
        return self.look["sky"].get(self.tod, self.look["sky"]["day"])

    def sky(self, y0, y1, x0=None, x1=None):
        x0 = 0 if x0 is None else x0
        x1 = self.W if x1 is None else x1
        top, bot = self.sky_cols()
        n = 24
        for i in range(n):
            ya, yb = y0 + (y1 - y0) * i / n, y0 + (y1 - y0) * (i + 1) / n + 1
            self.cv.polygon([(x0, ya), (x1, ya), (x1, yb), (x0, yb)], fill=mix(rgb(top), rgb(bot), (i + 0.5) / n))

    def clouds(self, y0, y1, n=4, x0=0, x1=None, scale=1.0):
        x1 = self.W if x1 is None else x1
        if self.overcast:  # a low, even cloud cover: many grey banks, no stars
            top = rgb(self.sky_cols()[0])
            for _ in range(n * 3):
                cx, cy = self.r_sky.uniform(x0 - self.W * 0.1, x1 + self.W * 0.1), self.r_sky.uniform(y0, y1)
                s = min(self.W, self.H) * self.r_sky.uniform(0.07, 0.13) * scale
                for dx, dy, rr in ((-1.2, 0.2, 0.8), (-0.4, -0.15, 1.0), (0.5, 0.0, 0.9), (1.2, 0.25, 0.7)):
                    self.cv.ellipse(cx + dx * s, cy + dy * s * 0.7, s * rr, s * rr * 0.5, fill=shade(top, self.r_sky.uniform(0.82, 1.08)),
                                    opacity=0.55)
            return
        if self.tod == "night":
            for _ in range(int(40 * (x1 - x0) / self.W)):
                sx, sy = self.r.uniform(x0, x1), self.r.uniform(y0, y1)
                rr = self.r.uniform(0.6, 1.6) * self.lw
                self.cv.ellipse(sx, sy, rr, rr, fill="#fff6d8", opacity=self.r.uniform(0.5, 0.95))
            return
        col = (255, 255, 255) if self.tod == "day" else (255, 214, 190)
        for _ in range(n):
            cx, cy = self.r.uniform(x0, x1), self.r.uniform(y0, y1)
            s = min(self.W, self.H) * self.r.uniform(0.05, 0.09) * scale
            puffs = [(-1.1, 0.25, 0.7), (-0.4, -0.2, 0.95), (0.45, -0.05, 0.85), (1.1, 0.3, 0.6), (0, 0.35, 0.9)]
            for dx, dy, rr in puffs:
                self.cv.ellipse(cx + dx * s, cy + dy * s * 0.8 + s * 0.12, s * rr, s * rr * 0.62, fill=shade(col, 0.9), opacity=0.9)
            for dx, dy, rr in puffs:
                self.cv.ellipse(cx + dx * s, cy + dy * s * 0.8, s * rr, s * rr * 0.62, fill=col, opacity=0.96)

    def sun_moon(self, x, y, r):
        if self.overcast:
            return
        if self.tod == "night":
            self.cv.ellipse(x, y, r * 1.9, r * 1.9, fill="#f6f0d0", opacity=0.12)
            self.cv.ellipse(x, y, r, r, fill="#f4efd6")
            self.cv.ellipse(x + r * 0.35, y - r * 0.2, r * 0.22, r * 0.22, fill="#ddd6b8")
            self.cv.ellipse(x - r * 0.3, y + r * 0.3, r * 0.15, r * 0.15, fill="#ddd6b8")
        elif self.tod == "dusk":
            self.cv.ellipse(x, y, r * 2.2, r * 2.2, fill="#ffd08a", opacity=0.22)
            self.cv.ellipse(x, y, r * 1.2, r * 1.2, fill="#ffb066")
        else:
            self.cv.ellipse(x, y, r * 2.0, r * 2.0, fill="#fff3b0", opacity=0.25)
            self.cv.ellipse(x, y, r, r, fill="#ffe27a")

    def view(self, x, y, w, h, kind: str = "town"):
        """What is seen through a window: sky, then far roofs or treetops."""
        self.sky(y, y + h, x, x + w)
        if self.tod == "night":
            for _ in range(6):
                self.cv.ellipse(self.r.uniform(x, x + w), self.r.uniform(y, y + h * 0.5), self.lw * 0.8, self.lw * 0.8,
                                fill="#fff6d8", opacity=0.8)
        else:
            cx = x + w * self.r.uniform(0.2, 0.8)
            for dx in (-0.12, 0.0, 0.1):
                self.cv.ellipse(cx + dx * w, y + h * 0.28, w * 0.13, h * 0.07, fill=(255, 255, 255), opacity=0.85)
        base = y + h
        far = mix(rgb(self.look["ground"]["far"]), rgb(self.sky_cols()[1]), 0.35)
        if kind == "trees":
            for i in range(7):
                tx = x + w * (i / 6)
                self.cv.ellipse(tx, base - h * 0.18, w * 0.13, h * 0.22, fill=self.look["plant2"])
            for i in range(5):
                tx = x + w * (0.1 + i / 4.4)
                self.cv.ellipse(tx, base - h * 0.06, w * 0.12, h * 0.16, fill=self.look["plant"])
        else:
            xx = x
            i = 0
            while xx < x + w:
                bw = w * self.r.uniform(0.14, 0.26)
                bh = h * self.r.uniform(0.18, 0.46)
                self.cv.polygon([(xx, base), (xx, base - bh), (xx + bw, base - bh), (xx + bw, base)], fill=shade(far, 1.0 - 0.06 * (i % 3)))
                if self.tod != "day":
                    for k in range(3):
                        if self.r.random() < 0.5:
                            wy = base - bh + bh * (0.2 + k * 0.25)
                            self.cv.polygon(sketch.rect_pts(xx + bw * 0.3, wy, bw * 0.18, bh * 0.08)[:-1], fill="#f6cf7a", opacity=0.9)
                xx += bw
                i += 1

    def window(self, x, y, w, h, frame=None, curtains=True, kind="town", panes=(2, 2)):
        frame = frame or lit(self.pick(self.look["woods"]), 0.35)
        fw = min(w, h) * 0.07
        self.rect(x - fw, y - fw, w + 2 * fw, h + 2 * fw, frame)
        self.view(x, y, w, h, kind)
        self.ln([(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)], 1.0)
        for i in range(1, panes[0]):
            self.rect(x + w * i / panes[0] - fw * 0.3, y, fw * 0.6, h, frame, 0.6)
        for j in range(1, panes[1]):
            self.rect(x, y + h * j / panes[1] - fw * 0.3, w, fw * 0.6, frame, 0.6)
        # glass shine
        self.cv.polygon([(x + w * 0.12, y + h * 0.9), (x + w * 0.28, y + h * 0.1), (x + w * 0.36, y + h * 0.1), (x + w * 0.2, y + h * 0.9)],
                        fill=(255, 255, 255), opacity=0.18)
        self.rect(x - fw * 2, y + h + fw * 0.6, w + fw * 4, fw * 1.4, lit(frame, 0.15))  # sill
        if curtains:
            col = self.pick(self.look["fabrics"])
            cw = w * 0.26
            for side in (-1, 1):
                cx0 = x - fw * 2.5 if side < 0 else x + w + fw * 2.5 - cw
                pts = [(cx0, y - fw * 2.6), (cx0 + cw, y - fw * 2.6), (cx0 + cw + side * -cw * 0.08, y + h + fw * 3),
                       (cx0 + side * -cw * 0.1, y + h + fw * 3.2)]
                self.poly(pts, col)
                for k in (0.3, 0.62):
                    fx = cx0 + cw * k
                    self.ln([(fx, y - fw * 2), (fx + side * -cw * 0.03, y + h + fw * 2.8)], 0.6, shade(col, 0.7))
            self.rect(x - fw * 3.5, y - fw * 3.2, w + fw * 7, fw * 0.9, shade(self.look["metal"], 0.8), 0.7)  # rod
        # daylight falls through it onto the floor
        if self.tod != "night":
            col = (255, 246, 210) if self.tod == "day" else (255, 200, 150)
            self.light(x + w / 2, y + h / 2, max(w, h) * 1.4, col, 0.28)
            if self.by:
                sx = (self.sun_dir) * w * 0.5
                fl = [(x + sx, self.by + (self.H - self.by) * 0.08), (x + w + sx, self.by + (self.H - self.by) * 0.08),
                      (x + w + sx * 2.6, self.by + (self.H - self.by) * 0.55), (x + sx * 2.6, self.by + (self.H - self.by) * 0.55)]
                self.cv.polygon(fl, fill=col, opacity=0.16 if self.tod == "day" else 0.12)

    # ---- the room box -----------------------------------------------------------------
    def shell(self, wall=None, floor: str = "", ceiling=None, frame: str = ""):
        W, H, gy, ch = self.W, self.H, self.gy, self.ch
        self.by = gy - ch * 0.17
        self.cy = max(H * 0.06, self.by - ch * (1.62 if not self.portrait else 1.72) * self.kb)
        frame = frame or self.pick(["box", "box", "box", "corner_l", "corner_r", "flat"])
        if self.portrait:
            m = W * self.r.uniform(0.07, 0.12)
        else:
            m = W * self.r.uniform(0.11, 0.17)
        self.bx0, self.bx1 = m, W - m
        if frame == "corner_l":
            self.bx0 = W * (0.22 if self.portrait else 0.3)
            self.bx1 = W + 2
        elif frame == "corner_r":
            self.bx0 = -2
            self.bx1 = W * (0.78 if self.portrait else 0.7)
        elif frame == "flat":
            self.bx0, self.bx1 = -2, W + 2
        eye = self.by - ch * 0.62 * self.kb
        vx = (self.bx0 + self.bx1) / 2 + W * self.r.uniform(-0.06, 0.06)
        if frame == "corner_l":
            vx = self.bx0 + W * 0.25
        if frame == "corner_r":
            vx = self.bx1 - W * 0.25
        self.vp = (vx, eye)
        self.frame = frame
        wall = wall or self.pick(self.look["walls"])
        self.wall = wall
        side_l, side_r = shade(wall, 0.84), shade(wall, 0.78)
        ceil = ceiling or lit(wall, 0.45)

        def at_x(p: Pt, x: float) -> float:
            # where the line from the vanishing point through p crosses the vertical x
            dx = p[0] - self.vp[0]
            if abs(dx) < 1e-6:
                return p[1]
            return self.vp[1] + (p[1] - self.vp[1]) * (x - self.vp[0]) / dx

        tl, bl = (self.bx0, self.cy), (self.bx0, self.by)
        tr, br = (self.bx1, self.cy), (self.bx1, self.by)
        ylt, ylb = at_x(tl, 0), at_x(bl, 0)
        yrt, yrb = at_x(tr, W), at_x(br, W)
        # ceiling, back wall, side walls, floor
        self.cv.polygon([(0, 0), (W, 0), (W, yrt), tr, tl, (0, ylt)], fill=ceil)
        self.cv.polygon([tl, tr, br, bl], fill=wall)
        if self.bx0 > 0:
            self.cv.polygon([(0, ylt), tl, bl, (0, ylb)], fill=side_l)
        if self.bx1 < W:
            self.cv.polygon([tr, (W, yrt), (W, yrb), br], fill=side_r)
        floor = floor or self.pick(["wood", "wood", "tiles", "carpet"])
        self.floor_kind = floor
        fcol = {"wood": self.pick(self.look["woods"]), "tiles": self.pick(self.look["tiles"]),
                "carpet": self.pick(self.look["carpets"]), "concrete": "#9a9a98"}.get(floor, floor)
        if floor == "concrete":
            fcol = mix(rgb(self.look["metal"]), (120, 120, 120), 0.4)
        self.fcol = fcol
        fl = [(0, ylb), bl, br, (W, yrb), (W, H + 2), (0, H + 2)]
        self.cv.polygon(fl, fill=fcol)
        # floor detail
        if floor in ("wood", "tiles"):
            n = 9 if floor == "wood" else 7
            for i in range(-n, n + 1):
                bx = self.vp[0] + (self.bx1 - self.bx0) / (2 * n) * i * 1.0
                if bx < self.bx0 - 1 or bx > self.bx1 + 1:
                    continue
                p0 = (bx, self.by)
                t = (H - self.vp[1]) / max(1.0, self.by - self.vp[1])
                p1 = (self.vp[0] + (bx - self.vp[0]) * t, H)
                self.ln([p0, p1], 0.5, shade(fcol, 0.8), 0.8)
            rows = 7 if floor == "tiles" else 12
            for j in range(1, rows):
                y = self.by + (H - self.by) * (j / rows) ** 1.5
                if floor == "tiles":
                    self.ln([(0, y), (W, y)], 0.5, shade(fcol, 0.82), 0.8)
                else:
                    for k in range(-6, 7):
                        if (j + k) % 3 == 0:
                            xx = self.vp[0] + k * (W / 6) * (y - self.vp[1]) / max(1, self.by - self.vp[1]) * 0.18
                            self.ln([(xx - W * 0.03, y), (xx + W * 0.03, y)], 0.4, shade(fcol, 0.78), 0.6)
        elif floor == "carpet":
            for _ in range(80):
                x = self.r.uniform(0, W)
                y = self.r.uniform(self.by, H)
                self.cv.ellipse(x, y, self.lw * 0.7, self.lw * 0.4, fill=shade(fcol, 0.88), opacity=0.5)
        elif floor == "concrete":
            for _ in range(10):
                x, y = self.r.uniform(0, W), self.r.uniform(self.by, H)
                self.cv.ellipse(x, y, W * 0.05, H * 0.01, fill=shade(fcol, 0.9), opacity=0.35)
        # wall finish
        finish = self.pick(["plain", "stripes", "wainscot", "plain", "dots", "accent"])
        self.finish = finish
        ww = self.bx1 - self.bx0
        wh = self.by - self.cy
        if finish == "stripes":
            n = int(ww / (W * 0.045))
            for i in range(n):
                if i % 2:
                    x = self.bx0 + ww * i / n
                    self.cv.polygon([(x, self.cy), (x + ww / n, self.cy), (x + ww / n, self.by), (x, self.by)], fill=shade(wall, 0.95))
        elif finish == "dots":
            for i in range(int(ww / (W * 0.06))):
                for j in range(int(wh / (W * 0.06))):
                    x = self.bx0 + (i + 0.5 + 0.5 * (j % 2)) * W * 0.06
                    y = self.cy + (j + 0.5) * W * 0.06
                    if x < self.bx1:
                        self.cv.ellipse(x, y, W * 0.006, W * 0.006, fill=shade(wall, 0.9))
        elif finish == "wainscot":
            yw = self.by - wh * 0.36
            lower = shade(lit(self.pick(self.look["accent_walls"]), 0.25), 1.0)
            self.cv.polygon([(self.bx0, yw), (self.bx1, yw), (self.bx1, self.by), (self.bx0, self.by)], fill=lower)
            n = max(3, int(ww / (W * 0.16)))
            for i in range(n):
                px = self.bx0 + ww * (i + 0.12) / n
                self.ln(sketch.rect_pts(px, yw + wh * 0.06, ww / n * 0.76, wh * 0.22), 0.5, shade(lower, 0.8))
            self.rect(self.bx0, yw - wh * 0.015, ww, wh * 0.03, lit(lower, 0.3), 0.8)
        elif finish == "accent":
            col = self.pick(self.look["accent_walls"])
            a0 = self.bx0 + ww * self.r.choice([0.0, 0.5])
            self.cv.polygon([(a0, self.cy), (a0 + ww * 0.5, self.cy), (a0 + ww * 0.5, self.by), (a0, self.by)], fill=lit(col, 0.35))
        # light falls off toward the top of the wall
        for i in range(6):
            y0 = self.cy + wh * i / 14
            self.cv.polygon([(self.bx0, y0), (self.bx1, y0), (self.bx1, y0 + wh / 14 + 1), (self.bx0, y0 + wh / 14 + 1)],
                            fill=(20, 20, 40), opacity=0.05 * (6 - i) / 6)
        # skirting, crown line, the room's edges
        sk = ch * 0.05 * self.kb
        skc = lit(wall, 0.6)
        self.cv.polygon([(self.bx0, self.by - sk), (self.bx1, self.by - sk), (self.bx1, self.by), (self.bx0, self.by)], fill=skc)
        self.ln([(self.bx0, self.by - sk), (self.bx1, self.by - sk)], 0.6)
        if self.bx0 > 0:
            self.cv.polygon([(0, ylb - sk * 1.6), (self.bx0, self.by - sk), bl, (0, ylb)], fill=shade(skc, 0.88))
        if self.bx1 < W:
            self.cv.polygon([(self.bx1, self.by - sk), (W, yrb - sk * 1.6), (W, yrb), br], fill=shade(skc, 0.84))
        self.ln([tl, tr], 1.0)
        self.ln([bl, br], 1.1)
        if self.bx0 > 0:
            self.ln([tl, bl], 1.0)
            self.ln([(0, ylt), tl], 1.0)
            self.ln([(0, ylb), bl], 1.0)
        if self.bx1 < W:
            self.ln([tr, br], 1.0)
            self.ln([tr, (W, yrt)], 1.0)
            self.ln([br, (W, yrb)], 1.0)
        # ceiling light
        if self.r.random() < 0.6:
            lx = self.vp[0]
            ly = self.cy * 0.55
            self.ell(lx, ly, W * 0.06, H * 0.012 if self.portrait else H * 0.02, lit(self.look["metal"], 0.5), 0.8)
            if self.tod == "night":
                self.light(lx, ly + H * 0.02, max(W, H) * 0.5, (255, 226, 170), 0.35)

    def side_wall_x(self, side: int, t: float, y_at_back: float) -> Pt:
        """A point on a side wall: t=0 at the back corner, 1 at the frame edge."""
        p = (self.bx0 if side < 0 else self.bx1, y_at_back)
        x = p[0] * (1 - t) + (0 if side < 0 else self.W) * t
        dx = p[0] - self.vp[0]
        y = self.vp[1] + (p[1] - self.vp[1]) * (x - self.vp[0]) / dx if abs(dx) > 1e-6 else p[1]
        return (x, y)

    def slots(self, n: int, lo: float = 0.04, hi: float = 0.96) -> list[float]:
        ww = self.bx1 - self.bx0
        x0, x1 = max(self.bx0, 0) + ww * lo, min(self.bx1, self.W) - ww * (1 - hi)
        return [x0 + (x1 - x0) * (i + 0.5) / n for i in range(n)]

    # ---- furniture (sizes in character heights at the back wall) ------------------------------
    @property
    def u(self) -> float:
        return self.ch * self.kb

    def frame_art(self, x, y, w, h):
        frame = self.pick([self.pick(self.look["woods"]), "#2f2f38", "#f2efe6", "#c9a24a"])
        self.rect(x, y, w, h, frame)
        ix, iy, iw, ih = x + w * 0.1, y + h * 0.1, w * 0.8, h * 0.8
        kind = self.r.randrange(4)
        if kind == 0:   # hills and sun
            self.cv.polygon(sketch.rect_pts(ix, iy, iw, ih)[:-1], fill="#bfe3f3")
            self.cv.ellipse(ix + iw * 0.75, iy + ih * 0.3, iw * 0.1, iw * 0.1, fill="#ffd36b")
            self.cv.polygon([(ix, iy + ih), (ix + iw * 0.35, iy + ih * 0.45), (ix + iw * 0.7, iy + ih)], fill="#7fbf7a")
            self.cv.polygon([(ix + iw * 0.4, iy + ih), (ix + iw * 0.75, iy + ih * 0.55), (ix + iw, iy + ih * 0.8), (ix + iw, iy + ih)], fill="#5aa35b")
        elif kind == 1:  # abstract blocks
            self.cv.polygon(sketch.rect_pts(ix, iy, iw, ih)[:-1], fill="#f4efe3")
            for c, (a, b, cw, chh) in zip(self.look["fabrics"][:3], ((0.1, 0.1, 0.5, 0.45), (0.45, 0.4, 0.45, 0.5), (0.15, 0.6, 0.25, 0.3))):
                self.cv.polygon(sketch.rect_pts(ix + iw * a, iy + ih * b, iw * cw, ih * chh)[:-1], fill=c)
        elif kind == 2:  # sea and boat
            self.cv.polygon(sketch.rect_pts(ix, iy, iw, ih * 0.55)[:-1], fill="#f8d9a8")
            self.cv.polygon(sketch.rect_pts(ix, iy + ih * 0.55, iw, ih * 0.45)[:-1], fill="#4c8fbf")
            self.cv.polygon([(ix + iw * 0.4, iy + ih * 0.55), (ix + iw * 0.5, iy + ih * 0.2), (ix + iw * 0.5, iy + ih * 0.55)], fill="#ffffff")
        else:            # a portrait silhouette
            self.cv.polygon(sketch.rect_pts(ix, iy, iw, ih)[:-1], fill=lit(self.pick(self.look["accent_walls"]), 0.3))
            self.cv.ellipse(ix + iw / 2, iy + ih * 0.42, iw * 0.18, ih * 0.2, fill="#3a3030")
            self.cv.ellipse(ix + iw / 2, iy + ih * 1.0, iw * 0.34, ih * 0.32, fill="#3a3030")
        self.ln(sketch.rect_pts(ix, iy, iw, ih), 0.6)

    def plant(self, x, base, s=1.0):
        u = self.u * s
        pot = self.pick(["#d9774f", "#f2efe6", "#5c7fa8", "#c9a24a"])
        self.shadow(x, base, u * 0.14, u * 0.025)
        for i, (dx, hh, w) in enumerate(((-0.12, 0.55, 0.1), (0.1, 0.6, 0.11), (0.0, 0.72, 0.12), (-0.05, 0.45, 0.13), (0.14, 0.42, 0.1))):
            col = self.look["plant"] if i % 2 else self.look["plant2"]
            self.ell(x + dx * u, base - u * 0.2 - hh * u * 0.5, w * u, hh * u * 0.36, col, 0.7)
            self.ln([(x + dx * u * 0.4, base - u * 0.2), (x + dx * u, base - u * 0.2 - hh * u * 0.5)], 0.5, shade(col, 0.7))
        self.poly([(x - u * 0.11, base - u * 0.22), (x + u * 0.11, base - u * 0.22), (x + u * 0.085, base), (x - u * 0.085, base)], pot)
        self.rect(x - u * 0.125, base - u * 0.25, u * 0.25, u * 0.04, lit(pot, 0.15), 0.8)

    def floor_lamp(self, x, base, s=1.0, on=None):
        u = self.u * s
        on = (self.tod != "day") if on is None else on
        self.shadow(x, base, u * 0.12, u * 0.02)
        self.ell(x, base - u * 0.01, u * 0.1, u * 0.02, shade(self.look["metal"], 0.7), 0.7)
        self.rect(x - u * 0.012, base - u * 1.05, u * 0.024, u * 1.04, shade(self.look["metal"], 0.75), 0.6)
        shade_col = "#fff1c9" if on else self.pick(["#f2e6c8", "#e9c9a8", "#cfe0e8"])
        self.poly([(x - u * 0.13, base - u * 0.98), (x + u * 0.13, base - u * 0.98), (x + u * 0.09, base - u * 1.22), (x - u * 0.09, base - u * 1.22)], shade_col)
        if on:
            self.cv.polygon([(x - u * 0.13, base - u * 0.98), (x + u * 0.13, base - u * 0.98), (x + u * 0.5, base + u * 0.05), (x - u * 0.5, base + u * 0.05)],
                            fill=(255, 230, 160), opacity=0.1)
            self.light(x, base - u * 1.05, u * 1.4, (255, 214, 140), 0.55)

    def table_lamp(self, x, top, s=1.0):
        u = self.u * s
        on = self.tod != "day"
        self.ell(x, top - u * 0.01, u * 0.06, u * 0.012, shade(self.look["metal"], 0.7), 0.6)
        self.rect(x - u * 0.01, top - u * 0.16, u * 0.02, u * 0.15, shade(self.look["metal"], 0.75), 0.5)
        self.poly([(x - u * 0.09, top - u * 0.14), (x + u * 0.09, top - u * 0.14), (x + u * 0.06, top - u * 0.28), (x - u * 0.06, top - u * 0.28)],
                  "#fff1c9" if on else "#f0dfc0")
        if on:
            self.light(x, top - u * 0.2, u * 0.9, (255, 214, 140), 0.5)

    def sofa(self, x, base, w, col=None):
        u = self.u
        col = col or self.pick(self.look["fabrics"])
        self.shadow(x + w / 2, base, w * 0.55, u * 0.04, 0.25)
        d = 0.05
        self.box(x, base - u * 0.05, w, u * 0.48, d * 0.6, shade(col, 0.95))            # back
        self.box(x - u * 0.06, base, w + u * 0.12, u * 0.28, d, col)                     # seat base
        for k in range(2):
            cx = x + w * (0.02 + k * 0.49)
            self.rrect(cx, base - u * 0.4, w * 0.47, u * 0.14, u * 0.04, lit(col, 0.12), 0.8)
        for side in (0, 1):
            ax = x - u * 0.1 if side == 0 else x + w - u * 0.02
            self.rrect(ax, base - u * 0.44, u * 0.12, u * 0.44, u * 0.05, shade(col, 0.9), 0.9)
        for side in (0, 1):
            lx = x + (w * 0.05 if side == 0 else w * 0.92)
            self.rect(lx, base, u * 0.03, u * 0.05, shade(self.look["woods"][0], 0.7), 0.6)
        pc = self.pick(self.look["fabrics"])
        self.rrect(x + w * 0.06, base - u * 0.58, u * 0.2, u * 0.18, u * 0.05, pc, 0.8)

    def armchair(self, x, base, col=None):
        u = self.u
        col = col or self.pick(self.look["fabrics"])
        self.shadow(x + u * 0.25, base, u * 0.32, u * 0.04)
        self.box(x + u * 0.04, base - u * 0.05, u * 0.42, u * 0.5, 0.03, shade(col, 0.95))
        self.box(x, base, u * 0.5, u * 0.26, 0.05, col)
        for ax in (x - u * 0.05, x + u * 0.45):
            self.rrect(ax, base - u * 0.4, u * 0.1, u * 0.4, u * 0.04, shade(col, 0.9), 0.9)

    def coffee_table(self, x, base, w):
        u = self.u
        wood = self.pick(self.look["woods"])
        self.shadow(x + w / 2, base, w * 0.5, u * 0.03)
        for lx in (x + w * 0.06, x + w * 0.9):
            self.rect(lx, base - u * 0.18, u * 0.03, u * 0.18, shade(wood, 0.8), 0.6)
        self.box(x, base - u * 0.17, w, u * 0.04, 0.08, wood)
        self.ell(x + w * 0.3, base - u * 0.23, u * 0.05, u * 0.05, self.pick(self.look["fabrics"]), 0.6)  # mug / bowl
        self.rect(x + w * 0.55, base - u * 0.2, w * 0.25, u * 0.025, lit(self.pick(self.look["fabrics"]), 0.2), 0.6)  # book

    def bookshelf(self, x, base, w, h):
        u = self.u
        wood = self.pick(self.look["woods"])
        self.shadow(x + w / 2, base, w * 0.55, u * 0.03)
        self.box(x, base, w, h, 0.04, wood)
        inner = shade(wood, 0.62)
        rows = max(3, int(h / (u * 0.3)))
        for j in range(rows):
            y0 = base - h + h * j / rows + u * 0.03
            rh = h / rows - u * 0.04
            self.rect(x + w * 0.06, y0, w * 0.88, rh, inner, 0.5)
            bx = x + w * 0.08
            while bx < x + w * 0.88:
                bw = w * self.r.uniform(0.05, 0.1)
                bh = rh * self.r.uniform(0.62, 0.95)
                if self.r.random() < 0.12:
                    bx += bw
                    continue
                col = self.pick(self.look["fabrics"])
                if self.r.random() < 0.15:  # a leaning book
                    self.poly([(bx, y0 + rh), (bx + bw * 0.8, y0 + rh), (bx + bw * 2.0, y0 + rh - bh), (bx + bw * 1.2, y0 + rh - bh)], col, 0.5)
                    bx += bw * 2.2
                    continue
                self.rect(bx, y0 + rh - bh, bw, bh, col, 0.5)
                self.ln([(bx + bw * 0.2, y0 + rh - bh * 0.8), (bx + bw * 0.8, y0 + rh - bh * 0.8)], 0.4, lit(col, 0.4))
                bx += bw

    def tv_unit(self, x, base, w):
        u = self.u
        wood = self.pick(self.look["woods"])
        self.shadow(x + w / 2, base, w * 0.52, u * 0.03)
        self.box(x, base, w, u * 0.3, 0.05, wood)
        for k in range(3):
            self.rect(x + w * (0.04 + k * 0.32), base - u * 0.26, w * 0.28, u * 0.22, lit(wood, 0.08), 0.5)
            self.ell(x + w * (0.18 + k * 0.32), base - u * 0.15, u * 0.012, u * 0.012, shade(wood, 0.6), 0)
        tw, th = w * 0.78, u * 0.42
        tx = x + (w - tw) / 2
        self.rect(tx + tw * 0.45, base - u * 0.36, tw * 0.1, u * 0.06, "#2a2a30", 0.5)
        self.rrect(tx, base - u * 0.36 - th, tw, th, u * 0.02, "#22232a")
        scr = "#3f5f7f" if self.tod == "night" else "#2e3a48"
        self.rect(tx + tw * 0.03, base - u * 0.36 - th * 0.95, tw * 0.94, th * 0.88, scr, 0.4)
        self.cv.polygon([(tx + tw * 0.1, base - u * 0.36 - th * 0.1), (tx + tw * 0.3, base - u * 0.36 - th * 0.9), (tx + tw * 0.4, base - u * 0.36 - th * 0.9),
                         (tx + tw * 0.2, base - u * 0.36 - th * 0.1)], fill=(255, 255, 255), opacity=0.08)
        if self.tod == "night":
            self.light(tx + tw / 2, base - u * 0.55, u * 1.0, (140, 180, 255), 0.3)

    def clock(self, x, y, r):
        self.ell(x, y, r, r, "#f7f3ea", 1.0)
        for k in range(12):
            a = k * math.pi / 6
            self.ln([(x + math.cos(a) * r * 0.75, y + math.sin(a) * r * 0.75), (x + math.cos(a) * r * 0.85, y + math.sin(a) * r * 0.85)], 0.5)
        a1, a2 = self.r.uniform(0, 6.28), self.r.uniform(0, 6.28)
        self.ln([(x, y), (x + math.cos(a1) * r * 0.45, y + math.sin(a1) * r * 0.45)], 1.0)
        self.ln([(x, y), (x + math.cos(a2) * r * 0.7, y + math.sin(a2) * r * 0.7)], 0.7)

    def door(self, x, base, w, h, col=None, open_=False):
        col = col or self.pick(self.look["woods"])
        fr = lit(self.wall, 0.5)
        self.rect(x - w * 0.08, base - h - w * 0.08, w * 1.16, h + w * 0.08, fr, 0.9)
        if open_:
            self.rect(x, base - h, w, h, (40, 36, 44), 0.9)
            self.poly([(x, base - h), (x + w * 0.3, base - h * 0.96), (x + w * 0.3, base - h * 0.04), (x, base)], col, 0.9)
        else:
            self.rect(x, base - h, w, h, col, 0.9)
            for k in range(2):
                self.ln(sketch.rect_pts(x + w * 0.15, base - h + h * (0.08 + k * 0.48), w * 0.7, h * 0.38), 0.5, shade(col, 0.75))
            self.ell(x + w * 0.85, base - h * 0.48, w * 0.04, w * 0.04, "#d8b45a", 0.5)

    def rug(self, cx, cy, rw, depth):
        col = self.pick(self.look["carpets"] + self.look["fabrics"])
        self.floor_quad(cx, cy, rw, depth, col, 0.8, round_=self.r.random() < 0.4)
        self.floor_quad(cx, cy, rw * 0.82, depth * 0.72, lit(col, 0.2), 0.0, 0.6, round_=False) if self.r.random() < 0.5 else None

    def desk(self, x, base, w, monitor=True, laptop=False):
        u = self.u
        wood = self.pick(self.look["woods"] + ["#e8e4dc", "#3a3a42"])
        top = base - u * 0.42
        self.shadow(x + w / 2, base, w * 0.52, u * 0.03)
        self.box(x + w * 0.62, base, w * 0.34, u * 0.38, 0.05, shade(wood, 0.95))   # drawers
        for k in range(3):
            self.ln([(x + w * 0.64, base - u * 0.38 + u * 0.125 * (k + 1)), (x + w * 0.94, base - u * 0.38 + u * 0.125 * (k + 1))], 0.5)
            self.rect(x + w * 0.76, base - u * 0.38 + u * 0.125 * k + u * 0.05, w * 0.1, u * 0.015, shade(wood, 0.6), 0)
        self.rect(x + w * 0.04, top, u * 0.035, u * 0.42, shade(wood, 0.8), 0.6)
        self.box(x, top, w, u * 0.04, 0.09, wood)
        if monitor:
            mw, mh = w * 0.42, u * 0.3
            mx = x + w * 0.22
            self.rect(mx + mw * 0.45, top - u * 0.07, mw * 0.1, u * 0.07, "#2a2a30", 0.5)
            self.rect(mx + mw * 0.3, top - u * 0.015, mw * 0.4, u * 0.015, "#2a2a30", 0.5)
            self.rrect(mx, top - u * 0.07 - mh, mw, mh, u * 0.015, "#25262d")
            scr = "#9ec7e8" if self.tod != "night" else "#7fb2e6"
            self.rect(mx + mw * 0.05, top - u * 0.07 - mh * 0.92, mw * 0.9, mh * 0.82, scr, 0.4)
            for k in range(4):
                self.ln([(mx + mw * 0.12, top - u * 0.07 - mh * (0.78 - k * 0.15)), (mx + mw * (0.55 + 0.1 * (k % 2)), top - u * 0.07 - mh * (0.78 - k * 0.15))], 0.6, "#ffffff", 0.7)
            if self.tod == "night":
                self.light(mx + mw / 2, top - u * 0.2, u * 0.9, (150, 190, 255), 0.35)
        if laptop:
            lx = x + w * 0.66
            self.poly([(lx, top), (lx + w * 0.22, top), (lx + w * 0.2, top - u * 0.16), (lx + w * 0.02, top - u * 0.16)], "#9aa1ab", 0.7)
        self.ell(x + w * 0.1, top - u * 0.04, u * 0.035, u * 0.04, self.pick(self.look["fabrics"]), 0.6)  # mug

    def office_chair(self, x, base):
        u = self.u
        col = self.pick(["#2f3440", "#4a5a7a", "#7a3b3b", "#3b5a4a"])
        self.shadow(x, base, u * 0.2, u * 0.03)
        for dx in (-0.16, 0, 0.16):
            self.ln([(x, base - u * 0.05), (x + dx * u, base)], 1.4, "#2a2a30")
        self.rect(x - u * 0.015, base - u * 0.3, u * 0.03, u * 0.26, "#3a3a42", 0.5)
        self.rrect(x - u * 0.17, base - u * 0.36, u * 0.34, u * 0.08, u * 0.03, col, 0.9)
        self.rrect(x - u * 0.15, base - u * 0.78, u * 0.3, u * 0.38, u * 0.06, col, 0.9)

    def chair(self, x, base, col=None, facing=1):
        u = self.u
        col = col or self.pick(self.look["woods"])
        self.shadow(x, base, u * 0.16, u * 0.025)
        for lx in (-0.13, 0.11):
            self.rect(x + lx * u, base - u * 0.28, u * 0.025, u * 0.28, shade(col, 0.8), 0.5)
        self.box(x - u * 0.15, base - u * 0.27, u * 0.3, u * 0.04, 0.05, col)
        bx = x - u * 0.15 if facing > 0 else x + u * 0.12
        self.rect(bx, base - u * 0.62, u * 0.035, u * 0.36, shade(col, 0.85), 0.6)
        self.rect(bx - (0 if facing > 0 else u * 0.17), base - u * 0.62, u * 0.2, u * 0.1, col, 0.6)

    def bed(self, x, base, w):
        u = self.u
        wood = self.pick(self.look["woods"])
        sheet = self.pick(self.look["fabrics"])
        self.shadow(x + w / 2, base, w * 0.55, u * 0.04)
        self.box(x - u * 0.04, base, u * 0.08, u * 0.75, 0.02, wood)                  # headboard (side)
        self.rrect(x - u * 0.02, base - u * 0.72, w * 0.05 + u * 0.06, u * 0.7, u * 0.04, wood, 0.9)
        self.box(x, base, w, u * 0.28, 0.08, shade(wood, 0.9))
        self.box(x, base - u * 0.2, w, u * 0.12, 0.08, "#f3efe6")                    # mattress
        self.poly([(x + w * 0.3, base - u * 0.33), (x + w, base - u * 0.33), (x + w + u * 0.03, base - u * 0.12), (x + w * 0.28, base - u * 0.12)], sheet, 0.9)
        for k in (0.5, 0.75):
            self.ln([(x + w * k, base - u * 0.32), (x + w * k + u * 0.02, base - u * 0.13)], 0.5, shade(sheet, 0.75))
        self.rrect(x + w * 0.04, base - u * 0.44, w * 0.2, u * 0.13, u * 0.05, "#fbf7ef", 0.8)

    def wardrobe(self, x, base, w, h):
        wood = self.pick(self.look["woods"] + self.look["walls"])
        self.shadow(x + w / 2, base, w * 0.55, self.u * 0.03)
        self.box(x, base, w, h, 0.04, wood)
        self.ln([(x + w / 2, base - h * 0.96), (x + w / 2, base - h * 0.04)], 0.7)
        for side in (-1, 1):
            self.rect(x + w / 2 + side * w * 0.06 - w * 0.01, base - h * 0.55, w * 0.02, h * 0.1, "#d8b45a", 0.5)

    def counter(self, x0, x1, base, top_col=None, col=None):
        u = self.u
        col = col or self.pick(self.look["walls"] + self.look["accent_walls"])
        top_col = top_col or self.pick(["#e8e4dc", "#3a3a42", "#c9b9a4"])
        self.shadow((x0 + x1) / 2, base, (x1 - x0) * 0.52, u * 0.03)
        self.box(x0, base, x1 - x0, u * 0.48, 0.05, col)
        n = max(2, int((x1 - x0) / (u * 0.32)))
        for k in range(n):
            cx = x0 + (x1 - x0) * k / n
            self.rect(cx + u * 0.02, base - u * 0.42, (x1 - x0) / n - u * 0.04, u * 0.38, lit(col, 0.06), 0.5)
            self.rect(cx + (x1 - x0) / n * 0.4, base - u * 0.38, (x1 - x0) / n * 0.2, u * 0.015, self.look["metal"], 0.4)
        self.box(x0 - u * 0.02, base - u * 0.48, x1 - x0 + u * 0.04, u * 0.04, 0.08, top_col)
        return base - u * 0.52

    def upper_cabinets(self, x0, x1, y, col):
        u = self.u
        n = max(2, int((x1 - x0) / (u * 0.32)))
        self.rect(x0, y, x1 - x0, u * 0.36, col)
        for k in range(n):
            cx = x0 + (x1 - x0) * k / n
            self.rect(cx + u * 0.02, y + u * 0.02, (x1 - x0) / n - u * 0.04, u * 0.32, lit(col, 0.06), 0.5)
            self.rect(cx + (x1 - x0) / n * 0.45, y + u * 0.27, (x1 - x0) / n * 0.1, u * 0.04, self.look["metal"], 0.4)
        self.ln([(x0, y + u * 0.36), (x1, y + u * 0.36)], 1.0)

    def fridge(self, x, base):
        u = self.u
        col = self.pick(["#e9ecef", "#cfd8dc", "#f2e3c6", "#9fc2d6"])
        self.shadow(x + u * 0.25, base, u * 0.32, u * 0.03)
        self.box(x, base, u * 0.5, u * 1.25, 0.05, col)
        self.ln([(x, base - u * 0.8), (x + u * 0.5, base - u * 0.8)], 0.9)
        for y0, y1 in ((base - u * 1.12, base - u * 0.9), (base - u * 0.72, base - u * 0.4)):
            self.rrect(x + u * 0.42, y0, u * 0.03, y1 - y0, u * 0.012, self.look["metal"], 0.5)
        for k, c in enumerate(self.look["fabrics"][:3]):  # magnets and a note
            self.rect(x + u * (0.08 + k * 0.09), base - u * (0.7 - k * 0.04), u * 0.06, u * 0.07, c, 0.4)

    def stove(self, x, base):
        u = self.u
        self.box(x, base, u * 0.5, u * 0.48, 0.05, "#e9ecef")
        self.rect(x + u * 0.06, base - u * 0.36, u * 0.38, u * 0.26, "#2a2a30", 0.6)
        self.rect(x + u * 0.1, base - u * 0.32, u * 0.3, u * 0.17, "#4a3a3a" if self.tod != "night" else "#7a4a2a", 0.4)
        for k in range(3):
            self.ell(x + u * (0.12 + k * 0.13), base - u * 0.43, u * 0.025, u * 0.02, "#2a2a30", 0.4)
        self.box(x - u * 0.01, base - u * 0.48, u * 0.52, u * 0.03, 0.08, "#2a2a30")
        self.ell(x + u * 0.16, base - u * 0.54, u * 0.11, u * 0.03, "#7a8592", 0.6)    # pot
        self.rect(x + u * 0.07, base - u * 0.64, u * 0.18, u * 0.1, "#9aa5b2", 0.7)
        self.poly([(x - u * 0.05, base - u * 1.25), (x + u * 0.55, base - u * 1.25), (x + u * 0.45, base - u * 1.05), (x + u * 0.05, base - u * 1.05)], "#cfd4da")  # hood

    def whiteboard(self, x, y, w, h, chalk=False):
        self.rect(x - w * 0.02, y - w * 0.02, w * 1.04, h + w * 0.04, "#9aa1ab" if not chalk else self.pick(self.look["woods"]))
        self.rect(x, y, w, h, "#2f4f3f" if chalk else "#fbfbf8", 0.7)
        ink = "#f2f2ea" if chalk else self.pick(["#3d6fb6", "#c4463c", "#2f7f4f"])
        for k in range(4):
            yy = y + h * (0.18 + k * 0.18)
            self.ln([(x + w * 0.08, yy), (x + w * (0.4 + 0.3 * self.r.random()), yy)], 0.9, ink, 0.85)
        self.ln([(x + w * 0.7, y + h * 0.75), (x + w * 0.78, y + h * 0.45), (x + w * 0.86, y + h * 0.6), (x + w * 0.93, y + h * 0.25)], 1.0, ink, 0.85)
        self.rect(x, y + h, w, h * 0.04, "#9aa1ab", 0.6)

    def shelf_unit(self, x, base, w, h, goods=True):
        u = self.u
        self.shadow(x + w / 2, base, w * 0.55, u * 0.03)
        self.box(x, base, w, h, 0.05, "#d8dde2")
        rows = max(3, int(h / (u * 0.28)))
        for j in range(rows):
            y0 = base - h + h * j / rows
            self.rect(x + w * 0.03, y0 + h / rows - u * 0.03, w * 0.94, u * 0.03, "#b6bec6", 0.5)
            if not goods:
                continue
            gx = x + w * 0.05
            col = self.pick(self.look["fabrics"] + ["#f2efe6", "#f3c94f"])
            while gx < x + w * 0.9:
                gw = w * self.r.uniform(0.06, 0.1)
                gh = (h / rows - u * 0.06) * self.r.uniform(0.55, 0.9)
                if self.r.random() < 0.25:
                    col = self.pick(self.look["fabrics"] + ["#f2efe6", "#f3c94f"])
                if self.r.random() < 0.3:
                    self.rrect(gx, y0 + h / rows - u * 0.03 - gh, gw, gh, gw * 0.3, col, 0.5)
                else:
                    self.rect(gx, y0 + h / rows - u * 0.03 - gh, gw, gh, col, 0.5)
                    self.rect(gx + gw * 0.15, y0 + h / rows - u * 0.03 - gh * 0.7, gw * 0.7, gh * 0.25, "#ffffff", 0, 0.6)
                gx += gw + w * 0.01


# ---------------------------------------------------------------------------- interiors
def _blank(s: Stage):
    """A photo-studio backdrop: a soft sweep from wall to floor and one pool of light."""
    W, H = s.W, s.H
    col = s.pick(s.look["walls"])
    top, bot = lit(col, 0.2), shade(col, 0.9)
    n = 30
    y_floor = s.gy - s.ch * 0.1
    for i in range(n):
        y0, y1 = H * i / n, H * (i + 1) / n + 1
        t = i / n
        c = mix(rgb(top), rgb(col), min(1, t / (y_floor / H))) if y0 < y_floor else mix(rgb(col), rgb(bot), (y0 - y_floor) / (H - y_floor))
        s.cv.polygon([(0, y0), (W, y0), (W, y1), (0, y1)], fill=c)
    s.shadow(W / 2, s.gy, W * 0.35, s.ch * 0.06, 0.1)
    s.light(W / 2, s.gy - s.ch * 0.6, max(W, H) * 0.6, (255, 250, 235), 0.3)


def _living(s: Stage, variant: str = ""):
    s.shell()
    u, by = s.u, s.by
    ww = s.bx1 - s.bx0
    left = s.r.random() < 0.5
    win_w = min(ww * 0.34, u * 0.9)
    win_h = u * 0.7
    wx = (s.bx0 if s.bx0 > 0 else 0) + ww * (0.12 if left else 0.56)
    wx = min(wx, s.W - win_w - u * 0.2)
    wy = by - u * 1.22
    s.window(wx, wy, win_w, win_h, kind=s.pick(["town", "trees"]))
    other = (wx + win_w + u * 0.25) if left else (s.bx0 if s.bx0 > 0 else 0) + ww * 0.06
    # wall art over the sofa side
    aw = u * 0.34
    s.frame_art(other + u * 0.05, by - u * 1.2, aw, aw * 0.78)
    if s.r.random() < 0.6:
        s.frame_art(other + u * 0.05 + aw * 1.2, by - u * 1.1, aw * 0.6, aw * 0.75)
    else:
        s.clock(other + u * 0.05 + aw * 1.5, by - u * 1.0, u * 0.1)
    # furniture along the back wall
    sofa_w = min(u * 1.25, ww * 0.42)
    sx = other + u * 0.05 if not left else max(other, wx + win_w + u * 0.2)
    sx = min(sx, (s.bx1 if s.bx1 < s.W else s.W) - sofa_w - u * 0.15)
    if variant != "nosofa":
        s.sofa(sx, by + u * 0.02, sofa_w)
    under_win = wx + win_w / 2
    pick = s.r.randrange(3)
    if pick == 0:
        s.bookshelf(under_win - u * 0.3, by + u * 0.01, u * 0.6, u * 0.55)
        s.plant(under_win + u * 0.3, by + u * 0.02, 0.8)
    elif pick == 1:
        s.tv_unit(under_win - u * 0.4, by + u * 0.01, u * 0.8)
    else:
        s.armchair(under_win - u * 0.25, by + u * 0.02)
        s.table_lamp(under_win + u * 0.42, by - u * 0.28)
        s.box(under_win + u * 0.32, by + u * 0.01, u * 0.2, u * 0.28, 0.05, s.pick(s.look["woods"]))
    edge = (s.bx1 if s.bx1 < s.W else s.W) - u * 0.2
    if left:
        s.floor_lamp(edge, by + u * 0.02) if s.r.random() < 0.6 else s.plant(edge, by + u * 0.02)
    else:
        s.floor_lamp(max(s.bx0, 0) + u * 0.2, by + u * 0.02) if s.r.random() < 0.6 else s.plant(max(s.bx0, 0) + u * 0.22, by + u * 0.02)
    # a rug where the cast stands, and a near plant in the corner
    s.rug(s.W / 2, s.gy - s.ch * 0.02, s.W * (0.3 if s.portrait else 0.22), (s.H - s.by) * 0.32)
    if variant != "nosofa":
        s.coffee_table(s.W / 2 + (s.W * 0.18 if left else -s.W * 0.18) - u * 0.3, by + (s.gy - by) * 0.45, u * 0.6)
    if s.r.random() < 0.5:
        side = s.pick([-1, 1])
        s.plant(s.W * (0.05 if side < 0 else 0.95), s.H * 0.99, 1.5)


def _room(s):
    _living(s)


def _bedroom(s: Stage):
    s.shell(floor=s.pick(["wood", "carpet"]))
    u, by = s.u, s.by
    ww = s.bx1 - s.bx0
    left = s.r.random() < 0.5
    x0 = max(s.bx0, 0)
    x1 = min(s.bx1, s.W)
    bed_w = min(u * 1.5, ww * 0.5)
    bx = x0 + u * 0.15 if left else x1 - bed_w - u * 0.15
    win_w = min(u * 0.7, ww * 0.28)
    wx = (bx + bed_w + u * 0.35) if left else (bx - win_w - u * 0.45)
    s.window(wx, by - u * 1.22, win_w, u * 0.72, kind=s.pick(["town", "trees"]))
    s.frame_art(bx + bed_w * 0.3, by - u * 1.15, u * 0.4, u * 0.3)
    s.bed(bx if left else bx, by + u * 0.03, bed_w)
    nx = bx + bed_w + u * 0.05 if left else bx - u * 0.3
    s.box(nx, by + u * 0.02, u * 0.26, u * 0.3, 0.05, s.pick(s.look["woods"]))
    s.table_lamp(nx + u * 0.13, by - u * 0.28)
    wr = x1 - u * 0.75 if left else x0 + u * 0.15
    s.wardrobe(wr, by + u * 0.01, u * 0.6, u * 1.15)
    s.rug(s.W / 2, s.gy, s.W * 0.25, (s.H - s.by) * 0.28)


def _office(s: Stage):
    s.shell(floor=s.pick(["carpet", "tiles", "wood"]), wall=s.pick(s.look["walls"][:4] + ["#e8e8e4"]))
    u, by = s.u, s.by
    x0, x1 = max(s.bx0, 0), min(s.bx1, s.W)
    ww = x1 - x0
    nwin = 2 if ww > u * 2.6 else 1
    for k in range(nwin):
        wx = x0 + ww * (0.08 + k * 0.5)
        s.window(wx, by - u * 1.3, min(u * 0.9, ww * 0.36), u * 0.75, curtains=False, kind="town", panes=(3, 2))
    s.desk(x0 + ww * 0.06, by + u * 0.02, min(u * 1.0, ww * 0.42))
    s.office_chair(x0 + ww * 0.06 + u * 0.35, by + u * 0.12)
    s.shelf_unit(x1 - u * 0.62, by + u * 0.01, u * 0.5, u * 0.62, goods=False)
    for k in range(3):  # binders
        s.rect(x1 - u * 0.58 + k * u * 0.09, by - u * 0.56, u * 0.07, u * 0.2, s.look["fabrics"][k], 0.5)
    s.plant(x1 - u * 0.85, by + u * 0.02, 0.9)
    s.whiteboard(x0 + ww * 0.55, by - u * 1.25, u * 0.6, u * 0.38) if ww > u * 2.4 and nwin == 1 else None


def _kitchen(s: Stage):
    s.shell(floor=s.pick(["tiles", "tiles", "wood"]))
    u, by = s.u, s.by
    x0, x1 = max(s.bx0, 0), min(s.bx1, s.W)
    ww = x1 - x0
    cab = s.pick(s.look["accent_walls"] + s.look["walls"])
    cab = lit(cab, 0.25)
    left = s.r.random() < 0.5
    run0, run1 = (x0 + u * 0.05, x0 + ww * 0.62) if left else (x0 + ww * 0.38, x1 - u * 0.05)
    # tiled splashback
    for i in range(int((run1 - run0) / (u * 0.1))):
        for j in range(4):
            s.rect(run0 + i * u * 0.1, by - u * 0.9 + j * u * 0.1, u * 0.1, u * 0.1, lit(s.wall, 0.4 if (i + j) % 2 else 0.25), 0.25)
    s.upper_cabinets(run0, run1, by - u * 1.4, cab)
    top = s.counter(run0, run1, by + u * 0.01, col=cab)
    sx = run0 + (run1 - run0) * 0.55
    s.rect(sx, top + u * 0.01, u * 0.36, u * 0.03, "#9aa5b2", 0.6)       # sink
    s.poly([(sx + u * 0.16, top), (sx + u * 0.18, top - u * 0.16), (sx + u * 0.26, top - u * 0.16), (sx + u * 0.26, top - u * 0.13), (sx + u * 0.2, top - u * 0.13), (sx + u * 0.2, top)], s.look["metal"], 0.6)
    s.ell(run0 + (run1 - run0) * 0.2, top - u * 0.06, u * 0.07, u * 0.06, "#f2efe6", 0.6)  # jar
    s.rect(run0 + (run1 - run0) * 0.3, top - u * 0.1, u * 0.12, u * 0.1, s.pick(s.look["fabrics"]), 0.6)
    if left:
        s.stove(run1 + u * 0.05, by + u * 0.01)
        s.fridge(x1 - u * 0.6, by + u * 0.01)
        win_x = run0 + (run1 - run0) * 0.18
    else:
        s.fridge(x0 + u * 0.08, by + u * 0.01)
        s.stove(run0 - u * 0.57, by + u * 0.01)
        win_x = run0 + (run1 - run0) * 0.18
    # a small window over the counter when the cabinets leave room
    if (run1 - run0) > u * 1.4:
        s.window(win_x, by - u * 1.0, u * 0.45, u * 0.35, curtains=False, kind=s.pick(["trees", "town"]))
    # a table in the room
    tx = s.W * (0.7 if left else 0.3)
    ty = by + (s.gy - by) * 0.5
    s.chair(tx - u * 0.45, ty + u * 0.02)
    s.chair(tx + u * 0.45, ty + u * 0.02, facing=-1)
    s.shadow(tx, ty, u * 0.45, u * 0.04)
    wood = s.pick(s.look["woods"])
    for lx in (-0.32, 0.29):
        s.rect(tx + lx * u, ty - u * 0.42, u * 0.03, u * 0.42, shade(wood, 0.8), 0.6)
    s.box(tx - u * 0.4, ty - u * 0.42, u * 0.8, u * 0.04, 0.08, wood)
    s.ell(tx, ty - u * 0.48, u * 0.12, u * 0.03, "#f2efe6", 0.7)  # bowl
    for k in range(3):
        s.ell(tx - u * 0.05 + k * u * 0.05, ty - u * 0.52, u * 0.03, u * 0.03, ["#e8553f", "#f3c94f", "#7fb34f"][k], 0.5)


def _classroom(s: Stage):
    s.shell(floor=s.pick(["tiles", "wood"]), wall=s.pick(s.look["walls"]), frame=s.pick(["box", "flat"]))
    u, by = s.u, s.by
    x0, x1 = max(s.bx0, 0), min(s.bx1, s.W)
    ww = x1 - x0
    bw = min(ww * 0.62, u * 2.2)
    s.whiteboard(s.W / 2 - bw / 2, by - u * 1.32, bw, u * 0.62, chalk=s.r.random() < 0.5)
    s.clock(s.W / 2 + bw / 2 + u * 0.2, by - u * 1.3, u * 0.08)
    for k in range(int(ww / (u * 0.5))):  # alphabet strip / posters
        px = x0 + u * 0.1 + k * u * 0.5
        if abs(px + u * 0.18 - s.W / 2) < bw / 2 + u * 0.1:
            continue
        s.rect(px, by - u * 1.3, u * 0.36, u * 0.45, lit(s.pick(s.look["fabrics"]), 0.35), 0.7)
        s.ln([(px + u * 0.05, by - u * 1.2), (px + u * 0.3, by - u * 1.2)], 0.8, s.ink, 0.6)
    # teacher's desk and a row of pupils' desks
    s.desk(x0 + ww * 0.08, by + u * 0.02, u * 0.8, monitor=False, laptop=True)
    s.shelf_unit(x1 - u * 0.62, by + u * 0.01, u * 0.5, u * 0.5)
    # pupils' desks on both sides of the cast, half way into the room
    for side in (-1, 1):
        for row in range(2):
            base = by + (s.gy - by) * (0.35 + 0.45 * row)
            dw = u * (0.55 + 0.08 * row)
            dx = s.W * (0.03 + 0.06 * row) if side < 0 else s.W * (0.97 - 0.06 * row) - dw
            col = s.pick(s.look["woods"])
            s.chair(dx + dw * 0.5, base + u * 0.04, col=s.pick(s.look["fabrics"]), facing=side)
            s.shadow(dx + dw / 2, base, dw * 0.55, u * 0.035)
            s.rect(dx + dw * 0.06, base - u * 0.42, u * 0.035, u * 0.42, s.look["metal"], 0.6)
            s.rect(dx + dw * 0.88, base - u * 0.42, u * 0.035, u * 0.42, s.look["metal"], 0.6)
            s.box(dx, base - u * 0.42, dw, u * 0.045, 0.06, col)
            s.rect(dx + dw * 0.2, base - u * 0.47, dw * 0.3, u * 0.03, lit(s.pick(s.look["fabrics"]), 0.2), 0.5)


def _hallway(s: Stage):
    s.kb = 0.55
    s.shell(frame="box", floor=s.pick(["wood", "tiles", "carpet"]))
    u, by = s.u, s.by
    W = s.W
    s.door(s.W / 2 - u * 0.25, by, u * 0.5, u * 1.05, open_=s.r.random() < 0.3)
    # doors and frames along both side walls
    for side in (-1, 1):
        for t in (0.3, 0.68):
            a = s.side_wall_x(side, t, by)
            b = s.side_wall_x(side, t + 0.16, by)
            ta = s.side_wall_x(side, t, by - s.ch * 1.1)
            tb = s.side_wall_x(side, t + 0.16, by - s.ch * 1.1)
            ta = (ta[0], a[1] - (a[1] - ta[1]) * 0.95)
            tb = (tb[0], b[1] - (b[1] - tb[1]) * 0.95)
            col = s.pick(s.look["woods"])
            s.poly([a, ta, tb, b], col, 1.0)
            k = s.side_wall_x(side, t + 0.13, by - s.ch * 0.5)
            s.ell(k[0], k[1], u * 0.03, u * 0.03, "#d8b45a", 0.5)
        f = s.side_wall_x(side, 0.5, by - s.ch * 1.6)
        g = s.side_wall_x(side, 0.6, by - s.ch * 1.6)
        if 0 < f[0] < W:
            s.poly([f, g, (g[0], g[1] + s.ch * 0.25), (f[0], f[1] + s.ch * 0.2)], lit(s.pick(s.look["fabrics"]), 0.3), 0.7)
    # a runner rug down the middle and lights along the ceiling
    s.poly([(s.W / 2 - u * 0.3, by + u * 0.02), (s.W / 2 + u * 0.3, by + u * 0.02), (s.W / 2 + s.W * 0.22, s.H), (s.W / 2 - s.W * 0.22, s.H)],
           s.pick(s.look["carpets"] + s.look["fabrics"]), 0.8)
    for k in range(3):
        y = s.cy * (0.25 + 0.3 * k)
        s.ell(s.vp[0], y, W * 0.05 * (1 - 0.2 * k), s.H * 0.008, "#fff4d6", 0.6)
        if s.tod == "night":
            s.light(s.vp[0], y + s.H * 0.02, s.ch * 0.6, (255, 226, 170), 0.14)


def _lab(s: Stage):
    s.shell(floor="tiles", wall=s.pick(["#e4eef0", "#dfe7ef", "#e9efe6"] + s.look["walls"][:2]))
    u, by = s.u, s.by
    x0, x1 = max(s.bx0, 0), min(s.bx1, s.W)
    ww = x1 - x0
    s.whiteboard(x0 + ww * 0.08, by - u * 1.3, min(u * 1.0, ww * 0.4), u * 0.5)
    s.shelf_unit(x1 - u * 0.7, by + u * 0.01, u * 0.6, u * 1.0, goods=False)
    for k in range(6):  # bottles on the shelves
        s.rrect(x1 - u * 0.65 + (k % 3) * u * 0.18, by - u * (0.72 if k < 3 else 0.42), u * 0.08, u * 0.15, u * 0.03, s.pick(["#7fc8a9", "#e8b54a", "#8fb3e0", "#e07a5f"]), 0.6)
    top = s.counter(x0 + ww * 0.05, x0 + ww * 0.62, by + u * 0.01, col="#e9ecef", top_col="#3a3a42")
    for k, c in enumerate(("#7fd1b9", "#f08a5d", "#8fb3e0")):
        fx = x0 + ww * (0.12 + k * 0.15)
        s.poly([(fx - u * 0.02, top - u * 0.18), (fx + u * 0.02, top - u * 0.18), (fx + u * 0.02, top - u * 0.1), (fx + u * 0.08, top), (fx - u * 0.08, top), (fx - u * 0.02, top - u * 0.1)], "#e9f6fb", 0.7)
        s.poly([(fx - u * 0.05, top - u * 0.04), (fx + u * 0.05, top - u * 0.04), (fx + u * 0.075, top), (fx - u * 0.075, top)], c, 0.4)
    s.rect(x0 + ww * 0.5, top - u * 0.25, u * 0.2, u * 0.22, "#25262d", 0.8)  # microscope-ish box
    s.light(s.W / 2, s.cy, max(s.W, s.H) * 0.6, (235, 250, 255), 0.25)


def _store(s: Stage):
    s.shell(floor="tiles", wall=s.pick(s.look["walls"]), frame=s.pick(["box", "flat"]))
    u, by = s.u, s.by
    x0, x1 = max(s.bx0, 0), min(s.bx1, s.W)
    ww = x1 - x0
    n = max(2, int(ww / (u * 0.85)))
    for k in range(n):
        s.shelf_unit(x0 + ww * k / n + u * 0.04, by + u * 0.01, ww / n - u * 0.08, u * 1.15)
    sign = s.pick(s.look["accent_walls"])
    s.rrect(s.W / 2 - u * 0.5, s.cy + (by - s.cy) * 0.05, u * 1.0, u * 0.18, u * 0.04, sign, 0.9)
    s.ln([(s.W / 2 - u * 0.32, s.cy + (by - s.cy) * 0.05 + u * 0.09), (s.W / 2 + u * 0.32, s.cy + (by - s.cy) * 0.05 + u * 0.09)], 2.0, "#ffffff", 0.9)
    # checkout counter near the front on one side
    side = s.pick([-1, 1])
    cx = s.W * (0.02 if side < 0 else 0.98) - (0 if side < 0 else u * 0.9)
    base = s.gy + s.ch * 0.15
    s.shadow(cx + u * 0.45, base, u * 0.55, u * 0.04)
    s.box(cx, base, u * 0.9, u * 0.5, 0.04, s.pick(s.look["woods"]))
    s.box(cx - u * 0.02, base - u * 0.5, u * 0.94, u * 0.04, 0.06, "#e8e4dc")
    s.rect(cx + u * 0.5, base - u * 0.78, u * 0.28, u * 0.26, "#2a2a30", 0.8)
    s.light(s.W / 2, s.cy, max(s.W, s.H) * 0.6, (250, 250, 240), 0.2)


def _basement(s: Stage):
    s.shell(floor="concrete", wall=s.pick(["#8e8a84", "#7d8085", "#857a6e"]), frame="box")
    u, by = s.u, s.by
    x0, x1 = max(s.bx0, 0), min(s.bx1, s.W)
    ww = x1 - x0
    for j in range(int((by - s.cy) / (u * 0.12))):  # block wall
        y = s.cy + j * u * 0.12
        s.ln([(x0, y), (x1, y)], 0.3, shade(s.wall, 0.85), 0.7)
        for i in range(int(ww / (u * 0.3)) + 1):
            x = x0 + i * u * 0.3 + (u * 0.15 if j % 2 else 0)
            if x < x1:
                s.ln([(x, y), (x, y + u * 0.12)], 0.3, shade(s.wall, 0.85), 0.7)
    for k in range(2):  # pipes
        y = s.cy + u * (0.1 + 0.12 * k)
        s.rect(x0, y, ww, u * 0.06, shade(s.look["metal"], 0.85 - 0.1 * k), 0.7)
    s.rect(x0 + ww * 0.08, by - u * 1.25, u * 0.5, u * 1.25, "#9aa1ab")             # boiler
    s.ell(x0 + ww * 0.08 + u * 0.25, by - u * 0.8, u * 0.08, u * 0.08, "#2a2a30", 0.7)
    for k in range(3):
        s.box(x1 - u * (0.9 - k * 0.12), by + u * 0.02 - k * u * 0.26, u * 0.42, u * 0.26, 0.04, "#c9a46e")  # boxes
    s.ln([(s.vp[0], 0), (s.vp[0], s.cy * 0.7)], 0.6)
    s.ell(s.vp[0], s.cy * 0.75, u * 0.05, u * 0.06, "#fff1c4", 0.6)
    s.light(s.vp[0], s.cy * 0.8, max(s.W, s.H) * 0.55, (255, 220, 150), 0.55)


def _elevator(s: Stage):
    s.kb = 0.9
    s.shell(frame="box", floor="tiles", wall="#b9c0c8")
    u, by = s.u, s.by
    x0, x1 = max(s.bx0, 0), min(s.bx1, s.W)
    ww = x1 - x0
    for k in range(4):
        s.ln([(x0 + ww * k / 4, s.cy), (x0 + ww * k / 4, by)], 0.4, shade("#b9c0c8", 0.8))
    s.rect(x0, by - u * 0.55, ww, u * 0.04, "#d8dde2", 0.7)                         # handrail
    s.rect(x1 - u * 0.25, by - u * 1.15, u * 0.14, u * 0.4, "#2f3440", 0.7)          # buttons
    for k in range(6):
        s.ell(x1 - u * 0.18, by - u * 1.1 + k * u * 0.06, u * 0.018, u * 0.018, "#f6cf7a" if k == 2 else "#dfe3e8", 0.4)
    s.rect(s.W / 2 - u * 0.25, s.cy + u * 0.05, u * 0.5, u * 0.12, "#25262d", 0.7)
    s.ln([(s.W / 2 - u * 0.1, s.cy + u * 0.11), (s.W / 2 + u * 0.1, s.cy + u * 0.11)], 1.4, "#ff8a5a")
    s.light(s.W / 2, s.cy, max(s.W, s.H) * 0.6, (240, 245, 255), 0.25)


def _stairwell(s: Stage):
    s.shell(frame="box", floor="concrete", wall=s.pick(["#c9c3b8", "#b8bfc8"] + s.look["walls"][:2]))
    u, by = s.u, s.by
    x0, x1 = max(s.bx0, 0), min(s.bx1, s.W)
    ww = x1 - x0
    n = 8
    sw, sh = ww * 0.55 / n, u * 1.1 / n
    sx = x0 + ww * 0.1
    col = mix(rgb(s.look["metal"]), (150, 150, 150), 0.4)
    for k in range(n):
        s.rect(sx + k * sw, by + u * 0.02 - sh * (k + 1), ww * 0.55 - k * sw, sh, lit(col, 0.12 if k % 2 else 0.0), 0.6)
    rail = [(sx, by - u * 0.45), (sx + ww * 0.55, by - u * 0.45 - u * 1.1)]
    s.ln(rail, 2.0, "#c4463c")
    for k in range(0, n + 1, 2):
        x = sx + k * sw
        s.ln([(x, by + u * 0.02 - sh * k), (x, by - u * 0.45 - sh * k)], 0.8, "#c4463c")
    s.rect(x1 - u * 0.5, by - u * 1.0, u * 0.36, u * 0.22, "#3f8f5a", 0.8)          # exit sign
    s.ln([(x1 - u * 0.44, by - u * 0.89), (x1 - u * 0.2, by - u * 0.89)], 1.2, "#ffffff")
    s.door(x1 - u * 0.6, by, u * 0.45, u * 0.95, col="#7a8592")


def _parking(s: Stage):
    s.kb = 0.6
    s.shell(frame="box", floor="concrete", wall="#8f9196", ceiling="#7d7f84")
    u, by = s.u, s.by
    for k in range(5):
        x = s.W * (0.1 + k * 0.2)
        s.rect(x - u * 0.12, s.cy, u * 0.24, by - s.cy, "#a7a9ad", 0.8)
        s.rect(x - u * 0.12, by - u * 0.3, u * 0.24, u * 0.3, "#e8c84a", 0.6)
        s.ln([(x, by + u * 0.02), (s.vp[0] + (x - s.vp[0]) * 3, s.H)], 1.2, "#f2efe6", 0.8)
    for k in range(3):
        y = s.cy * (0.3 + k * 0.25)
        s.rect(s.vp[0] - s.W * 0.06, y, s.W * 0.12, s.H * 0.008, "#f4f8ff", 0.5)
        s.light(s.vp[0], y + s.H * 0.02, s.ch * 0.6, (230, 240, 255), 0.12)
    _car(s, s.W * 0.72, by + (s.gy - by) * 0.3, s.u * 1.4, s.pick(s.look["fabrics"]))


# ---------------------------------------------------------------------------- exteriors
def _horizon(s: Stage, h_frac: float = 0.2) -> float:
    """Sky down to a horizon above the cast's heads; returns the horizon y."""
    hy = s.gy - s.ch * (1.15 if s.portrait else 1.0) - s.H * h_frac * 0.1
    s.sky(0, hy + s.H * 0.02)
    sx = s.W * (0.78 if s.sun_dir > 0 else 0.2)
    s.sun_moon(sx, hy * 0.35, min(s.W, s.H) * 0.05)
    s.clouds(hy * 0.1, hy * 0.6, 4)
    s.vp = (s.W / 2, hy)
    return hy


def _hills(s: Stage, hy: float, col, amp: float, n: int = 3, y_off: float = 0.0):
    pts = [(0, s.H)]
    ph = s.r.uniform(0, 6.28)
    for i in range(41):
        x = s.W * i / 40
        y = hy + y_off - amp * (0.5 + 0.5 * math.sin(ph + i / 40 * math.pi * n)) * (0.7 + 0.3 * math.sin(i * 0.7 + ph))
        pts.append((x, y))
    pts.append((s.W, s.H))
    s.cv.polygon(pts, fill=col)
    s.ln(pts[1:-1], 0.6, shade(col, 0.7), 0.5)


def _tree(s: Stage, x, base, h, col=None, kind=None):
    col = col or s.look["plant"]
    kind = kind or s.pick(["round", "round", "pine", "tall"])
    trunk = s.pick(s.look["woods"])
    s.shadow(x, base, h * 0.28, h * 0.04, 0.2)
    s.poly([(x - h * 0.035, base), (x - h * 0.025, base - h * 0.5), (x + h * 0.025, base - h * 0.5), (x + h * 0.035, base)], shade(trunk, 0.85), 0.8)
    if kind == "pine":
        for k in range(3):
            y = base - h * (0.3 + k * 0.22)
            ww = h * (0.3 - k * 0.07)
            s.poly([(x - ww, y), (x + ww, y), (x, y - h * 0.38)], shade(col, 0.9 + 0.05 * k), 0.8)
    elif kind == "tall":
        s.ell(x, base - h * 0.68, h * 0.16, h * 0.34, col, 0.8)
        s.ell(x - h * 0.04, base - h * 0.74, h * 0.07, h * 0.18, lit(col, 0.2), 0)
    else:
        for dx, dy, r in ((-0.16, 0.55, 0.2), (0.16, 0.55, 0.2), (0.0, 0.75, 0.25), (-0.08, 0.6, 0.18), (0.1, 0.65, 0.17)):
            s.ell(x + dx * h, base - dy * h, r * h, r * h * 0.9, col, 0.8)
        for dx, dy, r in ((-0.06, 0.8, 0.1), (0.1, 0.7, 0.07)):
            s.ell(x + dx * h, base - dy * h, r * h, r * h * 0.8, lit(col, 0.18), 0)


def _bush(s: Stage, x, base, w, col=None):
    col = col or s.look["plant2"]
    for dx, r in ((-0.3, 0.32), (0.3, 0.3), (0.0, 0.42)):
        s.ell(x + dx * w, base - r * w * 0.7, r * w, r * w * 0.75, col, 0.7)
    if s.r.random() < 0.5:
        for _ in range(4):
            s.ell(x + s.r.uniform(-0.4, 0.4) * w, base - s.r.uniform(0.2, 0.6) * w, w * 0.04, w * 0.04, s.pick(["#ffffff", "#f6cf4f", "#e86a7a"]), 0)


def _flowers(s: Stage, y0, y1, n=30):
    for _ in range(n):
        x, y = s.r.uniform(0, s.W), s.r.uniform(y0, y1)
        r = s.lw * s.r.uniform(1.2, 2.2) * (1 + (y - y0) / max(1, y1 - y0))
        s.ln([(x, y), (x, y + r * 2.5)], 0.5, s.look["plant2"])
        s.cv.ellipse(x, y, r, r, fill=s.pick(["#ffffff", "#f6cf4f", "#e86a7a", "#b08ae0"]))


def _building(s: Stage, x, base, w, h, col, shop=False):
    s.box(x, base, w, h, 0.0, col)
    s.rect(x - w * 0.02, base - h - w * 0.04, w * 1.04, w * 0.05, shade(col, 0.8), 0.8)  # roof edge
    cols = max(2, int(w / (s.ch * 0.32)))
    rows = max(1, int((h - (s.ch * 0.9 if shop else 0)) / (s.ch * 0.42)))
    for r_ in range(rows):
        for c in range(cols):
            wx = x + w * (c + 0.22) / cols
            wy = base - h + s.ch * 0.12 + r_ * s.ch * 0.42
            ww, wh = w / cols * 0.56, s.ch * 0.24
            if wy + wh > base - (s.ch * 0.85 if shop else s.ch * 0.1):
                continue
            lit_ = s.tod != "day" and s.r.random() < 0.55
            s.rect(wx, wy, ww, wh, "#f6cf7a" if lit_ else mix(rgb(s.look["glass"]), rgb(s.sky_cols()[1]), 0.3), 0.7)
            s.ln([(wx + ww / 2, wy), (wx + ww / 2, wy + wh)], 0.5)
            s.rect(wx - ww * 0.08, wy + wh, ww * 1.16, wh * 0.08, lit(col, 0.3), 0.5)
    if shop:
        aw = s.pick(s.look["fabrics"])
        sh = s.ch * 0.75
        s.rect(x + w * 0.06, base - sh, w * 0.88, sh, mix(rgb(s.look["glass"]), (255, 255, 255), 0.2) if s.tod == "day" else "#f6d68a", 0.9)
        s.door(x + w * 0.62, base, w * 0.2, sh * 0.92, col=shade(col, 0.6))
        n = max(4, int(w / (s.ch * 0.1)))
        for k in range(n):  # striped awning
            ax = x + w * k / n
            s.poly([(ax, base - sh - s.ch * 0.02), (ax + w / n, base - sh - s.ch * 0.02), (ax + w / n + s.ch * 0.02, base - sh + s.ch * 0.14),
                    (ax + s.ch * 0.02, base - sh + s.ch * 0.14)], aw if k % 2 else "#f8f4ea", 0.6)
        if s.tod != "day":
            s.light(x + w / 2, base - sh / 2, s.ch * 1.2, (255, 214, 140), 0.4)


def _streetlamp(s: Stage, x, base, h):
    s.rect(x - h * 0.015, base - h, h * 0.03, h, "#3a3f4a", 0.6)
    s.poly([(x - h * 0.01, base - h), (x + h * 0.14, base - h * 1.02), (x + h * 0.14, base - h * 0.99), (x, base - h * 0.97)], "#3a3f4a", 0.6)
    s.ell(x + h * 0.15, base - h * 0.97, h * 0.05, h * 0.025, "#fff1c4" if s.tod != "day" else "#e8e4dc", 0.6)
    if s.tod != "day":
        s.cv.polygon([(x + h * 0.11, base - h * 0.96), (x + h * 0.19, base - h * 0.96), (x + h * 0.45, base), (x - h * 0.15, base)], fill=(255, 230, 160), opacity=0.12)
        s.light(x + h * 0.15, base - h * 0.95, h * 0.9, (255, 214, 140), 0.55)


def _car(s: Stage, x, base, w, col):
    h = w * 0.36
    s.shadow(x, base, w * 0.55, h * 0.12, 0.3)
    s.poly([(x - w * 0.5, base - h * 0.25), (x - w * 0.46, base - h * 0.6), (x - w * 0.25, base - h * 0.62), (x - w * 0.15, base - h),
            (x + w * 0.2, base - h), (x + w * 0.33, base - h * 0.62), (x + w * 0.48, base - h * 0.56), (x + w * 0.5, base - h * 0.25)], col)
    s.poly([(x - w * 0.12, base - h * 0.93), (x + w * 0.02, base - h * 0.93), (x + w * 0.02, base - h * 0.64), (x - w * 0.22, base - h * 0.64)], s.look["glass"], 0.7)
    s.poly([(x + w * 0.06, base - h * 0.93), (x + w * 0.18, base - h * 0.93), (x + w * 0.28, base - h * 0.64), (x + w * 0.06, base - h * 0.64)], s.look["glass"], 0.7)
    s.rect(x - w * 0.5, base - h * 0.3, w, h * 0.1, shade(col, 0.8), 0.6)
    for wx in (-0.3, 0.3):
        s.ell(x + wx * w, base - h * 0.18, h * 0.22, h * 0.22, "#25262d", 0.8)
        s.ell(x + wx * w, base - h * 0.18, h * 0.1, h * 0.1, "#b8bfc8", 0.5)
    s.ell(x + w * 0.47, base - h * 0.45, h * 0.06, h * 0.05, "#fff1c4", 0.5)


def _street(s: Stage, city: bool = False):
    hy = _horizon(s)
    by = s.gy - s.ch * 0.22
    s.by = by
    far = mix(rgb(s.look["ground"]["far"]), rgb(s.sky_cols()[1]), 0.45)
    x = -s.W * 0.03
    while x < s.W:  # hazy skyline
        bw = s.W * s.r.uniform(0.08, 0.16)
        bh = s.ch * s.r.uniform(1.6, 3.2 if city else 2.2)
        s.cv.polygon([(x, by), (x, by - bh), (x + bw, by - bh), (x + bw, by)], fill=far)
        x += bw * 0.95
    x = -s.W * 0.05
    i = 0
    while x < s.W:
        bw = s.ch * s.r.uniform(1.0, 1.6) * (1.2 if not s.portrait else 1.0)
        bh = s.ch * (s.r.uniform(1.8, 3.0) if city else s.r.uniform(1.3, 2.0))
        _building(s, x, by, bw, bh, s.pick(s.look["buildings"]), shop=(i % 2 == 0))
        x += bw + s.ch * s.r.uniform(0.0, 0.08)
        i += 1
    walk = s.look["ground"]["walk"]
    s.cv.polygon([(0, by), (s.W, by), (s.W, s.gy + s.ch * 0.14), (0, s.gy + s.ch * 0.14)], fill=walk)
    for k in range(-8, 9):
        s.ln([(s.W / 2 + k * s.ch * 0.4, by), (s.W / 2 + k * s.ch * 0.55, s.gy + s.ch * 0.14)], 0.4, shade(walk, 0.85), 0.8)
    ky = s.gy + s.ch * 0.14
    s.rect(-2, ky, s.W + 4, s.ch * 0.05, lit(walk, 0.2), 0.9)
    s.cv.polygon([(0, ky + s.ch * 0.05), (s.W, ky + s.ch * 0.05), (s.W, s.H + 2), (0, s.H + 2)], fill=s.look["ground"]["road"])
    for k in range(5):
        x0 = s.W * (k * 0.26 - 0.05)
        yy = ky + (s.H - ky) * 0.55
        s.rect(x0, yy, s.W * 0.13, s.ch * 0.03, "#f2efe6", 0, 0.85)
    side = s.pick([-1, 1])
    s.ln([(0, by), (s.W, by)], 0.9)
    _streetlamp(s, s.W * (0.12 if side < 0 else 0.88), by + s.ch * 0.02, s.ch * 1.35)
    tx = s.W * (0.86 if side < 0 else 0.14)
    _tree(s, tx, by + s.ch * 0.04, s.ch * 1.2, kind="round")
    s.rect(tx - s.ch * 0.16, by - s.ch * 0.02, s.ch * 0.32, s.ch * 0.08, "#a7a9ad", 0.7)
    if s.r.random() < 0.5:
        _car(s, s.W * s.r.uniform(0.3, 0.7), s.H * 0.995 if s.H - ky < s.ch * 0.6 else ky + s.ch * 0.42, s.ch * 1.3, s.pick(s.look["fabrics"]))


def _city(s):
    _street(s, city=True)


def _alley(s: Stage):
    s.kb = 0.6
    hy = s.gy - s.ch * 1.1
    s.sky(0, hy + s.H * 0.05)
    s.clouds(0, hy * 0.5, 2)
    s.vp = (s.W / 2, hy)
    by = s.gy - s.ch * 0.5
    bw = s.W * 0.32
    lcol, rcol = s.pick(s.look["buildings"]), s.pick(s.look["buildings"])
    ll = [(0, 0), (s.W / 2 - bw / 2, hy - s.ch * 0.8), (s.W / 2 - bw / 2, by), (0, s.H)]
    rr = [(s.W, 0), (s.W / 2 + bw / 2, hy - s.ch * 0.8), (s.W / 2 + bw / 2, by), (s.W, s.H)]
    s.poly(ll, shade(lcol, 0.85))
    s.poly(rr, shade(rcol, 0.72))
    for wall, col, sgn in ((ll, lcol, -1), (rr, rcol, 1)):  # bricks
        for j in range(14):
            t = j / 14
            x_in = s.W / 2 + sgn * bw / 2
            y_top = (hy - s.ch * 0.8)
            ya = y_top + (by - y_top) * t
            yb = 0 + (s.H - 0) * t
            s.ln([(x_in, ya), (0 if sgn < 0 else s.W, yb)], 0.35, shade(col, 0.6), 0.6)
    s.poly([(s.W / 2 - bw / 2, by), (s.W / 2 + bw / 2, by), (s.W, s.H), (0, s.H)], s.look["ground"]["road"])
    s.rect(s.W / 2 - bw / 2, hy - s.ch * 0.8, bw, by - hy + s.ch * 0.8, shade(s.pick(s.look["buildings"]), 0.8))
    s.door(s.W / 2 - s.ch * 0.15, by, s.ch * 0.3, s.ch * 0.6, col="#5a4434")
    s.rect(s.W * 0.06, s.gy - s.ch * 0.55, s.ch * 0.7, s.ch * 0.55, "#3f6f5a")  # dumpster
    s.rect(s.W * 0.05, s.gy - s.ch * 0.6, s.ch * 0.72, s.ch * 0.07, shade("#3f6f5a", 0.8))
    s.shadow(s.W * 0.06 + s.ch * 0.35, s.gy, s.ch * 0.4, s.ch * 0.05)
    s.ln([(s.W * 0.92, 0), (s.W * 0.92, s.gy - s.ch * 0.1)], 1.6, s.look["metal"])
    s.ell(s.W * 0.78, s.H * 0.3, s.ch * 0.06, s.ch * 0.04, "#fff1c4", 0.6)
    s.light(s.W * 0.78, s.H * 0.31, s.ch * 1.4, (255, 214, 140), 0.5 if s.tod != "day" else 0.15)


def _forest(s: Stage):
    hy = _horizon(s)
    s.by = s.gy - s.ch * 0.25
    haze = mix(rgb(s.look["plant2"]), rgb(s.sky_cols()[1]), 0.55)
    _hills(s, hy + s.ch * 0.2, haze, s.ch * 0.6, 2)
    for k in range(14):
        x = s.W * (k / 13) + s.r.uniform(-0.03, 0.03) * s.W
        _tree(s, x, hy + s.ch * 0.6, s.ch * 1.1, mix(rgb(s.look["plant2"]), rgb(s.sky_cols()[1]), 0.35), kind=s.pick(["pine", "round"]))
    s.cv.polygon([(0, s.by - s.ch * 0.2), (s.W, s.by - s.ch * 0.2), (s.W, s.H), (0, s.H)], fill=s.look["ground"]["grass2"])
    for k in range(8):
        x = s.W * (k / 7) + s.r.uniform(-0.04, 0.04) * s.W
        if abs(x - s.W / 2) < s.W * 0.18:
            continue
        _tree(s, x, s.by, s.ch * s.r.uniform(1.6, 2.2), s.pick([s.look["plant"], s.look["plant2"]]))
    s.cv.polygon([(0, s.gy - s.ch * 0.1), (s.W, s.gy - s.ch * 0.1), (s.W, s.H), (0, s.H)], fill=s.look["ground"]["grass"])
    s.poly([(s.W / 2 - s.ch * 0.2, s.by), (s.W / 2 + s.ch * 0.2, s.by), (s.W / 2 + s.W * 0.3, s.H), (s.W / 2 - s.W * 0.3, s.H)], s.look["ground"]["dirt"], 0.6)
    for _ in range(5):
        _bush(s, s.r.uniform(0, s.W), s.gy + s.r.uniform(0.0, 0.3) * s.ch, s.ch * 0.3)
    _flowers(s, s.gy - s.ch * 0.05, s.H, 25)
    for _ in range(60):  # grass tufts
        x, y = s.r.uniform(0, s.W), s.r.uniform(s.gy - s.ch * 0.1, s.H)
        s.ln([(x, y), (x - s.lw * 2, y - s.lw * 5)], 0.5, shade(s.look["ground"]["grass"], 0.75))
        s.ln([(x, y), (x + s.lw * 2, y - s.lw * 6)], 0.5, shade(s.look["ground"]["grass"], 0.75))
    if s.tod == "day":
        for k in range(3):  # sunbeams between the trees
            x = s.W * (0.2 + k * 0.3)
            s.cv.polygon([(x, 0), (x + s.W * 0.06, 0), (x + s.W * 0.2, s.gy), (x + s.W * 0.08, s.gy)], fill=(255, 250, 210), opacity=0.08)


def _field(s: Stage):
    hy = _horizon(s)
    far = mix(rgb(s.look["ground"]["mid"]), rgb(s.sky_cols()[1]), 0.4)
    _hills(s, hy + s.ch * 0.1, far, s.ch * 0.5, 2)
    _hills(s, hy + s.ch * 0.35, s.look["ground"]["grass2"], s.ch * 0.35, 3)
    for k in range(4):
        _tree(s, s.W * s.r.uniform(0.05, 0.95), hy + s.ch * 0.45, s.ch * 0.6, kind="round")
    s.cv.polygon([(0, s.gy - s.ch * 0.3), (s.W, s.gy - s.ch * 0.3), (s.W, s.H), (0, s.H)], fill=s.look["ground"]["grass"])
    # a fence along the back of the field
    fy = s.gy - s.ch * 0.28
    wood = lit(s.pick(s.look["woods"]), 0.2)
    for k in range(int(s.W / (s.ch * 0.35)) + 1):
        x = k * s.ch * 0.35
        s.rect(x, fy - s.ch * 0.32, s.ch * 0.05, s.ch * 0.34, wood, 0.6)
    for yy in (0.24, 0.12):
        s.rect(0, fy - s.ch * yy, s.W, s.ch * 0.035, wood, 0.6)
    side = s.pick([-1, 1])
    _tree(s, s.W * (0.1 if side < 0 else 0.9), s.gy - s.ch * 0.05, s.ch * 1.9)
    _flowers(s, s.gy - s.ch * 0.2, s.H, 45)
    for _ in range(4):
        _bush(s, s.r.uniform(0, s.W), s.gy + s.r.uniform(0.1, 0.5) * s.ch, s.ch * 0.25)


def _beach(s: Stage):
    hy = s.gy - s.ch * 0.65
    s.sky(0, hy + 2)
    sx = s.W * (0.78 if s.sun_dir > 0 else 0.2)
    s.sun_moon(sx, hy * 0.4, min(s.W, s.H) * 0.06)
    s.clouds(hy * 0.1, hy * 0.6, 4)
    sea = "#3f8fc4" if s.tod == "day" else ("#5a6fa0" if s.tod == "dusk" else "#1f3358")
    s.cv.polygon([(0, hy), (s.W, hy), (s.W, s.gy - s.ch * 0.2), (0, s.gy - s.ch * 0.2)], fill=sea)
    for k in range(9):
        y = hy + (s.gy - s.ch * 0.2 - hy) * (k + 0.5) / 9
        for j in range(5):
            x = s.r.uniform(0, s.W)
            s.ln([(x, y), (x + s.W * 0.05 * (1 + k / 6), y)], 0.6, lit(sea, 0.35), 0.8)
    s.ell(sx, hy + (s.gy - hy) * 0.15, s.W * 0.05, s.ch * 0.02, (255, 240, 200), 0, 0.5)  # glint
    sand = s.look["ground"]["sand"]
    wave = [(0, s.gy - s.ch * 0.2)] + [(s.W * i / 20, s.gy - s.ch * (0.2 - 0.04 * math.sin(i * 0.9))) for i in range(21)] + [(s.W, s.H), (0, s.H)]
    s.cv.polygon(wave, fill=sand)
    s.ln([(x, y - s.ch * 0.01) for x, y in wave[1:22]], 2.0, "#ffffff", 0.85)
    for _ in range(25):
        s.cv.ellipse(s.r.uniform(0, s.W), s.r.uniform(s.gy - s.ch * 0.1, s.H), s.lw, s.lw * 0.6, fill=shade(sand, 0.85))
    side = s.pick([-1, 1])
    px = s.W * (0.1 if side < 0 else 0.9)
    trunk = [(px, s.gy + s.ch * 0.1), (px + side * -s.ch * 0.1, s.gy - s.ch * 0.8), (px + side * -s.ch * 0.3, s.gy - s.ch * 1.6)]
    for k in range(len(trunk) - 1):
        s.poly([(trunk[k][0] - s.ch * 0.05, trunk[k][1]), (trunk[k + 1][0] - s.ch * 0.04, trunk[k + 1][1]),
                (trunk[k + 1][0] + s.ch * 0.04, trunk[k + 1][1]), (trunk[k][0] + s.ch * 0.05, trunk[k][1])], "#b8875a", 0.8)
    tx, ty = trunk[-1]
    for a in (-160, -120, -60, -20, 200, 30):
        ra = math.radians(a)
        ex, ey = tx + math.cos(ra) * s.ch * 0.6, ty + math.sin(ra) * s.ch * 0.25 + s.ch * 0.15
        mx, my = (tx + ex) / 2, (ty + ey) / 2 - s.ch * 0.12
        s.poly([(tx, ty), (mx, my - s.ch * 0.06), (ex, ey), (mx, my + s.ch * 0.04)], s.look["plant"], 0.8)
    ux = s.W * (0.85 if side < 0 else 0.15)
    s.ln([(ux, s.gy + s.ch * 0.2), (ux, s.gy - s.ch * 0.9)], 1.0)
    col = s.pick(s.look["fabrics"])
    s.poly([(ux - s.ch * 0.55, s.gy - s.ch * 0.75), (ux, s.gy - s.ch * 1.05), (ux + s.ch * 0.55, s.gy - s.ch * 0.75)], col)
    s.poly([(ux - s.ch * 0.18, s.gy - s.ch * 0.86), (ux, s.gy - s.ch * 1.05), (ux + s.ch * 0.18, s.gy - s.ch * 0.86)], "#f8f4ea", 0.6)
    s.shadow(ux + s.ch * 0.2, s.gy + s.ch * 0.22, s.ch * 0.6, s.ch * 0.08, 0.18)


def _space(s: Stage):
    s.tod = "night"
    top, bot = "#0b0f24", "#2a1f4a"
    for i in range(24):
        y0, y1 = s.H * i / 24, s.H * (i + 1) / 24 + 1
        s.cv.polygon([(0, y0), (s.W, y0), (s.W, y1), (0, y1)], fill=mix(rgb(top), rgb(bot), i / 24))
    for _ in range(120):
        r = s.r.uniform(0.5, 1.8) * s.lw
        s.cv.ellipse(s.r.uniform(0, s.W), s.r.uniform(0, s.gy), r, r, fill="#ffffff", opacity=s.r.uniform(0.4, 1.0))
    s.cv.ellipse(s.W * 0.3, s.H * 0.25, s.W * 0.3, s.H * 0.08, fill="#8a4fb0", opacity=0.12)
    px, py, pr = s.W * s.r.uniform(0.6, 0.8), s.H * 0.18, min(s.W, s.H) * 0.13
    s.ell(px, py, pr, pr, "#4f8fd0")
    s.cv.ellipse(px - pr * 0.3, py - pr * 0.1, pr * 0.4, pr * 0.25, fill="#6fbf6a")
    s.cv.ellipse(px + pr * 0.35, py + pr * 0.35, pr * 0.3, pr * 0.18, fill="#6fbf6a")
    s.cv.ellipse(px + pr * 0.25, py + pr * 0.2, pr * 0.85, pr * 0.85, fill=(10, 10, 30), opacity=0.25)
    ground = "#8f8a9e"
    pts = [(0, s.H)] + [(s.W * i / 30, s.gy - s.ch * 0.15 - s.ch * 0.08 * math.sin(i * 0.6)) for i in range(31)] + [(s.W, s.H)]
    s.cv.polygon(pts, fill=ground)
    s.ln(pts[1:-1], 0.8)
    for _ in range(8):
        cx, cy = s.r.uniform(0, s.W), s.r.uniform(s.gy - s.ch * 0.05, s.H)
        rr = s.ch * s.r.uniform(0.08, 0.22) * (1 + (cy - s.gy) / s.H)
        s.ell(cx, cy, rr, rr * 0.3, shade(ground, 0.8), 0.6)
        s.cv.ellipse(cx, cy - rr * 0.05, rr * 0.8, rr * 0.2, fill=shade(ground, 0.7))
    s.light(px, py, pr * 3, (120, 170, 255), 0.25)


def _rooftop(s: Stage):
    hy = _horizon(s)
    by = s.gy - s.ch * 0.4
    x = -s.W * 0.02
    while x < s.W:
        far = mix(rgb(shade(s.pick(s.look["buildings"]), 0.8)), rgb(s.sky_cols()[1]), 0.3)
        bw = s.W * s.r.uniform(0.07, 0.14)
        bh = s.ch * s.r.uniform(0.8, 2.6)
        s.cv.polygon([(x, by), (x, by - bh), (x + bw, by - bh), (x + bw, by)], fill=far)
        for k in range(int(bh / (s.ch * 0.2))):
            for c in range(2):
                if s.r.random() < (0.5 if s.tod != "day" else 0.25):
                    s.cv.polygon(sketch.rect_pts(x + bw * (0.2 + c * 0.4), by - bh + s.ch * 0.08 + k * s.ch * 0.2, bw * 0.18, s.ch * 0.07)[:-1],
                                 fill="#f6cf7a" if s.tod != "day" else lit(far, 0.3))
        x += bw * 1.02
    roof = mix(rgb(s.look["metal"]), (110, 105, 100), 0.5)
    s.cv.polygon([(0, by), (s.W, by), (s.W, s.H), (0, s.H)], fill=roof)
    s.rect(-2, by - s.ch * 0.2, s.W + 4, s.ch * 0.22, lit(roof, 0.2), 1.0)  # parapet
    side = s.pick([-1, 1])
    tx = s.W * (0.82 if side > 0 else 0.06)
    s.rect(tx, by - s.ch * 0.95, s.ch * 0.5, s.ch * 0.55, s.pick(s.look["woods"]), 0.9)   # water tank
    s.poly([(tx - s.ch * 0.04, by - s.ch * 0.95), (tx + s.ch * 0.25, by - s.ch * 1.2), (tx + s.ch * 0.54, by - s.ch * 0.95)], shade(s.pick(s.look["woods"]), 0.8))
    for lx in (0.08, 0.38):
        s.rect(tx + s.ch * lx, by - s.ch * 0.42, s.ch * 0.04, s.ch * 0.44, "#3a3f4a", 0.6)
    ax = s.W * (0.1 if side > 0 else 0.7)
    s.box(ax, s.gy + s.ch * 0.1, s.ch * 0.5, s.ch * 0.35, 0.05, "#b8bfc8")             # AC unit
    s.ell(ax + s.ch * 0.25, s.gy - s.ch * 0.08, s.ch * 0.12, s.ch * 0.12, "#7d8592", 0.6)
    # potted plants and a bench along the parapet, a vent pipe
    px = s.W * (0.35 if side > 0 else 0.55)
    s.plant(px, by + s.ch * 0.06, 1.0)
    s.plant(px + s.ch * 0.35, by + s.ch * 0.06, 0.8)
    bx = s.W * (0.6 if side > 0 else 0.25)
    wood = s.pick(s.look["woods"])
    s.shadow(bx + s.ch * 0.4, by + s.ch * 0.12, s.ch * 0.45, s.ch * 0.04)
    s.rect(bx + s.ch * 0.04, by - s.ch * 0.1, s.ch * 0.04, s.ch * 0.22, shade(wood, 0.7), 0.5)
    s.rect(bx + s.ch * 0.72, by - s.ch * 0.1, s.ch * 0.04, s.ch * 0.22, shade(wood, 0.7), 0.5)
    s.box(bx, by - s.ch * 0.08, s.ch * 0.8, s.ch * 0.05, 0.05, wood)
    s.rect(bx, by - s.ch * 0.36, s.ch * 0.8, s.ch * 0.05, wood, 0.6)
    s.rect(bx, by - s.ch * 0.26, s.ch * 0.8, s.ch * 0.05, wood, 0.6)
    vx = s.W * (0.2 if side > 0 else 0.9)
    s.rect(vx - s.ch * 0.04, by - s.ch * 0.5, s.ch * 0.08, s.ch * 0.5, "#9aa1ab", 0.6)
    s.rect(vx - s.ch * 0.08, by - s.ch * 0.56, s.ch * 0.16, s.ch * 0.06, "#7d8592", 0.6)
    for _ in range(3):
        _string_light(s, by - s.ch * 0.9)


def _string_light(s: Stage, y):
    if s.tod == "day":
        return
    x0, x1 = s.r.uniform(-0.1, 0.3) * s.W, s.r.uniform(0.7, 1.1) * s.W
    pts = [(x0 + (x1 - x0) * i / 20, y + s.ch * 0.25 * math.sin(math.pi * i / 20)) for i in range(21)]
    s.ln(pts, 0.5)
    for p in pts[1::2]:
        s.cv.ellipse(p[0], p[1] + s.lw * 2, s.lw * 2.2, s.lw * 2.8, fill="#ffd77a")
        s.light(p[0], p[1], s.ch * 0.25, (255, 214, 140), 0.2)


def _road(s: Stage):
    hy = _horizon(s)
    far = mix(rgb(s.look["ground"]["mid"]), rgb(s.sky_cols()[1]), 0.4)
    _hills(s, hy + s.ch * 0.05, far, s.ch * 0.4, 2)
    s.cv.polygon([(0, hy + s.ch * 0.1), (s.W, hy + s.ch * 0.1), (s.W, s.H), (0, s.H)], fill=s.look["ground"]["grass2"])
    vx = s.W / 2
    s.poly([(vx - s.W * 0.02, hy + s.ch * 0.1), (vx + s.W * 0.02, hy + s.ch * 0.1), (s.W * 1.2, s.H), (-s.W * 0.2, s.H)], s.look["ground"]["road"], 0.8)
    for k in range(7):
        t0, t1 = (k / 7) ** 1.8, ((k + 0.45) / 7) ** 1.8
        y0 = hy + s.ch * 0.1 + (s.H - hy) * t0
        y1 = hy + s.ch * 0.1 + (s.H - hy) * t1
        w0, w1 = s.W * 0.003 + s.W * 0.02 * t0, s.W * 0.003 + s.W * 0.02 * t1
        s.cv.polygon([(vx - w0, y0), (vx + w0, y0), (vx + w1, y1), (vx - w1, y1)], fill="#f2d36b")
    for k in range(6):  # poles shrinking toward the horizon
        t = (k + 1) / 6
        x = vx + s.W * 0.55 * t ** 1.4 * s.sun_dir
        y = hy + s.ch * 0.1 + (s.H - hy) * t ** 1.6
        hh = s.ch * 1.6 * t ** 1.3
        s.rect(x, y - hh, s.lw * 2 * (1 + 3 * t), hh, s.pick(s.look["woods"]), 0.5)
    for k in range(5):
        t = (k + 1) / 5
        _tree(s, vx - s.W * 0.6 * t ** 1.3 * s.sun_dir, hy + s.ch * 0.1 + (s.H - hy) * t ** 1.6, s.ch * 1.4 * t ** 1.2)


SETS = {"blank": _blank, "room": _room, "bedroom": _bedroom, "office": _office, "kitchen": _kitchen,
        "classroom": _classroom, "hallway": _hallway, "lab": _lab, "store": _store, "basement": _basement,
        "elevator": _elevator, "stairwell": _stairwell, "parking": _parking, "street": _street, "city": _city,
        "alley": _alley, "forest": _forest, "field": _field, "beach": _beach, "space": _space, "rooftop": _rooftop,
        "road": _road}


# ---------------------------------------------------------------------------- light and grade
def _grade(img: Image.Image, st: Stage, s: float, interior: bool) -> Image.Image:
    a = np.asarray(img).astype(np.float32) / 255.0
    h, w = a.shape[:2]
    tod = st.tod
    if tod == "night":
        m = np.array(st.look["night_mult"], np.float32)
        a = a * (m if interior else m * np.array([0.92, 0.95, 1.0], np.float32))
    elif tod == "dusk":
        a = a * np.array(st.look["dusk_tint"], np.float32)
    if st.lights:
        # light pools are soft: work them out at a quarter size and scale up
        q = 4
        hq, wq = max(2, h // q), max(2, w // q)
        yy, xx = np.mgrid[0:hq, 0:wq].astype(np.float32)
        add = np.zeros((hq, wq, 3), np.float32)
        for (lx, ly, rad, col, k) in st.lights[:24]:
            cx, cy, r = lx * s / q, ly * s / q, max(1.0, rad * s / q)
            d2 = ((xx - cx) ** 2 + (yy - cy) ** 2) / (r * r)
            f = np.exp(-d2 * 2.2) * k
            add += f[..., None] * (np.array(col, np.float32) / 255.0)
        big = np.stack([np.asarray(Image.fromarray(add[..., c]).resize((w, h), Image.BILINEAR)) for c in range(3)], axis=-1)
        a = a + big * (0.55 if tod == "day" else 0.75) * (1.0 - a * 0.5)
    # gentle vignette
    yy = np.linspace(-1, 1, h, dtype=np.float32)[:, None]
    xx = np.linspace(-1, 1, w, dtype=np.float32)[None, :]
    v = 1.0 - 0.16 * np.clip((xx ** 2 + yy ** 2) - 0.35, 0, None)
    a = a * v[..., None]
    return Image.fromarray(np.clip(a * 255.0 + 0.5, 0, 255).astype(np.uint8), "RGB")


def render_set(spec: dict, w: int, h: int, design_w: int, design_h: int, gy: float, char_h: float, look: str,
               salt: str = "", default_tod: str = "day") -> Image.Image:
    lk = LOOKS[look]
    tod = spec.get("time_of_day") or default_tod
    if tod not in ("day", "dusk", "night"):
        tod = "night" if tod in ("evening", "late") else "day"
    tpl = spec.get("template", "blank")
    fn = SETS.get(tpl)
    if fn is None:
        fn = _room if tpl not in EXTERIORS else _street
    wx = spec.get("weather") or "clear"
    if wx == "snow" and tpl in EXTERIORS:
        lk = _snowy(lk)
    img = Image.new("RGB", (w, h), rgb(lk["walls"][0]))
    cv = Canvas(img, design_w, design_h, screen_space=True)
    st = Stage(cv, design_w, design_h, gy, char_h, place_seed(spec, salt), lk, tod)
    st.wx = wx
    fn(st)
    cv.flush()
    return _grade(img, st, w / design_w, tpl not in EXTERIORS)
