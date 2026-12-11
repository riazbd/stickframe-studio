"""Single-stroke handwriting from the pen alphabet (Hershey futural, see data/HERSHEY_NOTICE.txt).

Each glyph is a few pen paths, so a label is written letter by letter in reading order. A little per-glyph rotation,
baseline drift, size change and wobble make neat hand printing rather than a typeface. Characters outside printable
ASCII have no glyphs here; callers must check `covers()` and choose another treatment for such text.
"""
from __future__ import annotations

import json
import math
import random
from functools import lru_cache
from pathlib import Path

from ...rendering import sketch
from .pen import Stroke

DATA = Path(__file__).resolve().parent / "data" / "pen_alphabet.json"
CAP = 21.0          # Hershey cap height (y -12 .. 9)
BASE = 9.0          # Hershey baseline
TRACK = -0.06       # letter spacing, as a fraction of the cap height (hand printing sits close)
SPACE = 0.68        # word space relative to the alphabet's own (Hershey spaces are wide for handwriting)


@lru_cache(maxsize=1)
def _glyphs() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))["glyphs"]


def covers(text: str) -> bool:
    g = _glyphs()
    return all(ch in g for ch in text.replace("\n", " "))


def _clean(text: str) -> str:
    rep = {"’": "'", "‘": "'", "“": '"', "”": '"', "—": "-", "–": "-", "…": "..."}
    return "".join(rep.get(ch, ch) for ch in text)


def _adv(gl: dict, ch: str, s: float) -> float:
    w = gl["w"] * (SPACE if ch == " " else 1.0)
    return (w + CAP * TRACK) * s


def measure(text: str, size: float) -> float:
    g = _glyphs()
    s = size / CAP
    return sum(_adv(g.get(ch, g["?"]), ch, s) for ch in _clean(text))


def _greedy(words: list[str], size: float, max_w: float) -> list[str]:
    lines, cur = [], ""
    for word in words:
        cand = f"{cur} {word}".strip()
        if cur and measure(cand, size) > max_w:
            lines.append(cur)
            cur = word
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines or [""]


def wrap(text: str, size: float, max_w: float) -> list[str]:
    """Line breaks that keep the same number of lines as a greedy fill but even out their lengths (no orphan word)."""
    words = _clean(text).split()
    lines = _greedy(words, size, max_w)
    if len(lines) < 2:
        return lines
    lo, hi = max(measure(w, size) for w in words), max_w
    for _ in range(14):
        mid = (lo + hi) / 2
        if len(_greedy(words, size, mid)) <= len(lines):
            hi = mid
        else:
            lo = mid
    return _greedy(words, size, hi)


def write(text: str, x: float, y: float, size: float, gid: str, seed: int, *, align: str = "center",
          max_w: float | None = None, color: str = "#1b1b1b", width: float = 2.4, line_gap: float = 1.55,
          kind: str = "letter") -> list[Stroke]:
    """Strokes for `text`, centred on (x, y) as a block (align: center | left). Size is the cap height."""
    g = _glyphs()
    lines = wrap(text, size, max_w) if max_w else [_clean(text)]
    s = size / CAP
    rng = random.Random(seed)
    block_h = size + (len(lines) - 1) * size * line_gap
    top_base = y - block_h / 2 + size  # baseline of the first line
    out: list[Stroke] = []
    for li, line in enumerate(lines):
        w = measure(line, size)
        pen_x = x - w / 2 if align == "center" else x
        base = top_base + li * size * line_gap + rng.uniform(-0.03, 0.03) * size
        tilt = rng.uniform(-1.2, 1.2)  # the whole line leans a touch
        for ci, ch in enumerate(line):
            gl = g.get(ch, g["?"])
            adv = _adv(gl, ch, s)
            if ch != " " and gl["strokes"]:
                k = s * rng.uniform(0.94, 1.06)
                rot = rng.uniform(-4.0, 4.0) + tilt
                dy = rng.uniform(-0.035, 0.035) * size + (pen_x - x) * math.tan(math.radians(tilt)) * 0.15
                cx = pen_x + gl["w"] * s / 2
                for si, path in enumerate(gl["strokes"]):
                    pts = [(pen_x + px * k, base + dy + (py - BASE) * k) for px, py in path]
                    pts = sketch.rotate(pts, rot, (cx, base))
                    if sketch.polyline_length(pts) > size * 0.12:
                        pts = sketch.wobble(sketch.resample(pts, max(1.5, size * 0.08)), size * 0.018, seed + ci * 31 + si, 0, 0.05)
                    st = Stroke(gid, pts, width, color, kind, meta={"seed": seed + ci * 31 + si, "line": li, "size": size})
                    out.append(st)
                nxt = line[ci + 1] if ci + 1 < len(line) else " "
                if nxt == " " and out:
                    out[-1].meta["word_end"] = True
            pen_x += adv
        if out:
            out[-1].meta["word_end"] = True
    return out


def block_size(text: str, size: float, max_w: float | None = None, line_gap: float = 1.55) -> tuple[float, float]:
    lines = wrap(text, size, max_w) if max_w else [_clean(text)]
    return max(measure(ln, size) for ln in lines), size + (len(lines) - 1) * size * line_gap
