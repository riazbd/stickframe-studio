"""Colours come from a model and are untrusted: "phosphorescent" stopped a render (2026-12-12).

safe_color() turns any colour word or code into one PIL can draw, keeping the meaning where it can
("eerie blue" -> blue, "neon glow" -> a pale green glow) and falling back to a soft neutral otherwise.
"""
from __future__ import annotations

import re

from PIL import ImageColor

FALLBACK = "#d9d4c7"
_WORDS = {
    "phosphorescent": "#a8ffb8", "glow": "#fff1b8", "glowing": "#fff1b8", "neon": "#7dfcff",
    "fluorescent": "#e8ffd6", "bioluminescent": "#7dffe0", "luminous": "#fff6d0", "radioactive": "#b6ff6a",
    "warm": "#ffd28a", "cool": "#a8c8ff", "cold": "#b8d4ff", "golden": "#ffc861", "amber": "#ffbf5e",
    "moonlight": "#c8d6ff", "moonlit": "#c8d6ff", "sunlight": "#fff0c2", "sunset": "#ff9c66", "dawn": "#ffc9a8",
    "candlelight": "#ffbe73", "firelight": "#ff9d4d", "fire": "#ff8a3d", "lightning": "#e6ecff",
    "eerie": "#9fd9c4", "sickly": "#c9e08a", "ghostly": "#dfe8f5", "pale": "#ece9df", "dim": "#8a8478",
    "teal": "#2fa4a0", "cyan": "#5fe0f0", "crimson": "#c4223b", "scarlet": "#e0301e",
}


def safe_color(color, default: str = FALLBACK) -> str:
    if isinstance(color, (tuple, list)) and len(color) >= 3:
        try:
            return "#%02x%02x%02x" % tuple(max(0, min(255, int(v))) for v in color[:3])
        except (TypeError, ValueError):
            return default
    if not isinstance(color, str) or not color.strip():
        return default
    raw = color.strip().lower()
    for cand in (raw, raw.replace(" ", ""), raw.replace("grey", "gray").replace(" ", "")):
        try:
            ImageColor.getrgb(cand)
            return cand
        except ValueError:
            pass
    words = re.findall(r"[a-z]+", raw)
    for w in reversed(words):  # the noun usually comes last: "eerie blue"
        try:
            ImageColor.getrgb(w)
            return w
        except ValueError:
            pass
    for w in words:
        if w in _WORDS:
            return _WORDS[w]
    return default
