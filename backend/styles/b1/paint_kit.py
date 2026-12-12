"""B1 explainers: what the scene painter is told. Scenery only; the cartoon cast and every touched prop stay
code-drawn. Grammar: bright, friendly daytime animation backgrounds that sit behind a warm, chatty explainer."""
from __future__ import annotations

from ...painting.kit import PaintKit

STYLE_LOCK = ("Bright flat 2D animated-series background painting: clean shapes, broad flat colour fields with soft "
              "gradients, thin contour lines in darker shades of each colour (not black), gentle cel shadows, friendly "
              "and inviting, simple readable depth with clear foreground, midground and background. Calm and a little "
              "less saturated than a foreground so it reads as a backdrop. Not photoreal, not 3D, no heavy bloom.")

PALETTE = ("warm creams and soft whites, fresh mint and teal, sunny yellow, coral and sky blue accents, "
           "warm wood tones")

PLACES = {
    "blank": "a plain bright wall and floor",
    "room": "a cosy living room with a sofa, a rug, a bookshelf, plants and a big sunny window",
    "bedroom": "a tidy bedroom with a bed, a desk, a lamp, posters and a window",
    "office": "a bright modern office with desks, computer screens, plants and big windows",
    "kitchen": "a sunny home kitchen with cabinets, a fridge, a table and a window over the sink",
    "classroom": "a classroom with desks, a chalkboard, shelves and tall windows",
    "hallway": "a bright apartment hallway with doors, framed pictures and a window at the end",
    "street": "a friendly town street with shop fronts, trees, a pavement and parked bikes",
    "city": "a city plaza with tall buildings, trees, benches and a clear sky",
    "forest": "a sunlit forest path with tall trees, ferns and dappled light",
    "field": "an open green meadow with wildflowers, a fence and rolling hills under a wide sky",
    "beach": "a sunny beach with soft sand, gentle waves, a palm tree and a clear horizon",
    "space": "outer space with a big ringed planet, stars and a distant galaxy",
    "lab": "a clean science lab with benches, glassware, screens and shelves",
    "rooftop": "a city rooftop garden with planters, string lights, a railing and the skyline",
    "store": "a small bright shop with shelves of goods, a counter and glass doors",
}

INDOOR = frozenset({"blank", "room", "bedroom", "office", "kitchen", "classroom", "hallway", "lab", "store"})


def kit() -> PaintKit:
    return PaintKit(style_lock=STYLE_LOCK, palette=PALETTE, places=PLACES, indoor=INDOOR,
                    extra="Keep the centre of the floor bare and open, and the upper third of the picture simple.")
