"""Palette: legible night color fields (never crushed black), warm practical accents,
cream-white and coral typography.

Type follows the channel's brand bible (ADHD RIOT, 2026-12-15): Paper #EFE8DA letters with Ink #0E0D0C outlines, and
Riot red #FF3A1F only for the word that carries the attention. The pictures keep their own colours (owner's choice).
"""
PAPER, INK, RIOT, COBALT = "#EFE8DA", "#0E0D0C", "#FF3A1F", "#2340FF"

CONTOUR = "#15161d"
HEAD_WHITE = "#f3f0e7"
HEAD_SHADE = "#cfcabd"
GLOVE_WHITE = "#f6f3ec"
GLOVE_SHADE = "#d2cdc1"
LIMB = "#17181f"

CREAM = "#EFE8DA"          # landscape hook setup
CORAL = "#FF3A1F"          # landscape hook payoff
POSTER_CREAM = "#EFE8DA"   # portrait poster setup
POSTER_CORAL = "#FF3A1F"   # portrait poster payoff
TYPE_OUTLINE = "#0E0D0C"
TYPE_SHADOW = "#11121c"
POSTER_SHADOW = "#04090e"

CAPTION_FILL = "#EFE8DA"
CAPTION_OUTLINE = "#0E0D0C"
CAPTION_PLATE = (14, 13, 12, 178)  # Ink at 70%: a plate behind the words, so they read on any painted room

NIGHT = {
    "sky_top": "#16203a", "sky_bottom": "#2b3a5c", "far": "#25314d", "mid": "#33405f", "near": "#3b4763",
    "ground": "#2a3142", "road": "#232a39", "wall": "#3a4660", "wall_dark": "#2c3650", "floor": "#2f2b33",
    "window_lit": "#f2c46b", "window_dark": "#1c2336", "accent": "#c9503f", "foliage": "#1f3330", "foliage2": "#284239",
    "wood": "#5a4434", "metal": "#5f6673", "concrete": "#4b4d55",
}
DUSK = {
    "sky_top": "#3a3560", "sky_bottom": "#d0826a", "far": "#5a4a6a", "mid": "#6a5670", "near": "#4a4058",
    "ground": "#3d3a44", "road": "#35333d", "wall": "#6e6270", "wall_dark": "#554a5c", "floor": "#4a3f45",
    "window_lit": "#ffd38a", "window_dark": "#3a3350", "accent": "#d65a45", "foliage": "#33463c", "foliage2": "#3e5547",
    "wood": "#6e5240", "metal": "#7a7f8a", "concrete": "#666670",
}
DAY = {
    "sky_top": "#7fa8c9", "sky_bottom": "#cfe0e8", "far": "#9aaebd", "mid": "#8a9aab", "near": "#6f8193",
    "ground": "#7d8077", "road": "#5d6066", "wall": "#b9b2a2", "wall_dark": "#9c9585", "floor": "#8f7f6c",
    "window_lit": "#fff1c4", "window_dark": "#7f98ad", "accent": "#d65a45", "foliage": "#4f7a52", "foliage2": "#62905f",
    "wood": "#8a6446", "metal": "#9aa1ab", "concrete": "#9a9a98",
}

ROLE_FILL = {
    "flesh": "#b8848a",
    "body": "#8d93a3", "paper": "#ece4d0", "accent": "#c9503f", "accent2": "#4f7363", "dark": "#262a35",
    "light": "#f3e7c6", "glass": "#7e9bb5", "glow": "#ffd98c", "metal": "#7a818d", "wood": "#6b4f3a",
    "skin": HEAD_WHITE, "ink": CONTOUR,
}


def env(time_of_day: str) -> dict:
    return {"night": NIGHT, "dusk": DUSK, "day": DAY}.get(time_of_day, NIGHT)
