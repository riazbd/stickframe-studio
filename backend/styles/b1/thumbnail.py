"""B1 publishing thumbnail: hand-lettered title on a paper band."""
from __future__ import annotations

from PIL import Image

from ...rendering.text import get_font, render_text_block, wrap_text


def title(img: Image.Image, text: str, fmt: str) -> Image.Image:
    W, H = img.size
    px = int(H * (0.12 if fmt == "long" else 0.06))
    font = get_font("caveat", px, 700)
    maxw = int(W * (0.88 if fmt == "long" else 0.86))
    lines = wrap_text(text, font, maxw)[:3]
    block = render_text_block([(ln, font, (31, 35, 48, 255)) for ln in lines], align="center", stroke=max(3, px // 10),
                              stroke_color=(253, 253, 252), line_gap=px // 12)
    band = Image.new("RGBA", (W, block.height + px // 2), (253, 253, 252, 225))
    top = int(H * 0.04)
    out = img.convert("RGBA")
    out.alpha_composite(band, (0, top))
    out.alpha_composite(block, (max(0, int(W / 2 - block.width / 2)), max(0, top + px // 4)))
    return out.convert("RGB")
