"""The shot menu: every shot the film engine can make, and the validation that keeps a plan inside it.

A plan from a model is untrusted data. Unknown shot types, cameras, effects and sounds are replaced, text is clamped
and cleaned, and nothing from it is ever used as a path, a URL or code.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

# kind: "paint" = a picture from the painters; "code" = drawn by graphics.py (always available, exact)
MENU: dict[str, dict] = {
    "place_wide": {"kind": "paint", "use": "the story's place, wide, empty of people (a desk by a night window)"},
    "detail_insert": {"kind": "paint", "use": "one simple object close up (a cold mug, a desk lamp, a phone face down)"},
    "pov": {"kind": "paint", "use": "what the viewer sees from where they sit or lie (a dark ceiling, a desk from the chair)"},
    "metaphor": {"kind": "paint", "use": "a picture that stands for the idea (a desk buried in sticky notes)"},
    "screen_doc": {"kind": "code", "use": "a laptop screen with a document: typing, backspace, highlight, delete, cursor"},
    "phone_notify": {"kind": "code", "use": "a phone on the desk lighting up with a notification"},
    "clock": {"kind": "code", "use": "a clock showing a time, or time jumping from one time to another"},
    "kinetic_text": {"kind": "code", "use": "the narration's own words in big type, word by word (hooks, punchlines, the ending ask)"},
    "compare": {"kind": "code", "use": "two labelled lanes side by side, each with a moving pattern (steady vs uneven)"},
    "figure": {"kind": "code", "use": "the film's one drawn character at the desk, in a still pose, for words about the "
               "body or a feeling (a sigh, tired eyes, staring and waiting)"},
}
PAINTED = {k for k, v in MENU.items() if v["kind"] == "paint"}
CODED = {k for k, v in MENU.items() if v["kind"] == "code"}

CAMERAS = ("still", "push_in", "pull_out", "pan_left", "pan_right", "drift_up", "drift_down")
EFFECTS = ("none", "eyes_close", "dim", "glow_pulse", "lid_close")
SFX = ("none", "typing", "click", "chime", "buzz", "tick", "whoosh", "thud", "blip", "sting")
DOC_OPS = ("type", "backspace_all", "backspace", "highlight", "delete", "wait")
PATTERNS = ("steady", "uneven", "rising", "falling", "flat")
FRAMES = ("full", "close")
FIGURE_FRAMES = ("full", "close", "medium", "wide")   # the figure also has a face-and-screen and a whole-room framing
TIMES_OF_DAY = ("day", "dusk", "night", "dawn")
FIGURE_POSES = ("listen", "sigh", "rub_nose", "ignore_phone", "stare", "tired", "lean_back")
FIGURE_CUES = ("none", "hum", "exhale", "blink")

# words that would put a person in a painting (the painters draw what is named, even after "no")
PEOPLE_WORDS = re.compile(
    r"\b(person|people|man|men|woman|women|boy|girl|child|kid|face|faces|eye|eyes|hand|hands|finger|fingers|arm|arms|"
    r"head|body|someone|somebody|viewer|you|your|he|she|his|her|they|their|reflection of|silhouette|figure|nose|chest|"
    r"lips|mouth|portrait|selfie|crowd)\b", re.I)


def clean_text(s, limit: int = 120) -> str:
    s = re.sub(r"[\x00-\x1f<>{}\[\]\\`]", " ", str(s or ""))
    return re.sub(r"\s+", " ", s).strip()[:limit]


def paint_subject(s) -> str:
    """A painted shot's subject with any person words removed; never empty."""
    s = clean_text(s, 160)
    s = PEOPLE_WORDS.sub(" ", s)
    s = re.sub(r"\s+", " ", re.sub(r"\s+([,.])", r"\1", s)).strip(" ,.;:-")
    return s or "an empty desk at night"


@dataclass
class DocOp:
    op: str
    text: str = ""

    @classmethod
    def from_any(cls, d) -> "DocOp | None":
        if not isinstance(d, dict):
            return None
        op = str(d.get("op", "")).strip().lower()
        if op not in DOC_OPS:
            return None
        return cls(op, clean_text(d.get("text", ""), 60) if op == "type" else "")


@dataclass
class Shot:
    id: str
    beat_ids: list[str]
    type: str
    subject: str = ""                   # painted: what the picture shows; code: a short note
    camera: str = "push_in"
    effect: str = "none"
    sfx: str = "none"
    frame: str = "full"                 # screen_doc framing
    text: str = ""                      # kinetic_text: the words (taken from the narration)
    emphasis: str = ""                  # kinetic_text: one word to colour
    ops: list[DocOp] = field(default_factory=list)   # screen_doc
    title: str = ""                     # phone_notify banner
    body: str = ""
    pulses: int = 1                     # phone_notify: how many times the screen lights
    clock_from: str = ""                # clock: "2:47"
    clock_to: str = ""
    left: str = ""                      # compare
    right: str = ""
    left_pattern: str = "steady"
    right_pattern: str = "uneven"
    dark: bool = False                  # screen_doc: the lid is shut, only a faint glow
    pose: str = ""                      # figure: one of figure.POSE_NAMES
    pose2: str = ""                     # figure: a second pose, cut to when `switch` is spoken
    switch: str = ""                    # figure: the spoken word that cuts to pose2
    cue: str = "none"                   # figure: hum | exhale | blink, only where the words name it
    # filled later
    start: float = 0.0
    end: float = 0.0
    source: str = ""                    # painter or "code"; "fallback:<why>" when a fallback was used
    picture: str = ""                   # path of the painted picture (set by paint.py, never from a model)
    checks: dict = field(default_factory=dict)

    @property
    def kind(self) -> str:
        return MENU[self.type]["kind"]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["ops"] = [asdict(o) for o in self.ops]
        return d


def _pick(v, allowed, default):
    v = str(v or "").strip().lower()
    return v if v in allowed else default


def _clock(v) -> str:
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(v or ""))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return ""
    return f"{int(m.group(1))}:{m.group(2)}"


def sanitize(raw: dict, beat_ids: list[str], beat_text: dict[str, str]) -> tuple[list[Shot], list[str]]:
    """Clamp a model's plan to the menu. Every beat ends up in exactly one shot, in order. Returns (shots, notes)."""
    notes: list[str] = []
    items = raw.get("shots") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        items = []
    seen: set[str] = set()
    shots: list[Shot] = []
    order = {b: i for i, b in enumerate(beat_ids)}
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            continue
        bids = it.get("beats") or it.get("beat_ids") or ([it.get("beat")] if it.get("beat") else [])
        bids = [str(b) for b in bids if str(b) in order and str(b) not in seen]
        if not bids:
            continue
        bids.sort(key=order.get)
        typ = str(it.get("type", "")).strip().lower()
        if typ not in MENU:
            notes.append(f"shot {i}: unknown type {typ!r} replaced")
            typ = "detail_insert"
        s = Shot(id=f"shot_{len(shots) + 1:02d}", beat_ids=bids, type=typ,
                 subject=paint_subject(it.get("subject")) if typ in PAINTED else clean_text(it.get("subject"), 120),
                 camera=_pick(it.get("camera"), CAMERAS, "push_in"),
                 effect=_pick(it.get("effect"), EFFECTS, "none"),
                 sfx=_pick(it.get("sfx"), SFX, "none"),
                 frame=_pick(it.get("frame"), FIGURE_FRAMES if typ == "figure" else FRAMES, "full"),
                 text=clean_text(it.get("text"), 90), emphasis=clean_text(it.get("emphasis"), 24),
                 ops=[o for o in (DocOp.from_any(x) for x in (it.get("ops") or [])[:8]) if o],
                 title=clean_text(it.get("title"), 28), body=clean_text(it.get("body"), 40),
                 pulses=max(1, min(3, int(it.get("pulses", 1)) if str(it.get("pulses", 1)).isdigit() else 1)),
                 clock_from=_clock(it.get("clock_from")), clock_to=_clock(it.get("clock_to")),
                 left=clean_text(it.get("left"), 14), right=clean_text(it.get("right"), 14),
                 left_pattern=_pick(it.get("left_pattern"), PATTERNS, "steady"),
                 right_pattern=_pick(it.get("right_pattern"), PATTERNS, "uneven"),
                 dark=bool(it.get("dark", False)),
                 pose=_pick(it.get("pose"), FIGURE_POSES, "stare"), pose2=_pick(it.get("pose2"), FIGURE_POSES, ""),
                 switch=clean_text(it.get("switch"), 20).split(" ")[0] if it.get("switch") else "",
                 cue=_pick(it.get("cue"), FIGURE_CUES, "none"))
        if s.type != "figure":
            s.pose, s.pose2, s.switch, s.cue = "", "", "", "none"
        if s.type == "kinetic_text":
            spoken = " ".join(beat_text.get(b, "") for b in bids)
            if not s.text or not _words_in(s.text, spoken):
                s.text = clean_text(spoken, 90)   # kinetic text only ever shows the narration's own words
                notes.append(f"{s.id}: kinetic text replaced by the narration's words")
        if s.type == "clock" and not s.clock_from:
            s.clock_from = "2:47"
            notes.append(f"{s.id}: clock without a time; 2:47 used")
        if s.type == "compare" and not (s.left and s.right):
            s.left, s.right = s.left or "THIS", s.right or "THAT"
        seen.update(bids)
        shots.append(s)
    # beats no shot covered: give each a code-drawn kinetic text shot (always renderable, always on the words)
    missing = [b for b in beat_ids if b not in seen]
    for b in missing:
        notes.append(f"beat {b} had no shot: kinetic text used")
        shots.append(Shot(id="", beat_ids=[b], type="kinetic_text", text=clean_text(beat_text.get(b, ""), 90),
                          camera="still", source="fallback:no shot planned"))
    shots.sort(key=lambda s: order[s.beat_ids[0]])
    for i, s in enumerate(shots):
        s.id = f"shot_{i + 1:02d}"
    return shots, notes


def _words_in(text: str, spoken: str) -> bool:
    """True when every word of the on-screen text is spoken in the beat (case and punctuation ignored)."""
    w = lambda s: re.findall(r"[a-z0-9']+", s.lower())  # noqa: E731
    said = set(w(spoken))
    return bool(w(text)) and all(x in said for x in w(text))
