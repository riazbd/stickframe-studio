"""Publishing thumbnail: half-shadow behind a heavy condensed title, last line in the brand's Riot red.

Brand bible (ADHD RIOT, 2026-12-15): Ink shade, Paper letters with Ink outlines, Riot red for the attention line, and the
channel's logo on its own Paper panel (never straight on the picture) in a long video's thumbnail."""
from __future__ import annotations

from PIL import Image

from ...core.paths import ASSETS_DIR
from ...rendering.text import get_font, render_text_block, wrap_text

INK, PAPER, RIOT = (14, 13, 12), (239, 232, 218), (255, 58, 31)
LOGO = ASSETS_DIR / "brand" / "adhd-riot_logo-horizontal.png"


def _logo(out: Image.Image, W: int, H: int) -> None:
    """The horizontal logo on a Paper panel, bottom left, with the bible's clear space (half the cap height)."""
    if not LOGO.exists():
        return
    logo = Image.open(LOGO).convert("RGBA")
    lw = max(160, int(W * 0.2))                       # never under 160 px wide (bible)
    logo = logo.resize((lw, max(1, round(logo.height * lw / logo.width))), Image.Resampling.LANCZOS)
    pad = max(6, logo.height // 6)
    panel = Image.new("RGBA", (logo.width + 2 * pad, logo.height + 2 * pad), PAPER + (255,))
    panel.alpha_composite(logo, (pad, pad))
    out.alpha_composite(panel, (int(W * 0.05), H - panel.height - int(H * 0.06)))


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
    img = Image.composite(Image.new("RGB", (W, H), INK), img, mask)
    px = int(H * (0.11 if fmt == "long" else 0.06))
    font = get_font("anton", px)
    maxw = int(W * (0.5 if fmt == "long" else 0.86))
    lines = wrap_text(words, font, maxw)[:3]
    cols = [PAPER + (255,)] * len(lines)
    if lines:
        cols[-1] = RIOT + (255,)
    block = render_text_block([(ln, font, c) for ln, c in zip(lines, cols)], align="left" if fmt == "long" else "center",
                              stroke=max(2, px // 18), stroke_color=INK, shadow=(px // 16, px // 12),
                              shadow_color=(0, 0, 0, 200), line_gap=px // 10)
    pos = (int(W * 0.05), int(H / 2 - block.height / 2)) if fmt == "long" else (int(W / 2 - block.width / 2), int(H * 0.08))
    out = img.convert("RGBA")
    out.alpha_composite(block, (max(0, pos[0]), max(0, pos[1])))
    if fmt == "long":
        _logo(out, W, H)
    return out.convert("RGB")
