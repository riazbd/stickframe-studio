"""B1 palette: warm near-white paper, ink/navy line work and a small set of marker accents."""

PAPER = "#FDFDFC"
GRID_RGBA = (76, 90, 105, 0.036)   # extremely faint broad square grid
INK = "#1f2330"
INK_SOFT = "#4a5163"
NAVY = "#2c3e66"

MARKER = {
    "red": "#e5533d",
    "yellow": "#f4b73a",
    "green": "#3ea66b",
    "blue": "#3a7bd5",
    "pink": "#f08aa6",
    "orange": "#f08a3a",
}

# Role -> fill color for prop treatment (marker colors are used sparingly).
ROLE_FILL = {
    "body": "#ffffff",
    "paper": "#ffffff",
    "accent": MARKER["red"],
    "flesh": MARKER["pink"],
    "accent2": MARKER["green"],
    "dark": "#3b4152",
    "light": "#fff6d8",
    "glass": "#d9ecf7",
    "glow": "#ffe38a",
    "metal": "#c9ced6",
    "wood": "#d9a86c",
    "skin": "#ffffff",
    "ink": INK,
}

SWEAT = "#6fb6e8"
BLUSH = "#f4a3b4"
