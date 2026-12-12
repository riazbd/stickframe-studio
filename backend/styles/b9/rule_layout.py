"""Offline storyboard drafts in whiteboard grammar.

Scenes are paired into canvases: the first scene of a pair starts a fresh canvas with the figure and the first object
(drawn when the narration names it, then labelled); the second continues the same canvas and adds the relation: an
arrow, the result object and its label. Landscape reads left to right; portrait reads top to bottom beside the figure.
"""
from __future__ import annotations

import re

from ...assets.prop_geometry import PROPS
from ...audio.narration import strip_tags
from ...config.settings import FORMATS
from . import typography

STOP = {"the", "a", "an", "and", "but", "so", "to", "of", "in", "on", "at", "for", "with", "you", "your", "it", "is", "are",
        "that", "this", "every", "each", "after", "most", "people", "right", "there", "their", "they", "which", "why"}


def short_headline(text: str, limit: int = 3) -> str:
    words = [w.strip(".,!?;:\"'") for w in re.split(r"[.!?]", strip_tags(text))[0].split()]
    keep = [w for w in words if w and w.lower() not in STOP]
    return " ".join(keep[:limit]).capitalize() if keep else ""


_AMOUNT = re.compile(r"\$?\d[\d,.]*%?(?:[\s\-\u2010\u2011]+(?:days?|weeks?|months?|years?|hours?|minutes?|seconds?|percent|cents?|dollars?|"
                     r"million|billion|times|inch(?:es)?|feet|foot|miles?|pounds?|kilos?|people|items?)\b)?", re.IGNORECASE)
_SPLIT = re.compile(r"[\s\-\u2010\u2011]+")


def _amount(text: str) -> tuple[str, str] | None:
    """(the amount as written on the board, its unit), with '12-inch' written '12 inch'."""
    m = _AMOUNT.search(digits(strip_tags(text or "")))
    if not m:
        return None
    parts = _SPLIT.split(m.group(0).strip(" .,"))
    return " ".join(parts), (parts[-1].lower() if len(parts) > 1 else "")
_UNITS = {"zero": 0, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
          "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
          "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_NUM_WORDS = re.compile(r"\b(?:(" + "|".join(_TENS) + r")(?:[ -](" + "|".join(k for k in _UNITS if k != "zero") + r"))?|("
                        + "|".join(_UNITS) + r"))\b(?:\s+(hundred|thousand))?", re.IGNORECASE)


def digits(text: str) -> str:
    """'shortens to eleven inches' -> 'shortens to 11 inches', so a spelled number is written as one on the board."""
    def sub(m: re.Match) -> str:
        n = _TENS[m.group(1).lower()] + (_UNITS[m.group(2).lower()] if m.group(2) else 0) if m.group(1) else _UNITS[m.group(3).lower()]
        n *= {"hundred": 100, "thousand": 1000}.get((m.group(4) or "").lower(), 1)
        return str(n)
    return _NUM_WORDS.sub(sub, text or "")


_WEAK = {"looked", "looks", "seemed", "seems", "feels", "felt", "about", "would", "could", "should", "there", "these", "those", "because", "really", "never", "always", "other",
         "being", "where", "while", "think", "thing", "things", "makes", "means", "before", "after", "right", "little",
         "something", "anything", "everything", "actually", "almost", "already", "maybe", "which", "whose", "share",
         "follow", "against", "along", "behind", "itself", "yourself", "through", "someone", "everyone", "anyone",
         "nowhere", "somewhere", "nothing", "today", "tomorrow"}
_MOVE_VERBS = {"climb", "rise", "fall", "drop", "grow", "shrink", "soar", "crash", "double", "vanish", "melt", "jump",
               "spike", "sink", "explode", "stretch", "shorten", "multiply", "disappear", "fade", "burn", "leak", "pile",
               "stack", "triple", "halve", "plunge", "surge", "swell", "break", "split"}


def _moves(word: str) -> bool:
    return any(word in (v, v + "s", v + "es", v[:-1] + "es") for v in _MOVE_VERBS)
_NEGATE = {"not", "no", "never", "isn't", "aren't", "wasn't", "don't", "doesn't", "didn't", "won't", "can't", "nothing"}


_UNIT_PROPS = {"inch": {"ruler"}, "inches": {"ruler"}, "feet": {"ruler"}, "foot": {"ruler"}}  # a measure labels its measure


def keyword_label(text: str, fallback: str, avoid: str = "", prop_id: str | None = None) -> str:
    """The word worth writing beside a drawing: a number or amount from the narration, else its strongest word.
    The object's own name ("chart", "laptop") only labels what the drawing already shows, so it is the last resort.
    A word the narration denies ("it is not broken") is never written."""
    plain = strip_tags(text or "")
    am = _amount(plain)
    if am and prop_id and am[1] in _UNIT_PROPS and prop_id not in _UNIT_PROPS[am[1]]:
        am = None  # "11 inches" under a price tag: the number belongs to the ruler
    if am and am[0] not in ("0", "1") and am[0] != avoid:
        return am[0][:18]
    raw = [w.strip(".,!?;:\"'()").lower() for w in plain.split()]
    words = []
    for i, w in enumerate(raw):
        if i and raw[i - 1] in _NEGATE or i > 1 and raw[i - 2] in _NEGATE and raw[i - 1] in ("a", "the", "so", "very"):
            continue
        if len(w) >= 5 and w.isalpha() and w not in STOP and w not in _WEAK and not w.endswith("ly") and w != fallback and w != avoid:
            words.append(w)
    return max(words, key=len)[:18] if words else fallback


def drawn_word(text: str, prop_id: str, avoid: str = "") -> str:
    """The narration's word that made the board draw this object ('price' under a price tag), else ''."""
    from ...storyboard.builder import PROP_KEYWORDS, _word_re  # local: the builder imports the styles
    am = _amount(text)
    if am and not (am[1] in _UNIT_PROPS and prop_id not in _UNIT_PROPS[am[1]]):
        return ""  # a number or amount says more ("30 days")
    shown = set(PROPS[prop_id].name.lower().split()) | set(prop_id.split("_"))  # the drawing already says these
    low = (text or "").lower()
    # "Prices climb" under a price tag: the drawing shows the thing, the label says what it does
    raw = [w.strip(".,!?;:\"'()").lower() for w in strip_tags(text or "").split()]
    names = shown | {w for w in PROP_KEYWORDS.get(prop_id, []) if " " not in w}
    for i, w in enumerate(raw[:-1]):
        nxt = raw[i + 1]
        stem = w[:-2] if w.endswith("es") and w[:-2] in names else w[:-1] if w.endswith("s") and w[:-1] in names else w
        if stem in names and nxt.isalpha() and 3 <= len(nxt) <= 9 and nxt not in STOP and nxt not in _WEAK \
                and nxt not in names and _moves(nxt):
            pair = f"{w} {nxt}"
            if pair != avoid and len(pair) <= 18:
                return pair
    for w in sorted(PROP_KEYWORDS.get(prop_id, []), key=len, reverse=True):
        if len(w) >= 4 and w != avoid and not set(w.split()) & shown and _word_re(w).search(low):
            return w[:18]
    return ""


def _ink_box(prop_id: str, x: float, y: float, scale: float, rot: float, fmt: str, style) -> tuple[float, float, float, float]:
    """The object's real drawn extent (normalized), from the same paths the pen will draw."""
    from ...animation.state import PropState
    from . import props as b9_props
    spec = FORMATS[fmt]
    W, H = spec.width, spec.height
    sts = b9_props.strokes(PropState("probe", prop_id, x * W, y * H, scale, rot), style.char_base_height(fmt))
    if not sts:
        return x, y, x, y
    b = [s.bounds() for s in sts]
    return min(v[0] for v in b) / W, min(v[1] for v in b) / H, max(v[2] for v in b) / W, max(v[3] for v in b) / H


def _slot(fmt: str, style, which: str, prop_id: str, flip: bool = False) -> dict:
    g = style.ground_y(fmt)
    pd = PROPS[prop_id]
    # long (16:9): drawings were a fifth of the board's height with its top bare; they now read across a room
    scale = max(0.8, min(4.2, (54.0 if fmt == "short" else 70.0) / max(1.0, pd.size[1])))
    # a long flat thing (a ruler) sized by its height alone ran off the board and across the figure
    scale = max(0.6, min(scale, (90.0 if fmt == "short" else 120.0) / max(1.0, pd.size[0])))
    if fmt == "short":
        x, bottom = 0.7, (0.44 if which == "A" else g)
    else:
        x, bottom = (0.47 if which == "A" else 0.8), g
    if flip:  # mirrored board: presenter on the right, the drawing on the left
        x = round(1.0 - x, 3)
    y = bottom
    x0, y0, x1, y1 = _ink_box(prop_id, x, y, scale, 0.0, fmt, style)
    y -= y1 - bottom  # stand the drawn object on the slot line whatever its anchor
    y0, y1 = y0 - (y1 - bottom), bottom
    cap = typography.role_size("label", fmt == "short") / FORMATS[fmt].height
    label_y = y0 - cap * 0.5 - 0.03 if (fmt != "short" or which == "A") else y1 + cap * 0.5 + 0.035
    return {"x": x, "y": round(y, 3), "scale": round(scale, 2), "top": y0, "bottom": y1, "label_y": round(label_y, 3)}


_SHRINK = re.compile(r"(?<![a-z])(?:shrink\w*|shorten\w*|dwindl\w*|smaller|less|fewer|lose[sd]?|losing|drop(?:s|ped)?|fall(?:s|ing)?|fell|"
                     r"cut[s]?|halve[sd]?|melt\w*)(?![a-z])")


def shrinks(text: str) -> bool:
    """The line says the thing gets smaller: the result is drawn smaller (a ruler shorter), not "more of it"."""
    return bool(_SHRINK.search((text or "").lower()))


def draft(scenes: list[dict], script: dict, style, fmt: str) -> None:
    segs = {s["id"]: s for s in script.get("segments", [])}
    prev_prop = None
    prev_label = ""
    spec = FORMATS[fmt]
    char_h = style.char_base_height(fmt)
    for i, sc in enumerate(scenes):
        first = i % 2 == 0
        # "completely same template in all shorts" (user, 2026-12-12): every board had the presenter on the left and
        # the drawing on the right. Each new board (a fresh canvas and its continuation) swaps sides.
        flip = (i // 2) % 2 == 1
        d = float(sc["duration"])
        seg = segs.get((sc.get("narration_segment_ids") or [""])[0], {})
        bg = sc.setdefault("background", {})
        bg["template"] = "board"
        bg["continue_canvas"] = not first
        hero = next((c for c in sc.get("characters", []) if c["ref"] == "hero"), None)
        sc["characters"] = []
        if hero:
            hx = 0.22 if fmt == "short" else 0.18
            hero.update({"x": round(1.0 - hx, 3) if flip else hx, "facing": "left" if flip else "right", "pose": "stand"})
            sc["characters"] = [hero]
        keep_events = [e for e in sc.get("animation_events", []) if e.get("target") == "hero" and "prop" not in (e.get("params") or {})
                       and e.get("action") not in ("walk_to", "run_to", "pick_up", "give", "drop")]
        p1 = next((p for p in sc.get("props", []) if p["ref"] == "p1"), None)
        prop_id = p1["prop_id"] if p1 else (prev_prop if not first else None)
        if prop_id is None:
            prop_id = "note"  # never an empty board: a note card carrying the line's keyword
        sc["props"], sc["texts"], evs = [], [], keep_events
        if prop_id:
            which = "A" if first else "B"
            sl = _slot(fmt, style, which, prop_id, flip)
            same = not first and prop_id == prev_prop
            smaller = same and shrinks(seg.get("text", ""))
            scale = sl["scale"] * ((0.75 if smaller else 1.3) if same else 1.0)
            on = round(min(d * 0.3, 1.8), 2) if first else 1.0
            if not first and prev_prop:
                a_sl = _slot(fmt, style, "A", prev_prop, flip)
                char_u = 40 * char_h / 100.0  # the arrow prop is 40 units long at scale 1
                if fmt == "short":
                    gap_px = (sl["top"] - a_sl["bottom"]) * spec.height
                    ax, ay, rot = sl["x"], (a_sl["bottom"] + sl["top"]) / 2, 90.0
                else:
                    a_box = _ink_box(prev_prop, a_sl["x"], a_sl["y"], a_sl["scale"], 0.0, fmt, style)
                    b_box = _ink_box(prop_id, sl["x"], sl["y"], scale, 0.0, fmt, style)
                    if flip:  # the result sits left of the first object: the arrow points left
                        gap_px = (a_box[0] - b_box[2]) * spec.width
                        ax, ay, rot = (b_box[2] + a_box[0]) / 2, (sl["top"] + sl["bottom"]) / 2, 180.0
                    else:
                        gap_px = (b_box[0] - a_box[2]) * spec.width
                        ax, ay, rot = (a_box[2] + b_box[0]) / 2, (sl["top"] + sl["bottom"]) / 2, 0.0
                arrow_scale = max(0.5, min(3.0, gap_px * 0.62 / char_u))
                sc["props"].append({"ref": "rel", "prop_id": "arrow", "x": round(ax, 3), "y": round(ay, 3),
                                    "scale": round(arrow_scale, 2), "rotation": rot, "visible": False})
                evs.append({"id": "rel_on", "action": "draw_on", "target": "rel", "start": 0.4, "duration": 0.5,
                            "intent": "rule: the relation from the first object to the result"})
            ref = "p1" if first else "p2"  # the result is a new object, even when it is more of the same thing
            sc["props"].append({"ref": ref, "prop_id": prop_id, "x": sl["x"], "y": sl["y"], "scale": round(scale, 2),
                                "visible": False})
            if prop_id == "ruler" and shrinks(seg.get("text", "")):  # "the ruler shortens": draw it shorter, same size
                sc["props"][-1]["scale"] = round(sl["scale"], 2)
                sc["props"][-1]["state"] = {"length": 0.55 if same else 0.75}
            evs.append({"id": f"{ref}_on", "action": "draw_on", "target": ref, "start": on, "duration": 0.8,
                        "intent": "rule: draw the object when the narration names it"})
            name = PROPS[prop_id].name.lower().split()[-1][:18]
            label = drawn_word(seg.get("text", ""), prop_id, avoid="" if first else prev_label) or \
                keyword_label(seg.get("text", ""), name if first or prop_id != prev_prop else (f"smaller {name}" if smaller else f"more {name}s"),
                              avoid="" if first else prev_label, prop_id=prop_id)
            prev_label = label
            label_y = sl["label_y"]
            if abs(scale - sl["scale"]) > 1e-3:  # a grown or shrunk drawing: the label follows its real edge
                bx = _ink_box(prop_id, sl["x"], sl["y"], scale, 0.0, fmt, style)
                cap = typography.role_size("label", fmt == "short") / spec.height
                above = fmt != "short" or which == "A"
                label_y = round(bx[1] - cap * 0.5 - 0.03 if above else bx[3] + cap * 0.5 + 0.035, 3)
            sc["texts"].append({"ref": "lab" if first else "lab2", "text": label, "role": "label", "x": sl["x"], "y": label_y,
                                "start": round(min(d - 0.8, on + 1.0), 2)})
            prev_prop = prop_id
        sc["animation_events"] = sorted(evs, key=lambda e: e.get("start", 0))
        sc["camera"] = {"move": "static", "intensity": 0.0}
        sc["transition"] = {"type": "cut"}
