"""Painting prompt kit: what the cartoon engine tells the painter.

The painter paints scenery only. Characters, faces, hands and every prop a character touches are drawn by the
style's code, so the kit always forbids people, text and logos in the picture.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# Phrased as positives: models without a negative prompt (Qwen-Image Lightning, true CFG off) treat words such as
# "people" or "characters" as a request even after "no". The words person/people/character/figure must not appear in
# any prompt; tests/test_painting.py checks it.
BASE_NEGATIVE = ("The place is completely deserted and unoccupied, an empty set before anyone arrives. Only buildings, "
                 "furniture, objects, plants and sky. Every surface is blank and unlabelled, without writing, lettering, "
                 "numbers, logos or watermark; no frame or border.")

INDOOR = "Fully enclosed indoors: solid walls meet a solid painted ceiling, the room closed on every side."

TIME_WORDS = {
    "day": "in clear daylight",
    "dusk": "at dusk, low warm sun and long soft shadows",
    "night": "at night, legible cool night colours with a few warm practical lights, never crushed black",
}


# Characters stand with their feet about 70 % (Short) / 82 % (long) down the frame and are about 30-42 % of its height
# tall, so a standing adult's eyes, the horizon of an eye-level camera, sit a little above the middle.
COMPOSITION_PORTRAIT = ("tall vertical composition seen from about 1.6 m eye level with a level camera: the "
                        "horizon and vanishing point sit slightly above the middle of the picture; the open floor or "
                        "ground runs across the lower third, flat, open and uncluttered; doors, furniture "
                        "and windows at true human scale; nothing large in the near foreground")
COMPOSITION_LANDSCAPE = ("wide composition seen from about 1.6 m eye level with a level camera: the horizon and "
                         "vanishing point sit slightly above the middle of the picture; the open floor or ground "
                         "runs across the bottom fifth, flat, open and uncluttered; doors, furniture and windows "
                         "at true human scale; nothing large in the near foreground")


# Live 2026-12-12: MiniMax-H3 painted every place, bedrooms included, as a narrow corridor running away from the
# camera under a starry sky. Cartoon sets face the camera: the far wall runs across the picture like a stage, which
# also leaves the wide floor where the cast stands. Places that are passages keep their depth.
STAGE = ("Framed like a set in an animated film: seen from inside, facing one side, the far wall or far side runs "
         "straight across the middle of the picture, parallel to the camera, with its furniture along it; "
         "side walls show only as narrow slivers at the left and right edges. Not a corridor, not a tunnel.")
# Live 2026-12-12: with STAGE's "far wall" and "side walls", a lake, a dock and a campsite came out as roofless rooms.
OUTDOOR_STAGE = ("Framed like an outdoor set in an animated film, seen from open ground with nothing overhead: the far "
                 "side of the place (trees, water, hills, buildings or open land) runs across the middle of the picture "
                 "under open sky. No walls around the viewer, no room, no ceiling, no interior.")
# The Doom-Pile Detour 2026-12-13, judge: "the 'doom room' looks too clean and organized, failing to convey the
# intended chaos". A place the story calls messy is painted lived-in, with the mess on the furniture and along the
# walls; the middle of the floor stays open for the cast.
MESSY_WORDS = re.compile(r"\b(mess(?:y)?|clutter(?:ed)?|chao(?:s|tic)|disorgani[sz]ed|doom[- ]?pile|piles?|heaps?|untidy|"
                         r"strewn|scattered|overflowing|lazy sunday|3 ?am|late at night)\b", re.I)
MESSY = ("It is lived-in and messy: clothes draped over the furniture, stacked papers, books, mugs and takeaway boxes "
         "on every surface, half-open drawers and overflowing shelves, all on the furniture and along the walls while "
         "the middle of the floor stays clear.")
PASSAGES = frozenset({"hallway", "alley", "road", "stairwell", "elevator", "dark_corridor", "corridor", "tunnel"})

_PEOPLE = re.compile(r"\b(people|persons?|crowds?|crowded|busy|bustling|packed|characters?|figures?|man|men|woman|women|kids?|child(ren)?|boy|girl|"
                     r"guests?|customers?|workers?|strangers?|someone|somebody|family|students?|shoppers?|"
                     r"pedestrians?|passengers?|silhouettes?|faces?|hands?)\b", re.I)


def scrub(text: str) -> str:
    """Remove words that ask for people (a storyboard location such as 'a crowded mall with shoppers')."""
    t = _PEOPLE.sub("", text or "")
    t = re.sub(r"\b(with|and|of|full of)\s*(?=[,.;)]|$)", "", t)
    return re.sub(r"\s{2,}", " ", t).strip(" ,;")


# "A basement with no windows": image models paint the noun they read, so a negated feature becomes a positive
# description, and the template's stock description loses the parts that name that feature.
_NEGATED = re.compile(r"\b(?:with\s+no|without(?:\s+any)?|no)\s+([a-z]+)", re.I)
POSITIVE = {
    "window": "windowless, solid bare walls all round", "light": "unlit, lit only by faint spill", "door": "solid walls with no openings",
    "furniture": "bare and empty", "sky": "fully enclosed", "exit": "fully enclosed with solid walls",
}


def _singular(w: str) -> str:
    w = w.lower()
    return w[:-1] if w.endswith("s") and not w.endswith("ss") else w


def negated_features(text: str) -> list[str]:
    return [_singular(m.group(1)) for m in _NEGATED.finditer(text or "")]


def names_other_place(template: str, location: str) -> bool:
    """True when the location names a real place that is not what the template draws ('a gym' on the store layout)."""
    from ..storyboard.places import all_place_nouns, template_nouns
    low = location.lower()
    own = template_nouns(template)
    for w in all_place_nouns():
        if re.search(rf"(?<![a-z]){re.escape(w)}(?:s|es)?(?![a-z])", low):
            return not any(re.search(rf"(?<![a-z]){re.escape(o)}", w) for o in own)
    return False


PLAIN = {"the", "a", "an", "of", "in", "on", "at", "by", "with", "and", "outside", "inside", "near", "next", "to", "old",
         "small", "big", "dark", "empty", "quiet", "same", "other", "his", "her", "their", "your", "my", "house", "home",
         "front", "back", "side", "place", "area", "spot", "room", "corner", "night", "day", "evening", "morning"}


WORLD_WORDS = ("snowy", "snow", "cabin", "log", "beach", "seaside", "desert", "farm", "barn", "mountain", "lakeside",
               "jungle", "tropical", "medieval", "castle", "space", "spaceship", "underwater", "winter", "rainy", "village",
               "ranch", "island", "arctic", "camp", "campsite")


def story_world(locations: list[str]) -> list[str]:
    """Setting words that several of a video's places share, or that its outdoor places carry ('snowy', 'cabin')."""
    found: list[str] = []
    for loc in locations:
        for w in re.findall(r"[a-z]+", (loc or "").lower()):
            if w in WORLD_WORDS and w not in found:
                found.append(w)
    return found[:3]


def own_words(location: str, template: str) -> list[str]:
    """The words of a place name that its stock description does not cover ('cabin', 'hearth' in 'cabin hearth')."""
    from ..storyboard.places import template_nouns
    own = " ".join(template_nouns(template)).lower()
    words = re.findall(r"[a-z][a-z'-]{2,}", (location or "").lower())
    return [w for w in words if w not in PLAIN and w.rstrip("s") not in own and w not in own]


def positive_location(text: str) -> str:
    """Rewrite negated features as positive words ('with no windows' -> 'windowless, solid bare walls all round')."""
    def sub(m: re.Match) -> str:
        pos = POSITIVE.get(_singular(m.group(1)))
        return f", {pos}" if pos else ""
    t = _NEGATED.sub(sub, text or "")
    return re.sub(r"\s{2,}", " ", re.sub(r"\s+,", ",", t)).strip(" ,;")


def without_features(description: str, features: list[str]) -> str:
    """Drop the comma/'and' parts of a stock place description that name a negated feature."""
    if not features:
        return description
    parts = re.split(r",\s*|\s+and\s+", description)
    keep = [p for p in parts if not any(re.search(rf"\b{re.escape(f)}s?\b", p, re.I) for f in features)]
    return ", ".join(keep) if keep else description


# Other viewpoints of one place (painted from its main view as the reference), so a video does not show one picture
# in every scene.
VIEWS = ["now seen from the opposite end, looking back the other way, so a different wall, doors and furniture of the "
         "same place are visible.",
         "now a closer view of one side of the same place, a corner with its furniture and details, at the same eye level."]
# The same viewpoints asked in words alone (no reference picture): each is its own composition of the place, so a
# video at one place shows two or three different pictures instead of one.
VIEWS_TEXT = ["Viewpoint: from the far side of this place looking back toward its entrance, so other walls, a door and "
              "different furniture fill the frame.",
              "Viewpoint: a closer look at one corner of this place, its furniture and small details larger in the frame, "
              "eye level, the floor still visible in the lower part."]


@dataclass(frozen=True)
class PaintKit:
    style_lock: str                      # the frozen drawing-grammar sentence, repeated verbatim in every prompt
    palette: str                         # ordinary colour words, no hex
    places: dict[str, str]               # background template -> place description
    negative: str = BASE_NEGATIVE
    extra: str = ""                      # style-specific finishing words
    composition_portrait: str = COMPOSITION_PORTRAIT
    composition_landscape: str = COMPOSITION_LANDSCAPE
    time_words: dict[str, str] = field(default_factory=lambda: dict(TIME_WORDS))
    indoor: frozenset = frozenset()      # templates that are rooms: the picture gets a solid ceiling, never sky

    def place(self, template: str, location: str) -> str:
        raw = scrub((location or "").strip())
        neg = negated_features(raw)
        loc = positive_location(raw)
        if loc and names_other_place(template, loc):
            # "a movie theater" on the classroom layout: paint the theater, not a classroom with a theater's name
            # frames 2026-12-12: painted beds and coffee tables filled the middle of the floor, where the cast stands
            kind = ("an indoor place with walls, a floor and a ceiling, its furniture against the walls and the middle "
                    "of the floor bare" if template in self.indoor else "an outdoor place")
            return f"{loc} ({kind})"
        base = without_features(self.places.get(template) or self.places.get("blank") or "an empty stage", neg)
        if loc and own_words(loc, template):
            # frames 2026-12-12: "cabin hearth" came out as a suburban living room with a sofa and no fireplace,
            # because the stock description outweighed the place's own words
            return (f"{loc}: paint exactly what these words name, with the building, materials, era and the things "
                    f"they name (the words that matter most: {', '.join(own_words(loc, template)[:3])}); otherwise furnish it "
                    f"like {base}")
        return f"{loc} ({base})" if loc else base

    def prompt(self, template: str, location: str, time_of_day: str, mood: str, portrait: bool,
               same_place_as_reference: bool = False, features: list[str] | None = None, view: int = 0,
               view_ref: bool = False, world: list[str] | None = None) -> str:
        parts = []
        if view and view_ref:
            parts.append("The same place as the reference image, same painting style, palette, time of day and light, "
                         + VIEWS[(view - 1) % len(VIEWS)])
        elif same_place_as_reference:
            parts.append("The same place as the reference image, same layout, same painting style and palette, "
                         "only the time of day and light change.")
        parts += [self.style_lock, f"Scene: {self.place(template, location)}, {self.time_words.get(time_of_day, '')}."]
        if view and not view_ref:
            parts.append(VIEWS_TEXT[(view - 1) % len(VIEWS_TEXT)])
        if template not in PASSAGES and not re.search(r"\b(hall|hallway|corridor|alley|tunnel|stair)", location or "", re.I) \
                and view in (0, 1):
            parts.append(STAGE if template in self.indoor else OUTDOOR_STAGE)
        lacking = [w for w in (world or []) if w not in (location or "").lower()]
        if lacking:
            # frames 2026-12-12: a snowy-cabin story painted its "kitchen" and "hallway" as a suburban flat
            parts.append(f"This place is part of the same story world: {' '.join(lacking)}; let that show in the "
                         "building, its materials and whatever is seen through a window or door.")
        if features:
            features = [f for f in (scrub(x) for x in features) if f]
        if features:
            parts.append(f"It includes {', '.join(features[:6])}, standing against the walls or edges, not in the middle.")
        if template in self.indoor and MESSY_WORDS.search(location or ""):
            parts.append(MESSY)
        if mood and mood != "neutral":
            parts.append(f"Mood: {mood}.")
        comp = self.composition_portrait if portrait else self.composition_landscape
        if template not in self.indoor:
            comp = comp.replace("doors, furniture and windows at true human scale", "every thing at true human scale")
        for f in negated_features(location):  # "with no windows": the stock composition must not ask for windows either
            comp = re.sub(rf",?\s*(?:and\s+)?\b{re.escape(f)}s?\b", "", comp, flags=re.I)
        neg = self.negative
        if template in self.indoor:
            # "furniture, objects, plants and sky" painted hallways and bedrooms open to a starry sky
            neg = neg.replace("plants and sky", "plants") + " " + INDOOR
        parts += [f"Palette: {self.palette}.", comp + ".", self.extra, neg]
        return " ".join(p.strip() for p in parts if p and p.strip())
