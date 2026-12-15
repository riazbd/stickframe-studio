"""Typography: fixed hook grammar (Nunito 900 cream setup, larger coral payoff, dark outline
and offset shadow, whole-block 1.035->1 settle over 0.2 s) and the portrait poster grammar
(Nunito setup, Anton payoff). Captions: rounded bold warm-white with dark-gray outline, no box."""
from ..base_style import CaptionStyle
from .color_palette import CAPTION_FILL, CAPTION_OUTLINE, CAPTION_PLATE, CORAL, CREAM, POSTER_CORAL, POSTER_CREAM

HOOK = {"font": "nunito", "setup_color": CREAM, "payoff_color": CORAL, "settle_from": 1.035, "settle_s": 0.2}
POSTER = {"setup_font": "nunito", "payoff_font": "anton", "setup_color": POSTER_CREAM, "payoff_color": POSTER_CORAL,
          "settle_from": 1.035, "settle_s": 0.2}

# role -> (font, portrait size, landscape size, color)
MIN_SIZE = {True: 56, False: 44}  # design px: no word on screen is smaller than this, whatever size a model asked for
ROLE = {
    "setup": ("nunito", 76, 70, CREAM),
    "payoff": ("nunito", 104, 96, CORAL),
    "headline": ("nunito", 100, 76, CREAM),   # Shorts: judged too small at 84 on phones (2026-12-11)
    # judge 2026-12-12: "small, thin text" ("Q3 Targets" was unreadable on a phone)
    "label": ("nunito", 62, 52, CREAM),
    # judge 2026-12-12/13: "thin cursive fonts with weak contrast": the handwriting face (and dark ink for notes,
    # unreadable over a night scene) gave way to the bold rounded face every other role uses
    "note": ("nunito", 76, 66, CREAM),
    "warning": ("nunito", 80, 70, CORAL),
    "number": ("anton", 190, 170, CREAM),
    "question": ("nunito", 80, 72, CORAL),
}


def caption_style(fmt: str, w: int, h: int) -> CaptionStyle:
    portrait = h > w
    k = (w / 1080) if portrait else (h / 1080)
    # Shorts are watched on phones: 88 px with a heavy outline (60 px was judged small and low contrast).
    size = (88 if portrait else 56) * k
    return CaptionStyle(font="nunito", weight=None, size=size, fill=CAPTION_FILL, outline=CAPTION_OUTLINE,
                        outline_w=(7 if portrait else 4) * k, shadow=(0, (5 if portrait else 3) * k),
                        shadow_color=(5, 6, 10, 190), shadow_blur=2 * k,
                        y=h * (0.165 if portrait else 0.9), max_width=w * (0.86 if portrait else 0.78), highlight=CORAL,
                        box=True, box_rgba=CAPTION_PLATE)
