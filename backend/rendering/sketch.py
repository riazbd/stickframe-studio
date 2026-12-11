"""Vector geometry helpers: curves, arc-length operations and deterministic hand-drawn wobble."""
from __future__ import annotations

import math
import zlib

Point = tuple[float, float]


def seed_of(*parts) -> int:
    return zlib.crc32("|".join(str(p) for p in parts).encode()) & 0xFFFFFFFF


def _rand(seed: int, i: int) -> float:
    """Deterministic pseudo-random in [-1, 1]."""
    x = (seed * 1103515245 + i * 2654435761 + 12345) & 0xFFFFFFFF
    x ^= x >> 13
    x = (x * 1274126177) & 0xFFFFFFFF
    x ^= x >> 16
    return (x / 0xFFFFFFFF) * 2 - 1


def cubic(p0: Point, p1: Point, p2: Point, p3: Point, n: int = 16) -> list[Point]:
    out = []
    for i in range(n + 1):
        t = i / n
        mt = 1 - t
        out.append((mt ** 3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t ** 3 * p3[0],
                    mt ** 3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t ** 3 * p3[1]))
    return out


def quad(p0: Point, p1: Point, p2: Point, n: int = 12) -> list[Point]:
    out = []
    for i in range(n + 1):
        t = i / n
        mt = 1 - t
        out.append((mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0],
                    mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]))
    return out


def arc(cx: float, cy: float, rx: float, ry: float, a0: float, a1: float, n: int = 24) -> list[Point]:
    """Angles in degrees, 0 = +x, increasing clockwise on screen (y down)."""
    pts = []
    for i in range(n + 1):
        a = math.radians(a0 + (a1 - a0) * i / n)
        pts.append((cx + math.cos(a) * rx, cy + math.sin(a) * ry))
    return pts


def ellipse_pts(cx: float, cy: float, rx: float, ry: float, n: int = 36, start: float = -90) -> list[Point]:
    return arc(cx, cy, rx, ry, start, start + 360, n)


def rect_pts(x: float, y: float, w: float, h: float) -> list[Point]:
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]


def round_rect_pts(x: float, y: float, w: float, h: float, r: float, n: int = 5) -> list[Point]:
    r = min(r, w / 2, h / 2)
    pts: list[Point] = []
    pts += arc(x + w - r, y + r, r, r, -90, 0, n)
    pts += arc(x + w - r, y + h - r, r, r, 0, 90, n)
    pts += arc(x + r, y + h - r, r, r, 90, 180, n)
    pts += arc(x + r, y + r, r, r, 180, 270, n)
    pts.append(pts[0])
    return pts


def polyline_length(pts: list[Point]) -> float:
    return sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def truncate(pts: list[Point], frac: float) -> list[Point]:
    """Keep the first `frac` of the polyline by arc length (draw-on effect)."""
    if frac >= 1 or len(pts) < 2:
        return pts
    if frac <= 0:
        return pts[:1]
    total = polyline_length(pts)
    target = total * frac
    out = [pts[0]]
    acc = 0.0
    for i in range(len(pts) - 1):
        seg = math.dist(pts[i], pts[i + 1])
        if acc + seg >= target:
            u = (target - acc) / seg if seg > 0 else 0
            out.append((pts[i][0] + (pts[i + 1][0] - pts[i][0]) * u, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * u))
            return out
        acc += seg
        out.append(pts[i + 1])
    return out


def resample(pts: list[Point], spacing: float) -> list[Point]:
    if len(pts) < 2:
        return pts
    total = polyline_length(pts)
    n = max(2, int(total / max(spacing, 1e-3)))
    out = []
    for i in range(n + 1):
        out.append(point_at(pts, i / n, total))
    return out


def point_at(pts: list[Point], frac: float, total: float | None = None) -> Point:
    total = total if total is not None else polyline_length(pts)
    target = total * max(0.0, min(1.0, frac))
    acc = 0.0
    for i in range(len(pts) - 1):
        seg = math.dist(pts[i], pts[i + 1])
        if acc + seg >= target and seg > 0:
            u = (target - acc) / seg
            return (pts[i][0] + (pts[i + 1][0] - pts[i][0]) * u, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * u)
        acc += seg
    return pts[-1]


def wobble(pts: list[Point], amp: float, seed: int, boil: int = 0, freq: float = 0.018) -> list[Point]:
    """Smooth hand-drawn deviation perpendicular to the stroke.

    `boil` changes the noise every few frames, giving the line a lively sketch feel
    while staying deterministic (identical frames on re-render)."""
    if amp <= 0 or len(pts) < 2:
        return pts
    ph1 = _rand(seed, 1 + boil * 7) * math.pi
    ph2 = _rand(seed, 2 + boil * 7) * math.pi
    ph3 = _rand(seed, 3 + boil * 7) * math.pi
    out = []
    acc = 0.0
    for i, p in enumerate(pts):
        if i > 0:
            acc += math.dist(pts[i - 1], p)
        a = pts[max(0, i - 1)]
        b = pts[min(len(pts) - 1, i + 1)]
        tx, ty = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(tx, ty) or 1.0
        nx, ny = -ty / ln, tx / ln
        n = (math.sin(acc * freq + ph1) * 0.6 + math.sin(acc * freq * 2.3 + ph2) * 0.3
             + math.sin(acc * freq * 5.1 + ph3) * 0.1)
        out.append((p[0] + nx * n * amp, p[1] + ny * n * amp))
    return out


def jitter_point(p: Point, amp: float, seed: int, boil: int = 0) -> Point:
    return (p[0] + _rand(seed, 11 + boil) * amp, p[1] + _rand(seed, 17 + boil) * amp)


def rotate(pts: list[Point], angle_deg: float, origin: Point) -> list[Point]:
    a = math.radians(angle_deg)
    c, s = math.cos(a), math.sin(a)
    ox, oy = origin
    return [(ox + (x - ox) * c - (y - oy) * s, oy + (x - ox) * s + (y - oy) * c) for x, y in pts]


def transform(pts: list[Point], x: float, y: float, scale: float, rot: float = 0.0, flip: bool = False) -> list[Point]:
    """Local (prop) coordinates -> design coordinates."""
    a = math.radians(rot)
    c, s = math.cos(a), math.sin(a)
    out = []
    fx = -1.0 if flip else 1.0
    for px, py in pts:
        px *= scale * fx
        py *= scale
        out.append((x + px * c - py * s, y + px * s + py * c))
    return out


def lerp_pt(a: Point, b: Point, u: float) -> Point:
    return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u)
