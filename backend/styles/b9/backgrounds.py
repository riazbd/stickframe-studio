"""B9 canvas: plain white. Nothing is pre-printed on a whiteboard; every mark is drawn by the pen."""
from __future__ import annotations

from PIL import Image

from ...rendering.canvas import rgb
from .color_palette import PAPER

TEMPLATES = ["board", "blank"]


def render(w: int, h: int) -> Image.Image:
    return Image.new("RGB", (w, h), rgb(PAPER))
