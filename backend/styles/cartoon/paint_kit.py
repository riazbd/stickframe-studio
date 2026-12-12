"""What the scene painter is told. Scenery only; the cartoon cast and every touched prop stay code-drawn.
The drawing grammar is fixed; colour and light follow the scene's time of day and mood (the prompt carries both)."""
from __future__ import annotations

from ...painting.kit import PaintKit

STYLE_LOCK = ("Flat 2D animated-series background painting: clean shapes, broad flat colour fields with soft "
              "gradients, thin contour lines in darker shades of each colour (not black), restrained cel-shadow "
              "patches, simple readable depth with clear foreground, midground and background. Calm and a little less "
              "saturated than a foreground so it reads as a backdrop. Not photoreal, not 3D, no volumetric light, no "
              "heavy bloom.")

PALETTE = ("colours follow the light: warm creams, fresh greens, sunny yellows and light blues by day; soft oranges and "
           "violets at dusk; cool slate blues and teal shadows with small warm amber practical lights at night or when "
           "the mood is tense")

PLACES = {
    "blank": "a plain wall and floor",
    "room": "a living room with a sofa against the far wall, a bookshelf, a floor lamp, plants and a window with curtains, no coffee table, bare open floor in front",
    "bedroom": "a bedroom with the bed pushed into a far corner along the back wall, a nightstand lamp, a desk, a wardrobe and a window, bare open floor in front",
    "kitchen": "a home kitchen with cabinets, a fridge, a small table against the side wall, a window over the sink and a back door",
    "office": "an office with desks along the walls, computer screens, plants, blinds and a corridor door, an open aisle in the middle",
    "classroom": "a classroom with rows of desks to the left and right, an open aisle in the middle, a chalkboard, shelves and tall windows",
    "hallway": "a house hallway with doors on both sides, framed pictures, a ceiling lamp and a door at the far end",
    "lab": "a science lab with benches, glassware, screens and shelves",
    "store": "a small shop with shelves of goods, a counter, fridges and glass doors",
    "street": "a residential town street with house and shop fronts, trees, parked cars and street lamps",
    "city": "a city plaza with tall buildings, trees, benches and the sky above",
    "alley": "a narrow back alley between brick buildings with bins, pipes and a fire escape",
    "road": "a two-lane country road with a guard rail, fields and distant hills",
    "forest": "a forest path with tall trunks, ferns and undergrowth",
    "field": "an open meadow with wildflowers, a fence and rolling hills under a wide sky",
    "beach": "a beach with soft sand, gentle waves, a palm tree and a clear horizon",
    "rooftop": "a city rooftop with vents, a water tank, a door to the stairs and the skyline beyond",
    "space": "outer space with a big ringed planet, stars and a distant galaxy",
    "basement": "a basement with a concrete floor, shelves, pipes, a boiler and a narrow stair",
    "elevator": "the inside of an elevator with brushed metal walls, a button panel and closed doors",
    "stairwell": "a concrete stairwell with railings, a landing and an emergency light",
    "parking": "an underground car park with pillars, painted bays, a few cars and fluorescent lights",
}

INDOOR = frozenset({"blank", "room", "bedroom", "kitchen", "office", "classroom", "hallway", "lab", "store", "basement",
                    "elevator", "stairwell", "parking"})


def kit() -> PaintKit:
    return PaintKit(style_lock=STYLE_LOCK, palette=PALETTE, places=PLACES, indoor=INDOOR,
                    extra="Few thin vertical lines such as pipes or poles in the middle of the picture; keep the centre of "
                          "the floor bare and open, and the upper third of the picture simple.")
