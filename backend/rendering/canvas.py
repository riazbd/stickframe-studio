"""Antialiased vector canvas built on aggdraw.

All drawing calls take *design units* (e.g. 1080x1920 for Shorts). The canvas maps them
through the camera (center, zoom, shake offset) and the output scale (preview vs final),
so the same scene graph renders natively at any resolution.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import aggdraw
from PIL import Image, ImageColor

from . import sketch
from .colors import safe_color
from .sketch import Point


def rgb(color: str | tuple) -> tuple[int, int, int]:
    if isinstance(color, tuple):
        return color[:3]  # type: ignore[return-value]
    return ImageColor.getrgb(safe_color(color))[:3]


def mix(c1: str | tuple, c2: str | tuple, u: float) -> tuple[int, int, int]:
    a, b = rgb(c1), rgb(c2)
    return tuple(int(round(a[i] + (b[i] - a[i]) * u)) for i in range(3))  # type: ignore[return-value]


def shade(color: str | tuple, factor: float) -> tuple[int, int, int]:
    """factor < 1 darkens, > 1 lightens toward white."""
    c = rgb(color)
    if factor <= 1:
        return tuple(int(v * factor) for v in c)  # type: ignore[return-value]
    return mix(c, (255, 255, 255), min(1.0, factor - 1))


@dataclass
class Camera:
    cx: float  # view center in design units
    cy: float
    zoom: float = 1.0
    ox: float = 0.0  # shake offset (design units)
    oy: float = 0.0


class Canvas:
    def __init__(self, image: Image.Image, design_w: float, design_h: float, camera: Camera | None = None,
                 screen_space: bool = False):
        self.im = image
        self.dw, self.dh = design_w, design_h
        self.s = image.width / design_w  # design -> pixels
        self.cam = camera or Camera(design_w / 2, design_h / 2)
        self.screen_space = screen_space
        self.d = aggdraw.Draw(image)
        self.d.setantialias(True)

    # --- coordinate mapping -------------------------------------------------------
    @property
    def k(self) -> float:
        """Total design->pixel scale for widths/radii."""
        return self.s * (1.0 if self.screen_space else self.cam.zoom)

    def pt(self, x: float, y: float) -> Point:
        if self.screen_space:
            return (x * self.s, y * self.s)
        c = self.cam
        return (((x - c.cx) * c.zoom + self.dw / 2 + c.ox) * self.s,
                ((y - c.cy) * c.zoom + self.dh / 2 + c.oy) * self.s)

    def pts(self, pts: list[Point]) -> list[Point]:
        return [self.pt(x, y) for x, y in pts]

    def flush(self) -> None:
        self.d.flush()

    # --- primitives --------------------------------------------------------------------
    @staticmethod
    def _flat(pts: list[Point]) -> list[float]:
        out: list[float] = []
        for x, y in pts:
            out.extend((x, y))
        return out

    def polygon(self, pts: list[Point], fill=None, stroke=None, width: float = 0.0, opacity: float = 1.0) -> None:
        if len(pts) < 3 or opacity <= 0.003:
            return
        pp = self.pts(pts)
        brush = aggdraw.Brush(rgb(fill), int(255 * opacity)) if fill is not None else None
        pen = aggdraw.Pen(rgb(stroke), max(0.5, width * self.k), int(255 * opacity)) if stroke is not None and width > 0 else None
        self.d.polygon(self._flat(pp), pen, brush) if pen else self.d.polygon(self._flat(pp), brush)

    def ellipse(self, cx: float, cy: float, rx: float, ry: float, fill=None, stroke=None, width: float = 0.0,
                opacity: float = 1.0) -> None:
        if opacity <= 0.003:
            return
        x0, y0 = self.pt(cx - rx, cy - ry)
        x1, y1 = self.pt(cx + rx, cy + ry)
        brush = aggdraw.Brush(rgb(fill), int(255 * opacity)) if fill is not None else None
        pen = aggdraw.Pen(rgb(stroke), max(0.5, width * self.k), int(255 * opacity)) if stroke is not None and width > 0 else None
        args = [a for a in (pen, brush) if a is not None]
        if args:
            self.d.ellipse((x0, y0, x1, y1), *args)

    def line(self, pts: list[Point], color, width: float, opacity: float = 1.0) -> None:
        """Simple constant-width pen line (no caps). Use `ink` for drawn strokes."""
        if len(pts) < 2 or opacity <= 0.003:
            return
        pen = aggdraw.Pen(rgb(color), max(0.4, width * self.k), int(255 * opacity))
        self.d.line(self._flat(self.pts(pts)), pen)

    def ink(self, pts: list[Point], color, width: float, opacity: float = 1.0, taper: float = 0.25,
            progress: float = 1.0, pressure_seed: int = 0, pressure: float = 0.0) -> None:
        """Inked stroke: filled polygon with round caps, end taper and optional pressure variation."""
        if len(pts) < 2 or opacity <= 0.003 or progress <= 0:
            return
        if progress < 1:
            pts = sketch.truncate(pts, progress)
            if len(pts) < 2:
                return
        pp = self.pts(pts)
        w_px = width * self.k
        if w_px < 1.3:
            pen = aggdraw.Pen(rgb(color), max(0.5, w_px), int(255 * opacity))
            self.d.line(self._flat(pp), pen)
            return
        # cumulative arc length for taper
        cum = [0.0]
        for i in range(1, len(pp)):
            cum.append(cum[-1] + math.dist(pp[i - 1], pp[i]))
        total = cum[-1] or 1.0
        left: list[Point] = []
        right: list[Point] = []
        for i, (x, y) in enumerate(pp):
            a = pp[max(0, i - 1)]
            b = pp[min(len(pp) - 1, i + 1)]
            tx, ty = b[0] - a[0], b[1] - a[1]
            ln = math.hypot(tx, ty) or 1.0
            nx, ny = -ty / ln, tx / ln
            u = cum[i] / total
            tp = 1.0
            if taper > 0:
                edge = min(u, 1 - u) * 2  # 0 at ends, 1 in the middle
                tp = (1 - taper) + taper * min(1.0, edge * 2.5)
            if pressure > 0:
                tp *= 1 + pressure * math.sin(cum[i] * 0.05 + pressure_seed)
            hw = max(0.35, w_px * tp / 2)
            left.append((x + nx * hw, y + ny * hw))
            right.append((x - nx * hw, y - ny * hw))
        poly = left + right[::-1]
        brush = aggdraw.Brush(rgb(color), int(255 * opacity))
        self.d.polygon(self._flat(poly), brush)
        # round caps
        r0 = max(0.35, w_px * ((1 - taper) if taper > 0 else 1.0) / 2)
        for (x, y) in (pp[0], pp[-1]):
            self.d.ellipse((x - r0, y - r0, x + r0, y + r0), brush)

    def ink_closed(self, pts: list[Point], color, width: float, opacity: float = 1.0, progress: float = 1.0) -> None:
        if progress < 1:
            self.ink(pts, color, width, opacity, taper=0.0, progress=progress)
            return
        pen = aggdraw.Pen(rgb(color), max(0.5, width * self.k), int(255 * opacity))
        self.d.polygon(self._flat(self.pts(pts)), pen)

    def disc(self, x: float, y: float, r: float, color, opacity: float = 1.0) -> None:
        self.ellipse(x, y, r, r, fill=color, opacity=opacity)


def new_frame(w: int, h: int, color=(255, 255, 255)) -> Image.Image:
    return Image.new("RGB", (w, h), rgb(color))
