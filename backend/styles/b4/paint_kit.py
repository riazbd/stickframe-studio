"""B4 Survival Thriller: what the scene painter is told. Scenery only; the white-headed cast, gloves and every
touched prop stay code-drawn. Grammar from the B4 style lock: clear slightly organic black contours, broad painted
colour fields, restrained cel shadow patches, detailed but readable 2D depth, legible night."""
from __future__ import annotations

from ...painting.kit import PaintKit

STYLE_LOCK = ("Flat 2D animated-film background painting: broad flat painted colour fields, thin soft contour lines in "
              "darker shades of each colour (not black), restrained cel-shadow patches, simple readable shapes with clear "
              "foreground, midground and background, ordinary places that feel quietly unsettling. Calm, lower in contrast "
              "and less detailed than a foreground, so it reads as a backdrop. Not photoreal, not 3D, no volumetric "
              "light, no heavy bloom.")

PALETTE = ("cool slate blues and teal shadows, muted greens and greys, small warm amber practical lights, "
           "a single restrained coral accent at most")

PLACES = {
    "blank": "a plain dim interior wall and floor",
    "street": "an empty residential street with parked cars, street lamps and house fronts",
    "alley": "a narrow back alley between brick buildings with bins, pipes and a fire escape",
    "hallway": "a long house hallway with doors on both sides, a ceiling lamp and a closed door at the far end",
    "room": "a small living room with a sofa, a window with curtains, a lamp and a closed door",
    "bedroom": "a bedroom with a bed, a nightstand lamp, a wardrobe and a window",
    "kitchen": "a home kitchen with cabinets, a fridge, a window over the sink and a back door",
    "office": "a quiet office with desks, computer screens, blinds and a corridor door",
    "forest": "a dense forest path with tall dark trunks, undergrowth and a little moonlight",
    "road": "a lonely two-lane country road with a guard rail, fields and distant hills",
    "rooftop": "a city rooftop with vents, a water tank, a door to the stairs and the skyline beyond",
    "basement": "a basement with a concrete floor, shelves, pipes, a boiler and a narrow stair",
    "elevator": "the inside of an old elevator with brushed metal walls, a button panel and closed doors",
    "stairwell": "a concrete stairwell with railings, a landing and an emergency light",
    "parking": "an underground car park with pillars, painted bays, a few cars and fluorescent lights",
    "store": "a small convenience store with shelves, a counter, fridges and glass doors",
}

INDOOR = frozenset({"blank", "hallway", "room", "bedroom", "kitchen", "office", "basement", "elevator", "stairwell",
                    "parking", "store"})


def kit() -> PaintKit:
    return PaintKit(style_lock=STYLE_LOCK, palette=PALETTE, places=PLACES, indoor=INDOOR,
                    extra="Few thin vertical lines such as pipes or poles in the middle of the picture; keep the centre of the floor "
                          "bare and open.")
