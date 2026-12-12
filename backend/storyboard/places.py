"""Place words, shared by the storyboard (which place a line is in) and the painter (what to paint).

`PLACE_NOUNS` names the places a hand-built template draws. `EXTRA_PLACES` are real places the hand-built sets don't
draw (a movie theater, a gym): the painter paints them from the scene's `location` words, and the listed template only
gives the layout, the place sound and the floor (and the fallback set when no painter is free)."""
from __future__ import annotations

PLACE_NOUNS = {
    "office": ["office"], "kitchen": ["kitchen"], "bedroom": ["bedroom"], "classroom": ["classroom", "school"],
    "street": ["street"], "forest": ["forest", "woods"], "store": ["store", "shop", "supermarket"], "lab": ["lab", "laboratory"],
    "space": ["space station", "spaceship"], "beach": ["beach"], "alley": ["alley", "alleyway"], "hallway": ["hallway", "corridor"],
    "basement": ["basement", "cellar"], "elevator": ["elevator"], "parking": ["parking", "garage"], "road": ["highway", "road"],
    "rooftop": ["rooftop"], "room": ["living room"], "stairwell": ["stairwell", "staircase"],
}

EXTRA_PLACES = {
    # seats facing a front: a classroom's layout
    "movie theater": "classroom", "cinema": "classroom", "theater": "classroom", "theatre": "classroom",
    "auditorium": "classroom", "lecture hall": "classroom", "concert hall": "classroom", "stage": "classroom",
    "courtroom": "classroom", "library": "classroom", "church": "hallway",
    # rooms of work and meetings
    "conference room": "office", "meeting room": "office", "bank": "office", "newsroom": "office",
    "studio": "office", "waiting room": "office",
    # counters, tables and shelves
    "restaurant": "store", "cafe": "store", "café": "store", "coffee shop": "store", "diner": "store", "bakery": "store",
    "mall": "store", "pharmacy": "store", "bookstore": "store", "market hall": "store", "gym": "store",
    "fitness center": "store", "salon": "store",
    # clean, bright rooms
    "hospital": "lab", "clinic": "lab", "doctor's office": "lab", "dentist": "lab", "pharmacy counter": "lab",
    "bathroom": "kitchen", "dining room": "kitchen", "laundry room": "kitchen",
    # long rooms and halls
    "museum": "hallway", "gallery": "hallway", "airport": "hallway", "terminal": "hallway", "hotel lobby": "hallway",
    "lobby": "hallway", "hotel": "hallway", "train station": "city", "subway": "parking", "factory": "parking",
    "warehouse": "parking", "attic": "basement", "cave": "basement", "bunker": "basement", "hotel room": "bedroom",
    "dorm room": "bedroom", "nursery": "bedroom",
    # outdoors
    "park": "field", "playground": "field", "garden": "field", "backyard": "field", "yard": "field", "farm": "field",
    "barn": "field", "meadow": "field", "hill": "field", "mountain": "field", "stadium": "field", "soccer field": "field",
    "campsite": "forest", "camp": "forest", "jungle": "forest", "lake": "beach", "river": "beach", "pond": "beach",
    "ocean": "beach", "sea": "beach", "desert": "beach", "pool": "beach", "harbor": "beach", "dock": "beach",
    "town square": "city", "market": "street", "village": "street", "bus stop": "street", "neighborhood": "street",
    "sidewalk": "street", "downtown": "city", "plaza": "city", "bridge": "road", "gas station": "road",
    "parking lot": "parking",
}

# Words that are also everyday non-place words ("park the car", "a stage of grief", "the stock market", "a bar chart"):
# they count as a place only right after "the/a/at/in/to/into/on" (and up to one adjective).
AMBIGUOUS = frozenset({"park", "stage", "bank", "market", "pool", "sea", "hill", "yard", "camp", "bridge", "studio",
                       "terminal", "dock", "gallery", "lobby", "theater", "theatre", "garden", "farm", "mall"})

# Phrases that hold a place word but name no place; blanked before looking for places.
NOT_PLACES = ("stock market", "job market", "housing market", "free market", "market share", "market value",
              "stage of", "stages of", "early stage", "late stage", "bank account", "bank balance", "piggy bank",
              "food bank", "blood bank", "talent pool", "gene pool", "car pool", "school of thought", "old school",
              "theater of", "theatre of", "space between", "personal space", "head space", "headspace",
              "road to", "road map", "roadmap", "street smart", "street smarts", "comfort zone")

VOID_WORDS = ("void", "abstract", "nowhere", "empty space", "blank", "plain background", "white background",
              "black background", "grey background", "gray background", "limbo", "studio backdrop", "neutral background")


def template_nouns(template: str) -> list[str]:
    return list(PLACE_NOUNS.get(template, [])) + [template]


def all_place_nouns() -> dict[str, str]:
    """Every place word -> its template, longest words first so 'movie theater' wins over 'theater'."""
    out = {w: t for t, ws in PLACE_NOUNS.items() for w in ws}
    out.update(EXTRA_PLACES)
    return dict(sorted(out.items(), key=lambda kv: -len(kv[0])))
