"""Strokes for pen-drawn styles: a stroke is one continuous path the pen travels without lifting.

Geometry is in design units. Paths are made organic once (deterministic per seed): resampled, nudged off their
ideal line by smooth low-frequency noise, and given a slight overshoot where a real pen would carry on. They do not
"boil": a whiteboard line, once drawn, stays exactly where it was drawn.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ...rendering import sketch
from ...rendering.canvas import Canvas

Point = tuple[float, float]


@dataclass
class Stroke:
    gid: str                    # owner: the character, prop, label or arrow this stroke belongs to
    pts: list[Point]
    width: float                # design units
    color: str = "#1b1b1b"
    kind: str = "line"          # line | letter | arrow | mark
    pace: float = 1.0           # >1 draws slower (careful contour), <1 faster (letters, hatching)
    start: float = 0.0          # assigned by the scheduler (scene seconds)
    end: float = 0.0
    sid: str = ""               # unique stroke id inside the scene, for the stroke ledger
    meta: dict = field(default_factory=dict)

    @property
    def length(self) -> float:
        return sketch.polyline_length(self.pts)

    def bounds(self) -> tuple[float, float, float, float]:
        xs = [p[0] for p in self.pts]
        ys = [p[1] for p in self.pts]
        return min(xs), min(ys), max(xs), max(ys)


def organic(pts: list[Point], seed: int, amp: float, step: float = 6.0, overshoot: float = 0.0,
            closed: bool = False) -> list[Point]:
    """A hand-drawn version of an ideal path: even spacing, smooth deviation, optional overshoot at the end."""
    if len(pts) < 2:
        return list(pts)
    if closed and pts[0] != pts[-1]:
        pts = list(pts) + [pts[0]]
    path = sketch.resample(list(pts), step)
    path = sketch.wobble(path, amp, seed, 0, freq=0.012)
    if overshoot > 0 and len(path) >= 2:
        (x0, y0), (x1, y1) = path[-2], path[-1]
        d = math.hypot(x1 - x0, y1 - y0) or 1.0
        ext = overshoot * max(4.0, sketch.polyline_length(path) ** 0.5)
        path.append((x1 + (x1 - x0) / d * ext, y1 + (y1 - y0) / d * ext))
    return path


def loop(cx: float, cy: float, rx: float, ry: float, seed: int, amp: float, start_deg: float = -100.0,
         overlap_deg: float = 14.0, step: float = 5.0) -> list[Point]:
    """A hand-drawn ellipse: one pass that starts a little off the top and overlaps its start, like a real pen."""
    n = max(16, int(2 * math.pi * max(rx, ry) / step))
    span = 360.0 + overlap_deg
    pts = []
    for i in range(n + 1):
        a = math.radians(start_deg + span * i / n)
        drift = 1.0 + 0.035 * (i / n)  # the loop does not close perfectly onto itself
        pts.append((cx + math.cos(a) * rx * drift, cy + math.sin(a) * ry * drift))
    return sketch.wobble(pts, amp, seed, 0, freq=0.02)


def arrow(a: Point, b: Point, seed: int, amp: float, bend: float = 0.12, head: float = 18.0) -> tuple[list[Point], list[Point]]:
    """Shaft (a gentle curve from a to b) and a single-stroke head: barb -> tip -> barb."""
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / L, dx / L
    ctrl = (mx + nx * L * bend, my + ny * L * bend)
    shaft = organic(sketch.quad(a, ctrl, b, 18), seed, amp)
    tx, ty = b[0] - ctrl[0], b[1] - ctrl[1]
    tl = math.hypot(tx, ty) or 1.0
    ux, uy = tx / tl, ty / tl
    h = min(head, L * 0.35)
    left = (b[0] - ux * h - uy * h * 0.62, b[1] - uy * h + ux * h * 0.62)
    right = (b[0] - ux * h + uy * h * 0.62, b[1] - uy * h - ux * h * 0.62)
    return shaft, organic([left, b, right], seed + 7, amp * 0.5, step=3.0)


def ease_pen(u: float) -> float:
    """Pen travel within one stroke: it starts deliberately, runs, and settles at the end."""
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u) * 0.7 + u * 0.3


def ink(cv: Canvas, st: Stroke, progress: float = 1.0, opacity: float = 1.0) -> Point | None:
    """Draw a stroke (or the part already travelled). Returns the pen tip position while it is still moving."""
    if progress <= 0 or len(st.pts) < 2:
        return None
    seed = int(st.meta.get("seed", 0))
    cv.ink(st.pts, st.color, st.width, opacity=opacity, taper=0.22 if st.kind != "letter" else 0.12,
           progress=min(1.0, progress), pressure_seed=seed, pressure=0.10)
    if progress >= 1:
        return None
    return sketch.point_at(st.pts, progress)


def offset(st: Stroke, dx: float, dy: float) -> Stroke:
    """The same stroke moved (used while an editor drag carries its owner)."""
    return Stroke(st.gid, [(x + dx, y + dy) for x, y in st.pts], st.width, st.color, st.kind, st.pace, st.start, st.end,
                  st.sid, st.meta)
