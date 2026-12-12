"""B9 lettering: every word on the canvas is written by the pen in single-stroke hand printing (kit.lettering).

Sizes are cap heights in design units for (portrait 1080 wide, landscape 1920 wide). Captions are gray, static and
handwritten with the same alphabet: one semantic line at a time, no panel, outline, shadow or word pop. The layout
anchors follow the approved references (landscape cap height about 3.6% of the frame height with the baseline at
92%; portrait in the lower band) and were rechecked for phone-size reading.
"""
from __future__ import annotations

from ..base_style import CaptionStyle
from .color_palette import GRAY, INK, PAPER, RED

# (portrait Short, 16:9 long). Long sizes were set for a desktop screen; most long views are a phone held upright,
# where 16:9 is ~220 pt tall and a 38 px label at 1080 p came out near 8 pt (judge, 2026-12-12: "labels unreadable").
ROLE_SIZE = {
    "headline": (62, 74),
    "setup": (52, 62),
    "payoff": (66, 78),
    "label": (54, 54),
    "note": (46, 46),
    "warning": (50, 60),
    "number": (88, 100),
    "question": (56, 66),
}

ROLE_COLOR = {"headline": INK, "setup": INK, "payoff": INK, "label": INK, "note": GRAY, "warning": RED,
              "number": RED, "question": INK}

UNDERLINE_COLOR = RED


def letter_width(size: float) -> float:
    """Pen width for lettering of a given cap height (fine pen, a little heavier for big words)."""
    return max(2.2, size * 0.072)


def role_size(role: str, portrait: bool) -> float:
    return ROLE_SIZE.get(role, ROLE_SIZE["headline"])[0 if portrait else 1]


# captions (written with the pen alphabet; the TTF settings below are only the fallback for text it cannot write)
CAPTION_CAP = {"short": 44.0, "long": 50.0}
CAPTION_WIDTH = {"short": 2.6, "long": 2.4}


def caption_layout(fmt: str, w: int, h: int) -> dict:
    portrait = h > w
    return {"cap": CAPTION_CAP["short" if portrait else "long"], "width": CAPTION_WIDTH["short" if portrait else "long"],
            "baseline": h * (0.80 if portrait else 0.922), "max_w": w * (0.84 if portrait else 0.78), "color": GRAY}


def caption_style(fmt: str, w: int, h: int) -> CaptionStyle:
    lay = caption_layout(fmt, w, h)
    return CaptionStyle(font="caveat", weight=600, size=lay["cap"] * 1.45, fill=GRAY, outline=None, outline_w=0.0,
                        shadow=None, shadow_color=(0, 0, 0, 0), y=lay["baseline"] - lay["cap"] * 0.5,
                        max_width=lay["max_w"], highlight=None)


__all__ = ["ROLE_SIZE", "ROLE_COLOR", "UNDERLINE_COLOR", "letter_width", "role_size", "caption_layout", "caption_style",
           "PAPER"]
