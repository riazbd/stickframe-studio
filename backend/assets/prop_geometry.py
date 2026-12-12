"""Original procedural prop geometry (no external artwork).

Units: a standing character is 100 units tall. Origin is the prop anchor:
  bottom  - resting point on the ground/table (most props)
  center  - wall-mounted or floating graphics
  grip    - where a hand holds a handheld prop
Each prop returns primitives with *roles*; a style maps roles to its own colors and line
treatment (B1 sketch + marker fill, B4 flat paint + cel shade + heavy contour).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable

from ..rendering.sketch import arc, cubic, ellipse_pts, quad, rect_pts, round_rect_pts, rotate

Point = tuple[float, float]


@dataclass
class Prim:
    kind: str                       # poly | line | ellipse
    pts: list[Point] | None = None
    ell: tuple[float, float, float, float] | None = None  # cx, cy, rx, ry
    role: str = "body"              # body/accent/accent2/dark/light/glass/metal/paper/wood/glow/skin/none/ink
    stroke: bool = True
    closed: bool = True
    width: float = 1.0
    shade: bool = True              # eligible for cel shading
    opacity: float = 1.0


@dataclass
class PropDef:
    id: str
    name: str
    anchor: str
    size: tuple[float, float]       # approx w, h in units (for layout/UI)
    draw: Callable[[dict], list[Prim]]
    defaults: dict[str, Any] = field(default_factory=dict)
    states: dict[str, str] = field(default_factory=dict)  # param -> description
    grip: Point = (0.0, 0.0)        # hand position relative to anchor (handheld)
    handheld: bool = False
    tags: tuple[str, ...] = ()
    emits_light: str | None = None  # param controlling an emitted light


def P(pts, role="body", **kw) -> Prim:
    return Prim("poly", list(pts), role=role, **kw)


def L(pts, role="ink", **kw) -> Prim:
    return Prim("line", list(pts), role=role, closed=False, **kw)


def E(cx, cy, rx, ry, role="body", **kw) -> Prim:
    return Prim("ellipse", ell=(cx, cy, rx, ry), role=role, **kw)


def _f(p: dict, k: str, d: float = 0.0) -> float:
    try:
        return float(p.get(k, d))
    except (TypeError, ValueError):
        return d


# ----------------------------------------------------------------------------- household
def phone(p):
    on = _f(p, "screen", 0)
    buzz = _f(p, "buzz", 0)
    dx = math.sin(_f(p, "_t", 0) * 70) * 0.6 * buzz
    body = round_rect_pts(-4 + dx, -13, 8, 14, 1.4)
    out = [P(body, "dark"), P(round_rect_pts(-3.2 + dx, -12, 6.4, 11.4, 0.8), "glass" if on < 0.5 else "glow", stroke=False, shade=False)]
    if on >= 0.5:
        out.append(L([(-2 + dx, -9), (2 + dx, -9)], "dark", width=0.6))
        out.append(L([(-2 + dx, -7), (1 + dx, -7)], "dark", width=0.6))
    return out


def door(p):
    o = max(0.0, min(1.0, _f(p, "open", 0)))
    w, h = 46, 112
    frame = rect_pts(-w / 2 - 3, -h - 3, w + 6, h + 3)
    out = [P(frame, "wood"), P(rect_pts(-w / 2, -h, w, h), "dark", stroke=False, shade=False)]
    # the slab swings toward the viewer: its visible width shrinks and it skews
    vis = w * (1 - 0.85 * o)
    skew = 8 * o
    slab = [(-w / 2, -h), (-w / 2 + vis, -h - skew), (-w / 2 + vis, 0 + skew * 0.3), (-w / 2, 0)]
    out.append(P(slab, "body"))
    if vis > 8:
        kx = -w / 2 + vis - 6 * (1 - o * 0.5)
        out.append(E(kx, -h * 0.47, 2.2, 2.2, "metal"))
        out.append(P(rect_pts(-w / 2 + vis * 0.18, -h * 0.9, vis * 0.64, h * 0.32), "body", width=0.6, shade=False))
    return out


def lamp(p):
    on = _f(p, "on", 1)
    out = [P([(-9, 0), (9, 0), (6, -3), (-6, -3)], "dark"), L([(0, -3), (0, -78)], "dark", width=1.6),
           P([(-13, -72), (13, -72), (8, -92), (-8, -92)], "accent" if on < 0.5 else "glow")]
    return out


def flashlight(p):
    return [P(round_rect_pts(-3, -2.2, 12, 4.4, 1.2), "dark"), P([(9, -3.2), (13, -3.8), (13, 3.8), (9, 3.2)], "metal"),
            E(13.2, 0, 0.8, 3.4, "glow" if _f(p, "on", 1) > 0.5 else "glass", stroke=False)]


def clock(p):
    tm = _f(p, "time", 3.0)
    r = 11
    out = [E(0, 0, r + 1.5, r + 1.5, "dark"), E(0, 0, r, r, "paper")]
    for i in range(12):
        a = math.radians(i * 30)
        out.append(L([(math.sin(a) * r * 0.8, -math.cos(a) * r * 0.8), (math.sin(a) * r * 0.92, -math.cos(a) * r * 0.92)], "ink", width=0.5))
    ha = math.radians((tm % 12) * 30)
    ma = math.radians((tm % 1) * 360)
    out.append(L([(0, 0), (math.sin(ha) * r * 0.5, -math.cos(ha) * r * 0.5)], "ink", width=1.2))
    out.append(L([(0, 0), (math.sin(ma) * r * 0.78, -math.cos(ma) * r * 0.78)], "accent", width=0.8))
    return out


def key(p):
    return [E(-3, 0, 2.6, 2.6, "metal"), P([(-0.6, -0.8), (6, -0.8), (6, 0.8), (-0.6, 0.8)], "metal"),
            P([(4, 0.8), (5, 0.8), (5, 2.6), (4, 2.6)], "metal"), P([(2.4, 0.8), (3.3, 0.8), (3.3, 2), (2.4, 2)], "metal")]


def box(p):
    o = _f(p, "open", 0)
    out = [P(rect_pts(-14, -20, 28, 20), "wood"), L([(-14, -12), (14, -12)], "ink", width=0.5)]
    lid_a = -110 * o
    out.append(P(rotate([(-14, -20), (14, -20), (14, -23), (-14, -23)], lid_a, (-14, -20)), "wood"))
    return out


def book(p):
    o = _f(p, "open", 0)
    if o < 0.5:
        return [P(rect_pts(-6, -15, 12, 15), "accent"), P(rect_pts(-6, -15, 2, 15), "dark", stroke=False)]
    return [P([(-12, -11), (0, -9), (0, 0), (-12, -2)], "paper"), P([(12, -11), (0, -9), (0, 0), (12, -2)], "paper"),
            L([(-10, -7), (-2, -6)], "ink", width=0.4), L([(-10, -5), (-2, -4)], "ink", width=0.4),
            L([(2, -6), (10, -7)], "ink", width=0.4), L([(2, -4), (9, -5)], "ink", width=0.4)]


def cup(p):
    out = [P([(-4, -9), (4, -9), (3.2, 0), (-3.2, 0)], "accent"), L(arc(4.6, -5.5, 2.2, 2.4, -90, 90, 8), "ink", width=0.9)]
    if _f(p, "steam", 1) > 0.5:
        t = _f(p, "_t", 0)
        for i, x in enumerate((-1.5, 1.5)):
            ph = t * 2 + i
            out.append(L([(x, -11), (x + math.sin(ph) * 1.2, -14), (x - math.sin(ph) * 1.2, -17)], "light", width=0.5, shade=False))
    return out


def laptop(p):
    on = _f(p, "screen", 1)
    return [P([(-13, -16), (13, -16), (12, -1), (-12, -1)], "dark"),
            P([(-11, -14.5), (11, -14.5), (10.2, -2.5), (-10.2, -2.5)], "glow" if on > 0.5 else "glass", stroke=False, shade=False),
            P([(-15, -1), (15, -1), (17, 1.5), (-17, 1.5)], "metal")]


def note(p):
    lines = int(_f(p, "lines", 3))
    out = [P([(-6, -16), (6, -15), (6.5, 0), (-6.5, -0.6)], "paper")]
    for i in range(lines):
        y = -12.5 + i * 3.2
        out.append(L([(-4, y), (3.5 - (i % 2) * 2, y + 0.3)], "ink", width=0.8))  # 0.4 vanished: an empty card
    return out


def sign(p):
    return [L([(0, 0), (0, -40)], "wood", width=2.4), P([(-18, -62), (18, -62), (18, -40), (-18, -40)], "accent"),
            P([(0, -58), (5, -45), (-5, -45)], "paper", width=0.6), L([(0, -55), (0, -50)], "ink", width=0.8)]


def chair(p):
    return [P(rect_pts(-12, -26, 24, 3), "wood"), L([(-11, -23), (-12, 0)], "wood", width=1.6), L([(11, -23), (12, 0)], "wood", width=1.6),
            L([(-11, -26), (-11, -52)], "wood", width=1.6), L([(-11, -50), (-2, -50)], "wood", width=1.4), L([(-11, -42), (-2, -42)], "wood", width=1.0)]


def table(p):
    return [P(rect_pts(-34, -44, 68, 4), "wood"), L([(-30, -40), (-30, 0)], "wood", width=1.8), L([(30, -40), (30, 0)], "wood", width=1.8)]


def bed(p):
    return [P(rect_pts(-55, -24, 110, 14), "body"), P(rect_pts(-55, -10, 110, 4), "wood"), P(round_rect_pts(-52, -30, 24, 8, 3), "paper"),
            P([(-24, -26), (55, -26), (55, -16), (-24, -14)], "accent"), L([(-55, -6), (-55, 0)], "wood", width=1.6), L([(55, -6), (55, 0)], "wood", width=1.6),
            L([(-57, -40), (-57, 0)], "wood", width=2.0)]


def window(p):
    night = _f(p, "night", 0)
    curtain = _f(p, "curtain", 0)
    out = [P(rect_pts(-22, -28, 44, 56), "wood"), P(rect_pts(-19, -25, 38, 50), "glass" if night < 0.5 else "dark", stroke=False, shade=False),
           L([(0, -25), (0, 25)], "wood", width=1.2), L([(-19, 0), (19, 0)], "wood", width=1.2)]
    if night >= 0.5:
        out.append(E(10, -14, 3.5, 3.5, "light", stroke=False, shade=False))
    if curtain > 0:
        cw = 19 * curtain
        out.append(P([(-21, -28), (-21 + cw, -28), (-21 + cw * 0.8, 26), (-21, 26)], "accent2"))
        out.append(P([(21, -28), (21 - cw, -28), (21 - cw * 0.8, 26), (21, 26)], "accent2"))
    return out


def tree(p):
    sway = math.sin(_f(p, "_t", 0) * 1.1 + _f(p, "seed", 0)) * _f(p, "wind", 0.5) * 2
    return [P([(-5, 0), (5, 0), (3.5, -70), (-3.5, -70)], "wood"),
            L([(0, -50), (-14 + sway, -78)], "wood", width=1.6), L([(1, -58), (16 + sway, -86)], "wood", width=1.4),
            E(0 + sway, -110, 34, 38, "accent2"), E(-20 + sway, -88, 18, 16, "accent2"), E(20 + sway, -92, 20, 17, "accent2")]


def backpack(p):
    return [P(round_rect_pts(-9, -24, 18, 24, 5), "accent"), P(round_rect_pts(-6, -12, 12, 9, 2), "accent2"), L(arc(0, -24, 5, 4, 180, 360, 8), "ink", width=1.2)]


def map_(p):
    o = _f(p, "open", 1)
    w = 10 + 12 * o
    return [P([(-w, -16), (-w / 3, -14), (w / 3, -16), (w, -14), (w, 0), (w / 3, -2), (-w / 3, 0), (-w, -2)], "paper"),
            L([(-w * 0.7, -10), (-w * 0.2, -6), (w * 0.3, -9), (w * 0.6, -4)], "accent", width=0.6),
            L([(w * 0.55, -6), (w * 0.7, -3)], "accent", width=0.8), L([(w * 0.7, -6), (w * 0.55, -3)], "accent", width=0.8)]


def candle(p):
    t = _f(p, "_t", 0)
    lit = _f(p, "lit", 1)
    out = [P(rect_pts(-2.5, -12, 5, 12), "paper"), L([(0, -12), (0, -13.5)], "ink", width=0.5)]
    if lit > 0.5:
        fl = 1 + 0.12 * math.sin(t * 13) + 0.06 * math.sin(t * 31)
        out.append(P(cubic((0, -13), (-2.2, -15), (-0.5, -18 * fl), (0, -20 * fl), 6) + cubic((0, -20 * fl), (0.5, -18 * fl), (2.2, -15), (0, -13), 6), "glow", stroke=False, shade=False))
    return out


def radio(p):
    return [P(round_rect_pts(-12, -14, 24, 14, 2), "accent"), E(-5, -7, 4.2, 4.2, "dark"), P(rect_pts(2, -11, 8, 3), "glass", stroke=False),
            L([(6, -14), (12, -26)], "metal", width=0.8)]


def bulb(p):
    on = _f(p, "on", 1)
    return [E(0, -11, 7, 7.5, "glow" if on > 0.5 else "glass"), P(rect_pts(-3, -4.5, 6, 4.5), "metal"),
            L([(-1.6, -9), (0, -12), (1.6, -9)], "ink", width=0.5)]


def umbrella(p):
    o = _f(p, "open", 1)
    w = 6 + 18 * o
    return [L([(0, 0), (0, -38)], "dark", width=1.1), L(arc(-2, 0, 2, 2, 0, 180, 6), "dark", width=1.1),
            P([(-w, -36 + 8 * (1 - o))] + quad((-w, -36 + 8 * (1 - o)), (0, -52 - 4 * o), (w, -36 + 8 * (1 - o)), 10) + [(w, -36 + 8 * (1 - o))], "accent")]


def coin(p):
    return [E(0, -4, 4, 4, "accent"), E(0, -4, 2.6, 2.6, "accent", width=0.5, shade=False)]


def heart(p):
    pts = cubic((0, -2), (-12, -10), (-6, -18), (0, -12), 10) + cubic((0, -12), (6, -18), (12, -10), (0, -2), 10)
    return [P(pts, "accent")]


def arrow(p):
    bend = _f(p, "bend", 0.4)
    pts = quad((-20, 0), (0, -20 * bend), (20, 0), 14)
    return [L(pts, "accent", width=1.6), L([(14, -5), (20, 0), (13, 3)], "accent", width=1.6)]


def question_mark(p):
    return [L(cubic((-5, -14), (-5, -22), (6, -22), (5, -14), 10) + quad((5, -14), (0, -10), (0, -5), 6), "accent", width=2.2), E(0, 0, 1.4, 1.4, "accent", stroke=False)]


def exclamation(p):
    return [P([(-2, -20), (2, -20), (1, -5), (-1, -5)], "accent"), E(0, 0, 1.6, 1.6, "accent", stroke=False)]


def hourglass(p):
    s = max(0.0, min(1.0, _f(p, "sand", 0.5)))
    out = [P(rect_pts(-7, -22, 14, 2), "wood"), P(rect_pts(-7, -2, 14, 2), "wood"),
           P([(-5.5, -20), (5.5, -20), (0.8, -11), (5.5, -2), (-5.5, -2), (-0.8, -11)], "glass", shade=False)]
    top = 1 - s
    if top > 0.02:
        out.append(P([(-4.5 * top, -11 - 8 * top), (4.5 * top, -11 - 8 * top), (0.6, -11.5), (-0.6, -11.5)], "accent", stroke=False))
    if s > 0.02:
        out.append(P([(-5 * s, -2), (5 * s, -2), (0, -2 - 7 * s)], "accent", stroke=False))
    return out


def rocket(p):
    fl = _f(p, "flame", 1)
    out = [P(cubic((-6, -6), (-6, -24), (0, -34), (0, -34), 8) + cubic((0, -34), (0, -34), (6, -24), (6, -6), 8), "paper"),
           E(0, -21, 2.6, 2.6, "glass"), P([(-6, -12), (-11, -2), (-6, -6)], "accent"), P([(6, -12), (11, -2), (6, -6)], "accent")]
    if fl > 0.3:
        t = _f(p, "_t", 0)
        ln = 8 + 2 * math.sin(t * 25)
        out.append(P([(-4, -5), (0, -5 + ln), (4, -5)], "glow", stroke=False, shade=False))
    return out


def globe(p):
    return [E(0, -12, 11, 11, "glass"), P([(-6, -18), (0, -20), (3, -14), (-2, -10), (-7, -13)], "accent2", stroke=False),
            P([(3, -8), (8, -10), (8, -4), (4, -3)], "accent2", stroke=False), L(arc(0, -12, 11, 11, -60, 60, 10), "ink", width=0.5)]


def battery(p):
    lv = max(0.0, min(1.0, _f(p, "level", 0.6)))
    role = "accent2" if lv > 0.3 else "accent"
    return [P(round_rect_pts(-5, -20, 10, 18, 1.5), "paper"), P(rect_pts(-2, -22, 4, 2), "dark"),
            P(rect_pts(-3.5, -3.5 - 15 * lv, 7, 15 * lv), role, stroke=False, shade=False)]


def brain(p):
    """Front-view brain icon: scalloped outline (lobes), a midline and two folds per hemisphere."""
    pts = []
    n = 72
    for i in range(n):
        a = 2 * math.pi * i / n
        top = math.sin(a) < 0                      # upper half (screen y up)
        rx, ry = 12.0, (9.5 if top else 7.0)
        bump = 1.0 + 0.085 * abs(math.cos(a * 4.5)) if top else 1.0 + 0.05 * abs(math.cos(a * 3))
        pts.append((math.cos(a) * rx * bump, -9.5 + math.sin(a) * ry * bump))
    return [P(pts, "flesh"),
            L(quad((0, -18.5), (-1.2, -10), (0, -3.2), 8), "ink", width=0.55),
            L(quad((-9, -12), (-5.5, -15.5), (-3, -11), 7), "ink", width=0.45),
            L(quad((-8.5, -6.5), (-5, -9.5), (-2.5, -5.5), 7), "ink", width=0.45),
            L(quad((9, -12), (5.5, -15.5), (3, -11), 7), "ink", width=0.45),
            L(quad((8.5, -6.5), (5, -9.5), (2.5, -5.5), 7), "ink", width=0.45)]


def calendar(p):
    return [P(rect_pts(-9, -18, 18, 18), "paper"), P(rect_pts(-9, -18, 18, 5), "accent"),
            L([(-5, -9), (5, -9)], "ink", width=0.4), L([(-5, -6), (5, -6)], "ink", width=0.4), L([(-5, -3), (2, -3)], "ink", width=0.4)]


def house(p):
    lit = _f(p, "lit", 0)
    return [P(rect_pts(-15, -20, 30, 20), "body"), P([(-18, -20), (0, -34), (18, -20)], "accent"),
            P(rect_pts(-4, -11, 8, 11), "wood"), P(rect_pts(7, -16, 6, 5), "glow" if lit > 0.5 else "glass")]


def star(p):
    pts = []
    for i in range(10):
        a = math.radians(-90 + i * 36)
        r = 9 if i % 2 == 0 else 4
        pts.append((math.cos(a) * r, -9 + math.sin(a) * r))
    return [P(pts, "accent")]


def chart(p):
    g = max(0.0, min(1.0, _f(p, "growth", 1)))
    hs = [8, 13, 11, 20]
    out = [L([(-15, -26), (-15, 0), (17, 0)], "ink", width=1.0)]
    for i, h in enumerate(hs):
        out.append(P(rect_pts(-12 + i * 7, -h * g, 5, h * g), "accent2" if i < 3 else "accent", shade=False))
    return out


def lock(p):
    lk = _f(p, "locked", 1)
    lift = 0 if lk > 0.5 else 4
    return [L(arc(0, -12 - lift, 4.5, 5, 180, 360, 10) + [(4.5, -12 - lift + 3)], "metal", width=1.6),
            P(round_rect_pts(-6.5, -12, 13, 12, 1.5), "accent"), E(0, -7, 1.4, 1.4, "dark", stroke=False)]


def eye(p):
    o = max(0.05, _f(p, "open", 1))
    return [P(cubic((-12, 0), (-6, -8 * o), (6, -8 * o), (12, 0), 10) + cubic((12, 0), (6, 8 * o), (-6, 8 * o), (-12, 0), 10), "paper"),
            E(_f(p, "look", 0) * 4, 0, 4 * min(1, o * 1.4), 4 * min(1, o * 1.4), "dark", stroke=False)]


def paper_plane(p):
    return [P([(-10, 0), (10, -6), (-3, 4)], "paper"), P([(10, -6), (-3, 4), (-2, 8)], "paper"), L([(10, -6), (-4, 1)], "ink", width=0.4)]


def bottle(p):
    return [P(round_rect_pts(-3, -14, 6, 14, 1.5), "glass"), P(rect_pts(-1.5, -17, 3, 3), "accent"), P(rect_pts(-3, -9, 6, 4), "accent2", stroke=False)]


def tv(p):
    on = _f(p, "on", 1)
    st = _f(p, "static", 0)
    out = [P(round_rect_pts(-16, -24, 32, 22, 2), "dark"), P(round_rect_pts(-13.5, -21.5, 27, 17, 1.2), "glow" if on > 0.5 else "glass", stroke=False, shade=False),
           L([(-6, -2), (-8, 0)], "dark", width=1.2), L([(6, -2), (8, 0)], "dark", width=1.2)]
    if on > 0.5 and st > 0.3:
        t = int(_f(p, "_t", 0) * 20)
        for i in range(5):
            y = -20 + ((i * 37 + t * 13) % 15)
            out.append(L([(-12, y), (12, y)], "light", width=0.4, shade=False))
    return out


def mirror(p):
    return [P(round_rect_pts(-14, -50, 28, 46, 12), "wood"), P(round_rect_pts(-11.5, -47.5, 23, 41, 10), "glass", stroke=False, shade=False),
            L([(-6, -40), (-1, -44)], "light", width=0.5, shade=False)]


def shadow_figure(p):
    """Threat silhouette for suspense scenes: tall, featureless, glowing eyes optional."""
    reach = _f(p, "reach", 0)
    eyes = _f(p, "eyes", 0)
    body = (cubic((-14, 0), (-16, -50), (-12, -90), (0, -118), 12) + cubic((0, -118), (12, -90), (16, -50), (14, 0), 12))
    out = [P(body, "dark", stroke=False, shade=False), E(0, -112, 12, 13, "dark", stroke=False, shade=False)]
    if reach > 0.05:
        out.append(L([(10, -80), (10 + 30 * reach, -78 + 6 * reach), (16 + 42 * reach, -70)], "dark", width=3.2, shade=False))
    if eyes > 0.05:
        out.append(E(-4, -113, 1.6, 1.0, "glow", stroke=False, shade=False, opacity=eyes))
        out.append(E(4, -113, 1.6, 1.0, "glow", stroke=False, shade=False, opacity=eyes))
    return out


def footprints(p):
    n = int(_f(p, "count", 4))
    out = []
    for i in range(n):
        x = i * 12
        y = -2 if i % 2 else 2
        out.append(E(x, y, 3.2, 1.6, "dark", stroke=False, shade=False, opacity=0.8))
    return out


def elevator_panel(p):
    lit = int(_f(p, "lit", -1))
    out = [P(round_rect_pts(-5, -30, 10, 30, 1.5), "metal")]
    for i in range(5):
        out.append(E(0, -26 + i * 5.5, 1.8, 1.8, "glow" if i == lit else "dark", stroke=False, shade=False))
    return out


def crate_stack(p):
    return [P(rect_pts(-20, -18, 20, 18), "wood"), P(rect_pts(0, -18, 20, 18), "wood"), P(rect_pts(-10, -36, 20, 18), "wood"),
            L([(-20, 0), (0, -18)], "ink", width=0.5), L([(0, 0), (20, -18)], "ink", width=0.5)]


def car(p):
    lights = _f(p, "lights", 0)
    out = [P([(-45, -8), (-42, -22), (-22, -24), (-12, -36), (20, -36), (32, -24), (46, -20), (46, -8)], "accent"),
           P([(-9, -33), (6, -33), (6, -25), (-17, -25)], "glass", shade=False), P([(9, -33), (19, -33), (28, -25), (9, -25)], "glass", shade=False),
           E(-27, -8, 8, 8, "dark"), E(28, -8, 8, 8, "dark"), E(-27, -8, 3, 3, "metal", stroke=False), E(28, -8, 3, 3, "metal", stroke=False)]
    out.append(E(44, -17, 2.5, 2, "glow" if lights > 0.5 else "light", stroke=False))
    return out


def phone_booth(p):
    return [P(rect_pts(-16, -100, 32, 100), "accent"), P(rect_pts(-12, -86, 24, 70), "glass", stroke=False, shade=False),
            P(rect_pts(-16, -100, 32, 8), "dark")]


def streetlight(p):
    on = _f(p, "on", 1)
    return [L([(0, 0), (0, -150)], "dark", width=2.2), L(quad((0, -150), (2, -160), (18, -158), 8), "dark", width=2.0),
            P([(10, -160), (28, -160), (24, -152), (14, -152)], "glow" if on > 0.5 else "dark")]


# ----------------------------------------------------------------------------- money
# Owner 2026-12-12: "same coin drawing every place" - money videos had only a coin and a chart to draw.
def wallet(p):
    return [P(rect_pts(-8, -21, 14, 6), "paper"), L([(-5, -18), (2, -18)], "ink", width=0.5),
            P(round_rect_pts(-12, -16, 24, 16, 2.2), "dark"), L([(-12, -10), (12, -10)], "ink", width=0.6),
            P(round_rect_pts(5, -12.5, 7, 5, 1.2), "accent")]


def credit_card(p):
    return [P(round_rect_pts(-13, -17, 26, 17, 2), "accent"), P(rect_pts(-13, -14, 26, 3), "dark", stroke=False),
            P(round_rect_pts(-10, -9.5, 5, 4, 0.8), "metal"),
            L([(-10, -3.5), (3, -3.5)], "ink", width=0.6), L([(6, -3.5), (10, -3.5)], "ink", width=0.6)]


def cash(p):
    out = []
    for dx, dy, role in ((-4, -6, "paper"), (-2, -3, "paper"), (0, 0, "accent")):
        out.append(P(rect_pts(-15 + dx, -16 + dy, 30, 16), role))
    out += [E(0, -8, 5, 4.5, "paper"), E(-11, -12.5, 1.4, 1.4, "ink", stroke=False), E(11, -3.5, 1.4, 1.4, "ink", stroke=False),
            L([(-12, -8), (-7, -8)], "ink", width=0.5), L([(7, -8), (12, -8)], "ink", width=0.5)]
    return out


def piggy_bank(p):
    return [L(cubic((-13, -13), (-17, -13), (-17, -18), (-14, -18), 6), "ink", width=0.7),
            P(rect_pts(-8, -6, 4, 6), "accent"), P(rect_pts(4, -6, 4, 6), "accent"),
            E(0, -13, 13, 9, "accent"), P([(3, -20), (6, -26), (9, -19)], "accent"),
            E(13.5, -13, 3, 3.2, "accent"), E(12.8, -13.6, 0.5, 0.7, "dark", stroke=False), E(14.4, -13.6, 0.5, 0.7, "dark", stroke=False),
            E(7, -16, 0.9, 0.9, "dark", stroke=False), L([(-7, -21.4), (-1.5, -21.4)], "dark", width=1.3)]


def receipt(p):
    zig = [(8, -3)] + [(8 - 2 * i, -3 + (1.6 if i % 2 else 0)) for i in range(1, 9)]
    return [P([(-8, -26), (8, -26)] + zig, "paper"),
            L([(-5, -22), (5, -22)], "ink", width=0.5), L([(-5, -18.5), (3, -18.5)], "ink", width=0.5),
            L([(-5, -15), (4, -15)], "ink", width=0.5), L([(-5, -11.5), (2, -11.5)], "ink", width=0.5),
            L([(-5, -7.5), (5, -7.5)], "accent", width=1.0)]


def shopping_cart(p):
    out = [L([(-18, -30), (-13, -27), (-9, -11), (13, -11)], "dark", width=1.1),
           P([(-13, -27), (17, -27), (13, -14), (-10, -14)], "metal")]
    out += [L([(x, -27), (x - 0.8 * (x > 0) + 0.4, -14)], "ink", width=0.45) for x in (-6, 0, 6, 12)]
    out += [L([(-9, -11), (-11, -6), (13, -6)], "dark", width=1.0), E(-7, -3, 2.6, 2.6, "dark"), E(10, -3, 2.6, 2.6, "dark")]
    return out


def price_tag(p):
    return [P([(-12, -16), (5, -16), (12, -9), (5, -2), (-12, -2)], "accent"), E(5, -9, 1.6, 1.6, "paper"),
            L(quad((6.5, -9), (12, -16), (17, -14), 6), "ink", width=0.6),
            L([(-8, -11), (0, -11)], "ink", width=0.7), L([(-8, -7), (-2, -7)], "ink", width=0.7)]


def calculator(p):
    out = [P(round_rect_pts(-8, -24, 16, 24, 1.6), "dark"), P(rect_pts(-6, -22, 12, 5), "glass", shade=False)]
    for r in range(3):
        for c in range(3):
            out.append(P(rect_pts(-6 + c * 4.3, -14.5 + r * 4.3, 3.2, 3), "accent" if (r, c) == (2, 2) else "paper"))
    return out


def bank(p):
    out = [P([(-25, -27), (0, -38), (25, -27)], "accent"), P(rect_pts(-23, -27, 46, 3), "paper"), P(rect_pts(-24, -4, 48, 4), "paper")]
    out += [P(rect_pts(x, -24, 4.5, 20), "paper") for x in (-19, -9.5, 5, 14.5)]
    return out


def ruler(p):
    """A ruler; state "length" 0..1 shrinks it from the right (inflation scripts: "the ruler shortens")."""
    n = max(0.15, min(1.0, _f(p, "length", 1.0)))
    w = 60 * n
    out = [P(rect_pts(-30, -10, w, 10), "wood")]
    k = 0
    while k * 5 <= w - 1:
        x = -30 + k * 5
        out.append(L([(x, -10), (x, -10 + (4.5 if k % 2 == 0 else 2.5))], "ink", width=0.5))
        k += 1
    return out


def scissors(p):
    return [P([(-2, -8), (13, -12), (14, -10.5), (0, -6)], "metal"), P([(-2, -6), (13, -2), (14, -3.5), (0, -8)], "metal"),
            E(-7, -10.5, 3.6, 2.6, "accent"), E(-7, -3.5, 3.6, 2.6, "accent"), E(0, -7, 0.9, 0.9, "dark", shade=False)]


def printer(p):
    """A money printer: a bill coming out of the front slot."""
    return [P(rect_pts(-12, -34, 24, 7), "paper"), P(round_rect_pts(-19, -28, 38, 19, 2.5), "dark"),
            P(rect_pts(-17, -9, 34, 3), "dark"), L([(-14, -13), (14, -13)], "ink", width=0.8),
            P(rect_pts(-11, -12, 22, 9), "paper"), E(0, -7.5, 2.6, 2.6, "accent"),
            E(14, -23, 1.3, 1.3, "accent", stroke=False, shade=False)]


PROPS: dict[str, PropDef] = {}


def _reg(id_, name, anchor, size, fn, defaults=None, states=None, grip=(0, 0), handheld=False, tags=(), light=None):
    PROPS[id_] = PropDef(id_, name, anchor, size, fn, defaults or {}, states or {}, grip, handheld, tuple(tags), light)


_reg("phone", "Phone", "grip", (8, 14), phone, {"screen": 0, "buzz": 0}, {"screen": "0 off / 1 on", "buzz": "0..1 vibration"}, (0, -5), True, ("tech",), "screen")
_reg("door", "Door", "bottom", (52, 115), door, {"open": 0}, {"open": "0 closed .. 1 open"}, tags=("house", "threat"))
_reg("lamp", "Floor lamp", "bottom", (26, 92), lamp, {"on": 1}, {"on": "0/1"}, tags=("house",), light="on")
_reg("flashlight", "Flashlight", "grip", (16, 8), flashlight, {"on": 1}, {"on": "0/1"}, (2, 0), True, ("survival",), "on")
_reg("clock", "Wall clock", "center", (26, 26), clock, {"time": 3.0}, {"time": "hours 0..12 (animate to spin hands)"}, tags=("time",))
_reg("key", "Key", "grip", (12, 6), key, {}, {}, (-3, 0), True, ("object",))
_reg("box", "Box", "bottom", (28, 23), box, {"open": 0}, {"open": "0..1 lid"}, (0, -10), False, ("object",))
_reg("book", "Book", "grip", (24, 16), book, {"open": 0}, {"open": "0/1"}, (0, -6), True, ("learning",))
_reg("cup", "Cup", "grip", (10, 10), cup, {"steam": 1}, {"steam": "0/1"}, (0, -4), True, ("house",))
_reg("laptop", "Laptop", "bottom", (34, 18), laptop, {"screen": 1}, {"screen": "0/1"}, tags=("tech",), light="screen")
_reg("note", "Note", "grip", (14, 16), note, {"lines": 3}, {"lines": "number of scribbled lines"}, (0, -6), True, ("clue",))
_reg("sign", "Warning sign", "bottom", (36, 62), sign, {}, {}, tags=("warning",))
_reg("chair", "Chair", "bottom", (26, 52), chair, {}, {}, tags=("house",))
_reg("table", "Table", "bottom", (70, 44), table, {}, {}, tags=("house",))
_reg("bed", "Bed", "bottom", (114, 40), bed, {}, {}, tags=("house",))
_reg("window", "Window", "center", (46, 58), window, {"night": 0, "curtain": 0}, {"night": "0/1", "curtain": "0..1 closed"}, tags=("house",))
_reg("tree", "Tree", "bottom", (76, 150), tree, {"wind": 0.5, "seed": 0}, {"wind": "0..1 sway"}, tags=("nature",))
_reg("backpack", "Backpack", "grip", (18, 26), backpack, {}, {}, (0, -22), True, ("survival",))
_reg("map", "Map", "grip", (44, 16), map_, {"open": 1}, {"open": "0..1"}, (0, -8), True, ("survival", "clue"))
_reg("candle", "Candle", "bottom", (6, 20), candle, {"lit": 1}, {"lit": "0/1"}, tags=("light",), light="lit")
_reg("radio", "Radio", "bottom", (24, 26), radio, {}, {}, tags=("tech",))
_reg("bulb", "Idea bulb", "center", (14, 19), bulb, {"on": 1}, {"on": "0/1"}, tags=("idea",))
_reg("umbrella", "Umbrella", "grip", (48, 52), umbrella, {"open": 1}, {"open": "0..1"}, (0, -2), True, ("weather",))
_reg("coin", "Coin", "grip", (8, 8), coin, {}, {}, (0, -4), True, ("money",))
_reg("heart", "Heart", "center", (24, 16), heart, {}, {}, tags=("emotion",))
_reg("arrow", "Curved arrow", "center", (40, 20), arrow, {"bend": 0.4}, {"bend": "-1..1 curvature"}, tags=("diagram",))
_reg("question_mark", "Question mark", "center", (12, 22), question_mark, {}, {}, tags=("diagram",))
_reg("exclamation", "Exclamation", "center", (6, 22), exclamation, {}, {}, tags=("diagram",))
_reg("hourglass", "Hourglass", "bottom", (14, 22), hourglass, {"sand": 0.2}, {"sand": "0..1 fallen sand (animate for countdown)"}, tags=("time",))
_reg("rocket", "Rocket", "bottom", (22, 34), rocket, {"flame": 1}, {"flame": "0/1"}, tags=("science",))
_reg("globe", "Globe", "bottom", (22, 23), globe, {}, {}, tags=("science",))
_reg("battery", "Battery", "bottom", (10, 22), battery, {"level": 0.6}, {"level": "0..1 (animate to drain)"}, tags=("tech",))
_reg("brain", "Brain", "center", (24, 20), brain, {}, {}, tags=("psychology",))
_reg("calendar", "Calendar", "center", (18, 18), calendar, {}, {}, tags=("time",))
_reg("house", "House icon", "bottom", (36, 34), house, {"lit": 0}, {"lit": "0/1 window"}, tags=("house",))
_reg("star", "Star", "center", (18, 18), star, {}, {}, tags=("diagram",))
_reg("chart", "Bar chart", "bottom", (34, 26), chart, {"growth": 1}, {"growth": "0..1 (animate to grow bars)"}, tags=("diagram",))
_reg("lock", "Padlock", "bottom", (13, 20), lock, {"locked": 1}, {"locked": "0/1"}, tags=("security",))
_reg("eye", "Watching eye", "center", (24, 16), eye, {"open": 1, "look": 0}, {"open": "0..1", "look": "-1..1"}, tags=("threat",))
_reg("paper_plane", "Paper plane", "center", (20, 14), paper_plane, {}, {}, tags=("idea",))
_reg("bottle", "Water bottle", "grip", (6, 17), bottle, {}, {}, (0, -7), True, ("survival",))
_reg("tv", "Television", "bottom", (32, 24), tv, {"on": 1, "static": 0}, {"on": "0/1", "static": "0/1 noise"}, tags=("tech",), light="on")
_reg("mirror", "Mirror", "bottom", (28, 50), mirror, {}, {}, tags=("house", "threat"))
_reg("shadow_figure", "Shadow figure", "bottom", (32, 120), shadow_figure, {"reach": 0, "eyes": 0}, {"reach": "0..1 arm reach", "eyes": "0..1 eye glow"}, tags=("threat",))
_reg("footprints", "Footprints", "bottom", (48, 6), footprints, {"count": 4}, {"count": "1..8"}, tags=("clue", "threat"))
_reg("elevator_panel", "Elevator panel", "bottom", (10, 30), elevator_panel, {"lit": -1}, {"lit": "-1 none / 0..4 floor light"}, tags=("tech",))
_reg("crates", "Crates", "bottom", (40, 36), crate_stack, {}, {}, tags=("object",))
_reg("car", "Car", "bottom", (92, 36), car, {"lights": 0}, {"lights": "0/1"}, tags=("vehicle",), light="lights")
_reg("phone_booth", "Phone booth", "bottom", (32, 100), phone_booth, {}, {}, tags=("street",))
_reg("streetlight", "Street light", "bottom", (30, 160), streetlight, {"on": 1}, {"on": "0/1"}, tags=("street",), light="on")

_reg("wallet", "Wallet", "grip", (24, 21), wallet, {}, {}, (0, -8), True, ("money",))
_reg("credit_card", "Credit card", "grip", (26, 17), credit_card, {}, {}, (0, -8), True, ("money",))
_reg("cash", "Stack of cash", "bottom", (34, 22), cash, {}, {}, (0, -8), False, ("money",))
_reg("piggy_bank", "Piggy bank", "bottom", (34, 26), piggy_bank, {}, {}, tags=("money",))
_reg("receipt", "Receipt", "grip", (16, 26), receipt, {}, {}, (0, -14), True, ("money", "clue"))
_reg("shopping_cart", "Shopping cart", "bottom", (36, 30), shopping_cart, {}, {}, tags=("money",))
_reg("price_tag", "Price tag", "center", (29, 14), price_tag, {}, {}, tags=("money",))
_reg("calculator", "Calculator", "grip", (16, 24), calculator, {}, {}, (0, -12), True, ("money",))
_reg("bank", "Bank", "bottom", (50, 38), bank, {}, {}, tags=("money",))
_reg("ruler", "Ruler", "bottom", (60, 10), ruler, {"length": 1}, {"length": "0.15..1 (shrinks from the right)"}, tags=("money", "tools"))
_reg("scissors", "Scissors", "grip", (24, 14), scissors, {}, {}, (-7, -7), True, ("money", "tools"))
_reg("printer", "Money printer", "bottom", (40, 34), printer, {}, {}, tags=("money", "tech"))


def prop_catalog() -> list[dict]:
    return [{"id": p.id, "name": p.name, "anchor": p.anchor, "size": p.size, "states": p.states,
             "defaults": p.defaults, "handheld": p.handheld, "tags": list(p.tags)} for p in PROPS.values()]
