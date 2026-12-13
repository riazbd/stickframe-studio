"""Font registry and raster text drawing (PIL), with glyph-coverage checks."""
from __future__ import annotations

import re

from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from ..core.paths import FONTS_DIR

FONT_FILES = {
    "caveat": "Caveat.ttf",
    "noto": "NotoSans.ttf",
    "nunito": "Nunito.ttf",
    "anton": "Anton.ttf",
}

FONT_LICENSES = {
    "caveat": "SIL OFL 1.1 (assets/fonts/OFL-Caveat.txt)",
    "noto": "SIL OFL 1.1 (assets/fonts/OFL-NotoSans.txt)",
    "nunito": "SIL OFL 1.1 (assets/fonts/OFL-Nunito.txt)",
    "anton": "SIL OFL 1.1 (assets/fonts/OFL-Anton.txt)",
}


def font_path(name: str) -> Path:
    return FONTS_DIR / FONT_FILES[name]


@lru_cache(maxsize=256)
def get_font(name: str, size: int, weight: int | None = None) -> ImageFont.FreeTypeFont:
    size = max(6, int(size))
    f = ImageFont.truetype(str(font_path(name)), size)
    if weight is not None:
        try:
            axes = f.get_variation_axes()
            vals = []
            for ax in axes:
                nm = ax.get("name", b"")
                nm = nm.decode() if isinstance(nm, bytes) else str(nm)
                if nm.lower().startswith("weight"):
                    vals.append(max(ax["minimum"], min(ax["maximum"], weight)))
                else:
                    vals.append(ax.get("default", ax["minimum"]))
            f.set_variation_by_axes(vals)
        except Exception:
            pass  # static font
    return f


def _cmap(name: str) -> frozenset[int]:
    """Code points the font actually contains (parsed from the TrueType cmap)."""
    return _cmap_file(str(font_path(name)))


@lru_cache(maxsize=16)
def _cmap_file(path: str) -> frozenset[int]:
    import struct

    data = Path(path).read_bytes()
    num_tables = struct.unpack(">H", data[4:6])[0]
    cmap_off = None
    for i in range(num_tables):
        tag, _, off, _ = struct.unpack(">4sIII", data[12 + i * 16: 28 + i * 16])
        if tag == b"cmap":
            cmap_off = off
    if cmap_off is None:
        return frozenset()
    n = struct.unpack(">H", data[cmap_off + 2: cmap_off + 4])[0]
    cps: set[int] = set()
    for i in range(n):
        pid, eid, sub = struct.unpack(">HHI", data[cmap_off + 4 + i * 8: cmap_off + 12 + i * 8])
        so = cmap_off + sub
        fmt = struct.unpack(">H", data[so: so + 2])[0]
        if fmt == 4:
            segx2 = struct.unpack(">H", data[so + 6: so + 8])[0]
            seg = segx2 // 2
            ends = struct.unpack(f">{seg}H", data[so + 14: so + 14 + segx2])
            starts = struct.unpack(f">{seg}H", data[so + 16 + segx2: so + 16 + 2 * segx2])
            for s, e in zip(starts, ends):
                if s != 0xFFFF:
                    cps.update(range(s, e + 1))
        elif fmt == 12:
            ngroups = struct.unpack(">I", data[so + 12: so + 16])[0]
            for g in range(ngroups):
                s, e, _ = struct.unpack(">III", data[so + 16 + g * 12: so + 28 + g * 12])
                cps.update(range(s, e + 1))
    return frozenset(cps)


def missing_glyphs(name: str, text: str) -> list[str]:
    cmap = _cmap(name)
    if not cmap:
        return []
    return sorted({ch for ch in text if not ch.isspace() and ord(ch) not in cmap})


# Inflation Short 2026-12-13: "$2 \u2192 $4" showed an empty box where the arrow was. A sign the font lacks is
# written in words or plain letters; anything else it lacks is left out rather than drawn as a box.
GLYPH_SUBS = {"\u2192": " to ", "\u279c": " to ", "\u27a1": " to ", "\u21d2": " to ", "\u27f6": " to ", "\u2190": " from ",
              "\u2191": " up ", "\u2193": " down ", "\u2248": "about ", "\u2260": "not ", "\u00d7": "x", "\u2264": "<=",
              "\u2265": ">=", "\u2026": "...", "\u2014": ", ", "\u2013": "-", "\u2018": "'", "\u2019": "'",
              "\u201c": '"', "\u201d": '"', "\u2022": "-", "\u2713": "yes", "\u2717": "no", "\u20ac": "EUR ", "\u00a3": "GBP "}


def drawable_text(font: ImageFont.FreeTypeFont, text: str) -> str:
    try:
        cmap = _cmap_file(str(font.path))
    except Exception:  # noqa: BLE001 - not a file font: draw as given
        return text
    if not cmap or all(ch.isspace() or ord(ch) in cmap for ch in text):
        return text
    out = "".join(ch if ch.isspace() or ord(ch) in cmap else GLYPH_SUBS.get(ch, "") for ch in text)
    return re.sub(r"\s{2,}", " ", out).strip()


def text_size(font: ImageFont.FreeTypeFont, text: str, stroke: int = 0) -> tuple[int, int, int, int]:
    return font.getbbox(text, stroke_width=stroke)


def wrap_text(text: str, font: ImageFont.FreeTypeFont, max_w: float, stroke: int = 0) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        trial = f"{cur} {w}".strip()
        bb = font.getbbox(trial, stroke_width=stroke)
        if bb[2] - bb[0] <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def wrap_balanced(text: str, font: ImageFont.FreeTypeFont, max_w: float, stroke: int = 0) -> list[str]:
    """Like wrap_text, but a two-line result is split where the longer line is shortest,
    so a caption never ends with a single orphan word."""
    lines = wrap_text(text, font, max_w, stroke)
    if len(lines) != 2:
        return lines
    words = text.split()

    def width(ws: list[str]) -> float:
        bb = font.getbbox(" ".join(ws), stroke_width=stroke)
        return bb[2] - bb[0]
    best, best_w = lines, max(width(lines[0].split()), width(lines[1].split()))
    for i in range(1, len(words)):
        a, b = words[:i], words[i:]
        wa, wb = width(a), width(b)
        if wa <= max_w and wb <= max_w and max(wa, wb) < best_w - 0.5:
            best, best_w = [" ".join(a), " ".join(b)], max(wa, wb)
    return best


def render_text_block(lines: list[tuple[str, ImageFont.FreeTypeFont, tuple]], align: str = "center",
                      stroke: int = 0, stroke_color=(0, 0, 0), shadow: tuple[int, int] | None = None,
                      shadow_color=(0, 0, 0, 160), shadow_blur: float = 0.0, line_gap: int = 6) -> Image.Image:
    """Render lines [(text, font, rgba)] into a tight RGBA image."""
    metrics = []
    for txt, font, color in lines:
        txt = drawable_text(font, txt)
        bb = font.getbbox(txt, stroke_width=stroke)
        metrics.append((txt, font, color, bb))
    width = max(bb[2] - bb[0] for *_, bb in metrics) if metrics else 1
    heights = [bb[3] - bb[1] for *_, bb in metrics]
    pad = stroke + (max(abs(shadow[0]), abs(shadow[1])) if shadow else 0) + int(shadow_blur * 2) + 2
    total_h = sum(heights) + line_gap * (len(lines) - 1)
    img = Image.new("RGBA", (int(width + pad * 2), int(total_h + pad * 2)), (0, 0, 0, 0))
    if shadow:
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
    d = ImageDraw.Draw(img)
    y = pad
    for (txt, font, color, bb), h in zip(metrics, heights):
        w = bb[2] - bb[0]
        x = pad + (0 if align == "left" else (width - w) / 2 if align == "center" else width - w) - bb[0]
        if shadow:
            sd.text((x + shadow[0], y - bb[1] + shadow[1]), txt, font=font, fill=shadow_color,
                    stroke_width=stroke, stroke_fill=shadow_color)
        d.text((x, y - bb[1]), txt, font=font, fill=color, stroke_width=stroke, stroke_fill=stroke_color)
        y += h + line_gap
    if shadow:
        if shadow_blur > 0:
            sh = sh.filter(ImageFilter.GaussianBlur(shadow_blur))
        sh.alpha_composite(img)
        img = sh
    return img


def keep_inside(c: float, size: float, limit: float, margin: float) -> float:
    """Centre of a block of `size` moved so the whole block stays within [margin, limit - margin]."""
    half = size / 2
    if size + 2 * margin >= limit:
        return limit / 2
    return min(max(c, half + margin), limit - half - margin)


def paste_scaled(dst: Image.Image, src: Image.Image, cx: float, cy: float, scale: float = 1.0,
                 opacity: float = 1.0, reveal: float = 1.0, reveal_soft: int = 12,
                 reveal_lines: tuple | None = None) -> None:
    """Composite src centered at (cx, cy) px with scale, opacity and a write-on reveal.

    reveal_lines: optional ((x0, y0, x1, y1), ...) line boxes in src pixels; the reveal then writes
    each line left to right in reading order (proportional to line width) instead of wiping the block."""
    if opacity <= 0.003 or reveal <= 0:
        return
    if reveal < 1 or opacity < 1:
        src = src.copy()
        a = src.getchannel("A")
        if reveal < 1:
            mask = Image.new("L", src.size, 0)
            md = ImageDraw.Draw(mask)

            def wipe(x0, y0, x1, y1, u):
                cut = x0 + (x1 - x0 + reveal_soft) * u
                md.rectangle((0 if x0 <= 0 else x0 - reveal_soft, y0, max(0, cut - reveal_soft), y1), fill=255)
                for i in range(reveal_soft):
                    xx = int(cut - reveal_soft + i)
                    if 0 <= xx < src.width:
                        md.line((xx, y0, xx, y1), fill=int(255 * (1 - i / reveal_soft)))

            if reveal_lines:
                total = sum(max(1.0, b[2] - b[0]) for b in reveal_lines)
                done = reveal * total
                for (x0, y0, x1, y1) in reveal_lines:
                    w = max(1.0, x1 - x0)
                    if done <= 0:
                        break
                    u = min(1.0, done / w)
                    if u >= 1:
                        md.rectangle((0, y0, src.width, y1), fill=255)
                    else:
                        wipe(x0, y0, x1, y1, u)
                    done -= w
            else:
                wipe(0, 0, src.width, src.height, reveal)
            from PIL import ImageChops
            a = ImageChops.multiply(a, mask)
        if opacity < 1:
            a = a.point(lambda v: int(v * opacity))
        src.putalpha(a)
    if abs(scale - 1.0) > 0.002:
        w, h = max(1, int(src.width * scale)), max(1, int(src.height * scale))
        src = src.resize((w, h), Image.BILINEAR)
    x, y = int(cx - src.width / 2), int(cy - src.height / 2)
    if dst.mode == "RGBA":
        dst.alpha_composite(src, (max(0, x), max(0, y)), (max(0, -x), max(0, -y)))
    else:
        dst.paste(src, (x, y), src)
