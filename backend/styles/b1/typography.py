"""B1 typography: hand-lettered scene text is the focal point; captions are the quieter access layer.

Landscape captions: Noto Sans 600 at 34 units on a 1280-wide plane (baseline y=660/720).
Portrait captions: hand font (Caveat) in a reserved caption band inside the safe area.
"""
from ..base_style import CaptionStyle
from .color_palette import INK, MARKER, PAPER

HAND_FONT = "caveat"
HAND_WEIGHT = 700
SANS_FONT = "noto"
SANS_WEIGHT = 600

# Scene-text sizes in design units per role (portrait, landscape).
ROLE_SIZE = {
    "headline": (118, 104),
    "setup": (92, 80),
    "payoff": (128, 112),
    "label": (64, 56),
    "note": (60, 52),
    "warning": (84, 74),
    "number": (170, 150),
    "question": (104, 92),
}

ROLE_COLOR = {
    "headline": INK,
    "setup": INK,
    "payoff": MARKER["red"],
    "label": INK,
    "note": INK,
    "warning": MARKER["red"],
    "number": MARKER["red"],
    "question": INK,
}

EMPHASIS_COLOR = MARKER["red"]
UNDERLINE_COLOR = MARKER["yellow"]


def caption_style(fmt: str, w: int, h: int) -> CaptionStyle:
    if h > w:  # native portrait: hand font, reserved band above platform UI
        return CaptionStyle(font=HAND_FONT, weight=700, size=w * 84 / 1080, fill=INK, outline=PAPER,
                            outline_w=w * 7 / 1080, shadow=None, shadow_color=(0, 0, 0, 0), y=h * 0.165,  # Shorts: top band (stage is framed below it)
                            max_width=w * 0.84, highlight=MARKER["red"])
    k = w / 1280
    return CaptionStyle(font=SANS_FONT, weight=SANS_WEIGHT, size=34 * k, fill=INK, outline=PAPER, outline_w=3 * k,
                        shadow=None, shadow_color=(0, 0, 0, 0), y=h * 660 / 720,
                        max_width=w * 0.8, highlight=MARKER["red"])
