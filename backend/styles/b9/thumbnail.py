"""B9 publishing thumbnail: the title hand-printed with the pen alphabet on a white band over the canvas."""
from __future__ import annotations

from PIL import Image, ImageDraw

from ...rendering.canvas import Canvas
from ..kit import lettering, pen
from .color_palette import INK, PAPER


def title(img: Image.Image, text: str, fmt: str) -> Image.Image:
    W, H = img.size
    out = img.convert("RGB")
    if not lettering.covers(text):
        return out
    size = H * (0.1 if fmt == "long" else 0.05)
    max_w = W * 0.86
    bw, bh = lettering.block_size(text, size, max_w)
    top = H * 0.04
    band_h = bh + size * 1.2
    d = ImageDraw.Draw(out, "RGBA")
    d.rectangle((0, top, W, top + band_h), fill=(255, 255, 255, 235))
    cv = Canvas(out, W, H, screen_space=True)
    for st in lettering.write(text, W / 2, top + band_h / 2, size, "thumb", 7, max_w=max_w, color=INK, width=max(3.0, size * 0.09)):
        pen.ink(cv, st)
    cv.flush()
    return out


__all__ = ["title", "PAPER"]
