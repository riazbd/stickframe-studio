"""B4 publishing thumbnail: half-shadow behind a heavy condensed title, last line in coral."""
from __future__ import annotations

from PIL import Image

from ...rendering.text import get_font, render_text_block, wrap_text


def title(img: Image.Image, text: str, fmt: str) -> Image.Image:
    W, H = img.size
    words = text.upper()
    g = Image.linear_gradient("L")  # 0 at top -> 255 at bottom
    if fmt == "long":
        mask = g.rotate(90, expand=True).transpose(Image.Transpose.FLIP_LEFT_RIGHT).resize((W, H))  # 255 at left
        mask = mask.point(lambda v: int(min(255, max(0, (v - 70) * 1.25)) * 0.8))
    else:
        mask = g.transpose(Image.Transpose.FLIP_TOP_BOTTOM).resize((W, H))  # 255 at top
        mask = mask.point(lambda v: int(min(255, max(0, (v - 110) * 1.6)) * 0.75))
    img = Image.composite(Image.new("RGB", (W, H), (5, 6, 12)), img, mask)
    px = int(H * (0.11 if fmt == "long" else 0.06))
    font = get_font("anton", px)
    maxw = int(W * (0.5 if fmt == "long" else 0.86))
    lines = wrap_text(words, font, maxw)[:3]
    cols = [(255, 243, 223, 255)] * len(lines)
    if lines:
        cols[-1] = (234, 111, 91, 255)
    block = render_text_block([(ln, font, c) for ln, c in zip(lines, cols)], align="left" if fmt == "long" else "center",
                              stroke=max(2, px // 18), stroke_color=(18, 18, 26), shadow=(px // 16, px // 12),
                              shadow_color=(0, 0, 0, 200), line_gap=px // 10)
    pos = (int(W * 0.05), int(H / 2 - block.height / 2)) if fmt == "long" else (int(W / 2 - block.width / 2), int(H * 0.08))
    out = img.convert("RGBA")
    out.alpha_composite(block, (max(0, pos[0]), max(0, pos[1])))
    return out.convert("RGB")
