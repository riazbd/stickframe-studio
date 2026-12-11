"""Editor-like operations on finished ink: select -> drag -> land -> release.

The runtime moves the owner (scene_runtime.drag_phases); this module draws the operation's interface, attached to
the owner: a dashed selection box with corner handles and a mouse pointer. The UI exists only during the operation
and shares the owner's coordinates, so it can never linger or drift away from what it holds.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from ...animation.easing import ease_in_out
from ...animation.scene_runtime import drag_phases
from ...rendering.canvas import Canvas
from .color_palette import CURSOR_FILL, INK, SELECT

# pointer outline in units of its height (tip at 0,0), an ordinary arrow cursor shape
POINTER = [(0, 0), (0, 0.78), (0.2, 0.6), (0.33, 0.9), (0.44, 0.85), (0.31, 0.56), (0.56, 0.56)]


@dataclass
class Drag:
    gid: str
    t0: float
    t1: float
    m0: float       # owner starts moving
    m1: float       # owner has landed

    def active(self, t: float) -> bool:
        return self.t0 <= t <= self.t1


def drags(scene: dict) -> list[Drag]:
    out = []
    for ev in scene.get("animation_events", []):
        if ev.get("action") != "drag" or not ev.get("target"):
            continue
        t0 = float(ev.get("start", 0))
        d = max(0.05, float(ev.get("duration", 0.6)))
        m0, m1 = drag_phases(t0, d)
        out.append(Drag(ev["target"], t0, t0 + d, m0, m1))
    return out


def _dashed(cv: Canvas, a, b, color, width, dash, gap, opacity):
    L = math.dist(a, b)
    if L <= 0:
        return
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    s = 0.0
    while s < L:
        e = min(L, s + dash)
        cv.line([(a[0] + ux * s, a[1] + uy * s), (a[0] + ux * e, a[1] + uy * e)], color, width, opacity)
        s = e + gap


def draw(cv: Canvas, dg: Drag, bounds: tuple[float, float, float, float], t: float, unit: float) -> None:
    """Draw the operation's UI at time t. `bounds` is the owner's current ink box; `unit` scales the UI (design units)."""
    if not dg.active(t):
        return
    x0, y0, x1, y1 = bounds
    pad = unit * 0.9
    x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
    w, h = x1 - x0, y1 - y0
    grab = (x0 + w * 0.62, y0 + h * 0.58)
    acq = dg.m0 - dg.t0
    click = dg.t0 + acq * 0.72                  # the pointer arrives and presses
    release = dg.m1 + (dg.t1 - dg.m1) * 0.45    # the button is let go
    # selection box: from the click to the release
    if click <= t <= release:
        lw = max(1.2, unit * 0.09)
        corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        for i in range(4):
            _dashed(cv, corners[i], corners[(i + 1) % 4], SELECT, lw, unit * 0.55, unit * 0.35, 0.95)
        hs = unit * 0.32
        for (cx, cy) in corners + [((x0 + x1) / 2, y0), ((x0 + x1) / 2, y1), (x0, (y0 + y1) / 2), (x1, (y0 + y1) / 2)]:
            cv.polygon([(cx - hs, cy - hs), (cx + hs, cy - hs), (cx + hs, cy + hs), (cx - hs, cy + hs)], fill="#ffffff",
                       stroke=SELECT, width=lw, opacity=1.0)
    # pointer: glides in, presses, rides with the owner, lets go and leaves
    size = unit * 3.6
    if t < click:
        u = ease_in_out(min(1.0, (t - dg.t0) / max(1e-3, click - dg.t0)))
        start = (grab[0] + w * 0.35 + unit * 4, grab[1] + h * 0.3 + unit * 3)
        px, py = start[0] + (grab[0] - start[0]) * u, start[1] + (grab[1] - start[1]) * u
        op = min(1.0, (t - dg.t0) / 0.12)
    elif t <= release:
        px, py = grab
        op = 1.0
    else:
        u = ease_in_out(min(1.0, (t - release) / max(1e-3, dg.t1 - release)))
        px, py = grab[0] + u * unit * 2.5, grab[1] + u * unit * 1.6
        op = 1.0 - u
    pressed = click <= t <= release
    s = size * (0.92 if pressed else 1.0)
    pts = [(px + x * s, py + y * s) for x, y in POINTER]
    cv.polygon(pts, fill=CURSOR_FILL, stroke=INK, width=max(1.0, unit * 0.1), opacity=op)
