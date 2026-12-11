"""Painting prompt kit: what a style tells the painter. A style without a kit is never painted (it keeps its
procedural backgrounds), e.g. B1, whose grammar is near-white paper.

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


_PEOPLE = re.compile(r"\b(people|persons?|crowds?|crowded|busy|bustling|packed|characters?|figures?|man|men|woman|women|kids?|child(ren)?|boy|girl|"
                     r"guests?|customers?|workers?|strangers?|someone|somebody|family|students?|shoppers?|"
                     r"pedestrians?|passengers?|silhouettes?|faces?|hands?)\b", re.I)


def scrub(text: str) -> str:
    """Remove words that ask for people (a storyboard location such as 'a crowded mall with shoppers')."""
    t = _PEOPLE.sub("", text or "")
    t = re.sub(r"\b(with|and|of|full of)\s*(?=[,.;)]|$)", "", t)
    return re.sub(r"\s{2,}", " ", t).strip(" ,;")


# Other viewpoints of one place (painted from its main view as the reference), so a video does not show one picture
# in every scene.
VIEWS = ["now seen from the opposite end, looking back the other way, so a different wall, doors and furniture of the "
         "same place are visible.",
         "now a closer view of one side of the same place, a corner with its furniture and details, at the same eye level."]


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

    def place(self, template: str, location: str) -> str:
        loc = scrub((location or "").strip())
        base = self.places.get(template) or self.places.get("blank") or "an empty stage"
        return f"{loc} ({base})" if loc else base

    def prompt(self, template: str, location: str, time_of_day: str, mood: str, portrait: bool,
               same_place_as_reference: bool = False, features: list[str] | None = None, view: int = 0) -> str:
        parts = []
        if view:
            parts.append("The same place as the reference image, same painting style, palette, time of day and light, "
                         + VIEWS[(view - 1) % len(VIEWS)])
        elif same_place_as_reference:
            parts.append("The same place as the reference image, same layout, same painting style and palette, "
                         "only the time of day and light change.")
        parts += [self.style_lock, f"Scene: {self.place(template, location)}, {self.time_words.get(time_of_day, '')}."]
        if features:
            features = [f for f in (scrub(x) for x in features) if f]
        if features:
            parts.append(f"It includes {', '.join(features[:6])}, standing against the walls or edges, not in the middle.")
        if mood and mood != "neutral":
            parts.append(f"Mood: {mood}.")
        parts += [f"Palette: {self.palette}.", (self.composition_portrait if portrait else self.composition_landscape) + ".",
                  self.extra, self.negative]
        return " ".join(p.strip() for p in parts if p and p.strip())
