"""Contact sheets: a grid of timestamped frames used for human visual review and debugging."""
from __future__ import annotations

from PIL import Image, ImageDraw

from ..rendering.text import get_font


def make_sheet(frames: list[tuple[float, Image.Image]], cols: int = 4, thumb_w: int = 270, label: str | None = None) -> Image.Image:
    if not frames:
        raise ValueError("no frames")
    w0, h0 = frames[0][1].size
    th = int(thumb_w * h0 / w0)
    rows = (len(frames) + cols - 1) // cols
    pad, head = 8, 34 if label else 0
    sheet = Image.new("RGB", (cols * (thumb_w + pad) + pad, rows * (th + pad + 22) + pad + head), (24, 25, 29))
    d = ImageDraw.Draw(sheet)
    font = get_font("noto", 15, 600)
    if label:
        d.text((pad, 8), label, fill=(230, 230, 235), font=get_font("noto", 18, 700))
    for i, (t, im) in enumerate(frames):
        r, c = divmod(i, cols)
        x = pad + c * (thumb_w + pad)
        y = head + pad + r * (th + pad + 22)
        sheet.paste(im.resize((thumb_w, th), Image.Resampling.LANCZOS), (x, y))
        d.text((x + 2, y + th + 2), f"t={t:.2f}s", fill=(200, 200, 210), font=font)
    return sheet


def scene_sheet(renderer, times: list[float] | None = None, n: int = 8, cols: int = 4, label: str | None = None) -> Image.Image:
    dur = renderer.rt.dur
    if times is None:
        times = [round(dur * (i + 0.5) / n, 3) for i in range(n)]
    frames = [(t, renderer.render(t, int(t * renderer.fps))) for t in times]
    return make_sheet(frames, cols=cols, thumb_w=270 if renderer.out_h > renderer.out_w else 360, label=label)
