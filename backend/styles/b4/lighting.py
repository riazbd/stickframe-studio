"""B4 lighting: stark but legible light and shadow.

The light map is computed at quarter resolution in screen space and upscaled, then applied
as a multiply (with a floor so shadows never crush to black) plus a warm additive glow.
Also provides the opening half-shadow scrim (landscape) and the poster tonal band (portrait).
"""
from __future__ import annotations

import math
from functools import lru_cache
from typing import Callable

import numpy as np
from PIL import Image, ImageChops

try:  # OpenCV makes full-frame resize/multiply/add 3-7x faster; Pillow is the fallback
    import cv2  # type: ignore
except Exception:  # noqa: BLE001
    cv2 = None

from ...animation.state import LightState
from ...rendering.canvas import rgb

MIN_LIGHT = 0.34      # floor: shadows stay readable (no crushed blacks)
PAINTED_MIN_LIGHT = 0.5   # a painting carries its own light and shadow: the light map only shapes it
GLOW_GAIN = 0.22
DOWNSAMPLE = 6       # light maps are smooth gradients: computed on a coarse grid, upscaled bilinearly


@lru_cache(maxsize=8)
def _grid(w: int, h: int):
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    return xs, ys


@lru_cache(maxsize=8)
def _vignette(w: int, h: int, strength: float) -> np.ndarray:
    xs, ys = _grid(w, h)
    nx = (xs / max(1, w - 1) - 0.5) * 2
    ny = (ys / max(1, h - 1) - 0.5) * 2
    d = np.sqrt(nx * nx * 0.8 + ny * ny * 0.6)
    return np.clip(1 - strength * np.clip(d - 0.45, 0, None) ** 1.6, 0.55, 1).astype(np.float32)


def compute(lights: list[LightState], ambient: float, size: tuple[int, int], to_screen: Callable[[float, float], tuple[float, float]],
            px_per_design: float, vignette: float = 0.35, min_light: float = MIN_LIGHT) -> tuple[Image.Image, Image.Image | None]:
    W, H = size
    w, h = max(8, W // DOWNSAMPLE), max(8, H // DOWNSAMPLE)
    xs, ys = _grid(w, h)
    L = np.full((h, w), float(ambient), dtype=np.float32)
    glow = np.zeros((h, w, 3), dtype=np.float32)
    has_glow = False
    k = 1.0 / DOWNSAMPLE
    for lt in lights:
        if lt.intensity <= 0.01:
            continue
        sx, sy = to_screen(lt.x, lt.y)
        sx, sy = sx * k, sy * k
        r = max(4.0, lt.radius * px_per_design * k)
        dx, dy = xs - sx, ys - sy
        d2 = (dx * dx + dy * dy) / (r * r)
        if lt.kind == "beam":
            ang = math.radians(lt.angle)
            ux, uy = math.cos(ang), math.sin(ang)
            dist = np.sqrt(dx * dx + dy * dy) + 1e-3
            cosang = (dx * ux + dy * uy) / dist
            half = math.radians(max(4.0, lt.spread) / 2)
            cone = np.clip((cosang - math.cos(half)) / (1 - math.cos(half) + 1e-6), 0, 1) ** 0.7
            fall = np.clip(1 - dist / (r * 2.2), 0, 1)
            contrib = cone * fall * lt.intensity
            near = np.clip(1 - d2 * 6, 0, 1) * 0.5 * lt.intensity
            contrib = contrib + near
        elif lt.kind == "window":
            contrib = np.clip(1 - d2, 0, 1) ** 1.2 * lt.intensity * 0.8
        elif lt.kind == "ambient":
            contrib = np.full((h, w), 0.25 * lt.intensity, dtype=np.float32)
        else:
            contrib = np.clip(1 - d2, 0, 1) ** 1.6 * lt.intensity
        L += contrib
        if lt.kind not in ("ambient", "actor"):  # actor lights only lift the light map: no coloured glow
            c = np.array(rgb(lt.color), dtype=np.float32) / 255.0
            g = np.clip(1 - d2 * (1.6 if lt.kind != "beam" else 0.6), 0, 1) ** 2 * lt.intensity
            if lt.kind == "beam":
                g = contrib * 0.7
            glow += g[..., None] * c[None, None, :]
            has_glow = True
    L = np.clip(L, 0, 1.0)
    mult = (min_light + (1 - min_light) * L)
    if vignette > 0:
        mult = mult * _vignette(w, h, vignette)
    m8 = (np.clip(mult, 0, 1) * 255).astype(np.uint8)
    g8 = (np.clip(glow * GLOW_GAIN, 0, 1) * 255).astype(np.uint8) if has_glow else None
    if cv2 is not None:
        m = cv2.resize(m8, (W, H), interpolation=cv2.INTER_LINEAR)
        mult_full = cv2.merge([m, m, m])
        glow_full = cv2.resize(g8, (W, H), interpolation=cv2.INTER_LINEAR) if g8 is not None else None
        return mult_full, glow_full
    mult_img = Image.fromarray(m8, "L").resize((W, H), Image.BILINEAR).convert("RGB")
    glow_img = Image.fromarray(g8, "RGB").resize((W, H), Image.BILINEAR) if g8 is not None else None
    return mult_img, glow_img


def apply(img: Image.Image, mult, glow) -> Image.Image:
    if cv2 is not None and isinstance(mult, np.ndarray):
        a = np.asarray(img)
        out = cv2.multiply(a, mult, scale=1 / 255.0)
        if glow is not None:
            out = cv2.add(out, glow)
        return Image.fromarray(out)
    out = ImageChops.multiply(img, mult)
    if glow is not None:
        out = ImageChops.add(out, glow)
    return out


@lru_cache(maxsize=8)
def scrim_left(w: int, h: int) -> Image.Image:
    """Landscape hook: left-side half-shadow fading into the image."""
    x = np.linspace(0, 1, w, dtype=np.float32)
    a = np.clip(1 - x / 0.58, 0, 1) ** 1.35
    f = 1 - 0.7 * a
    row = (f * 255).astype(np.uint8)
    arr = np.repeat(row[None, :], h, axis=0)
    return Image.fromarray(arr, "L").convert("RGB")


@lru_cache(maxsize=8)
def scrim_top(w: int, h: int) -> Image.Image:
    """Portrait poster: darker upper area with a soft tonal transition to the picture."""
    y = np.linspace(0, 1, h, dtype=np.float32)
    a = np.clip(1 - (y - 0.0) / 0.5, 0, 1) ** 1.2
    f = 1 - 0.62 * a
    col = (f * 255).astype(np.uint8)
    arr = np.repeat(col[:, None], w, axis=1)
    return Image.fromarray(arr, "L").convert("RGB")


def apply_scrim(img: Image.Image, amount: float, portrait: bool) -> Image.Image:
    if amount <= 0.01:
        return img
    s = scrim_top(*img.size) if portrait else scrim_left(*img.size)
    if amount < 0.99:
        s = Image.blend(Image.new("RGB", img.size, (255, 255, 255)), s, amount)
    return ImageChops.multiply(img, s)
