"""Sound direction: a continuous place bed matched to where and when the scene is, story-driven effects with a visible
cause, meaningful silence, and music that follows the story's tone. Bright scenes get light everyday sounds; dark
scenes get the quieter, sparser night beds and effects.

Levels are dB relative to the narration reference (all sources normalized to -20 dBFS RMS): beds sit ~20 dB under
the voice while speaking; music ~14-16 dB under it between lines."""

from ...rendering.mood import film_tone, scene_look

MUSIC_LIGHT = {"profile": "light", "volume_db": -14.0, "duck_db": -8.0, "fade_in": 1.0, "fade_out": 2.0,
               "description": "Gentle plucked major-key motif with soft pad (original procedural)."}
MUSIC_TENSE = {"profile": "tension", "volume_db": -16.0, "duck_db": -5.0, "fade_in": 0.0, "fade_out": 2.5,
               "description": "Low restrained tension pad with a slow pulse (original procedural)."}
MUSIC = MUSIC_LIGHT


def music_for(scenes: list[dict] | None) -> dict:
    return dict(MUSIC_TENSE if scenes and film_tone(scenes) == "tense" else MUSIC_LIGHT)


# Places by day: birds and air in quiet places, traffic in the city, the life of each kind of room indoors.
AMBIENCE_BRIGHT = {
    "street": ("amb_day_out", -33.0), "city": ("amb_city_day", -32.0), "road": ("amb_city_day", -34.0),
    "forest": ("amb_day_out", -30.0), "field": ("amb_day_out", -30.0), "beach": ("amb_wind", -32.0),
    "rooftop": ("amb_wind", -33.0), "alley": ("amb_city_day", -37.0), "space": ("amb_drone_low", -36.0),
    "hallway": ("amb_room_soft", -38.0), "office": ("amb_office_day", -36.0), "elevator": ("amb_hum", -34.0),
    "basement": ("amb_basement", -34.0), "stairwell": ("amb_basement", -35.0), "parking": ("amb_basement", -34.0),
    "store": ("amb_walla", -36.0), "room": ("amb_home_day", -37.0), "bedroom": ("amb_home_day", -39.0),
    "kitchen": ("amb_kitchen", -37.0), "classroom": ("amb_school", -36.0), "lab": ("amb_lab", -36.0),
    "blank": ("amb_room_soft", -40.0), "default": ("amb_home_day", -38.0),
}
# Places at night or in tense moments: crickets, wind, the hum of a building, an empty room.
AMBIENCE_DARK = {
    "street": ("amb_city_night", -30.0), "city": ("amb_city_night", -30.0), "alley": ("amb_city_night", -31.0),
    "road": ("amb_wind", -31.0), "forest": ("amb_forest_night", -29.0), "field": ("amb_forest_night", -30.0),
    "beach": ("amb_wind", -30.0), "rooftop": ("amb_wind", -30.0), "space": ("amb_drone_low", -32.0),
    "hallway": ("amb_hum", -32.0), "office": ("amb_hum", -32.0), "elevator": ("amb_hum", -31.0),
    "basement": ("amb_basement", -30.0), "stairwell": ("amb_basement", -31.0), "parking": ("amb_basement", -31.0),
    "room": ("amb_room_night", -33.0), "bedroom": ("amb_room_night", -33.0), "kitchen": ("amb_kitchen", -35.0),
    "classroom": ("amb_room_night", -33.0), "lab": ("amb_lab", -33.0), "store": ("amb_hum", -32.0),
    "blank": ("amb_drone_low", -32.0), "default": ("amb_room_night", -33.0),
}
AMBIENCE = AMBIENCE_DARK


# A named place can be busier or different from its drawing template: a café drawn as a kitchen is full of people.
PLACE_WORDS = (
    (("cafe", "café", "coffee shop", "restaurant", "diner", "canteen", "cafeteria", "bar ", "pub", "food court",
      "market", "mall", "supermarket", "bakery"), ("amb_walla", -35.0, -37.0)),
    (("hospital", "clinic", "ward", "laboratory", "pharmacy"), ("amb_lab", -35.0, -33.0)),
    (("school", "college", "lecture", "university", "library"), ("amb_school", -37.0, None)),
    (("train station", "bus stop", "station platform", "airport", "terminal"), ("amb_walla", -34.0, -36.0)),
)


def ambience_for(template: str, bg: dict | None = None) -> tuple[str, float]:
    bg = bg or {}
    dark = scene_look(bg) == "dark"
    words = f" {str(bg.get('location') or '').lower()} "
    for keys, (name, day_db, night_db) in PLACE_WORDS:
        if any(k in words for k in keys):
            if dark and night_db is None:
                break  # a school at night is just a quiet room
            return name, night_db if dark else day_db
    table = AMBIENCE_DARK if dark else AMBIENCE_BRIGHT
    return table.get(template, table["default"])


ACTION_SFX = {
    "shadow_approach": ("footstep_heavy", -15.0),
    "light_off": ("switch_click", -14.0),
    "light_on": ("switch_click", -14.0),
    "light_flicker": ("electric_buzz", -20.0),
    "react": ("sting_soft", -17.0),
    "step_back": ("footsteps_soft", -20.0),
    "drop": ("thud", -12.0),
    "prop_fall": ("thud", -12.0),
    "fall": ("thud", -12.0),
    "walk_to": ("footsteps_soft", -22.0),
    "run_to": ("footsteps_run", -18.0),
    "pick_up": ("cloth_rustle", -22.0),
    "prop_reveal": ("low_whoosh", -19.0),
    "jump": ("cloth_rustle", -18.0),
}

STATE_SFX = {("door", "open"): ("door_creak", -14.0), ("phone", "buzz"): ("phone_buzz", -15.0),
             ("phone", "screen"): ("ui_blip", -22.0), ("clock", "time"): ("clock_tick", -20.0),
             ("tv", "static"): ("tv_static", -22.0), ("lock", "locked"): ("lock_click", -15.0),
             ("box", "open"): ("cloth_rustle", -20.0), ("flashlight", "on"): ("switch_click", -15.0)}


# Lighter, friendlier effects for bright scenes.
ACTION_SFX_BRIGHT = {
    "emphasis": ("ding_soft", -18.0), "prop_reveal": ("pop", -18.0), "prop_bounce": ("pop", -19.0),
    "jump": ("whoosh_small", -17.0), "fall": ("thud_soft", -14.0), "react": ("whoosh_small", -18.0),
    "celebrate": ("chime", -16.0), "drop": ("thud_soft", -15.0), "pick_up": ("cloth_rustle", -22.0),
    "light_on": ("click", -18.0), "light_off": ("click", -18.0), "walk_to": ("footsteps_soft", -24.0),
    "run_to": ("footsteps_soft", -20.0), "prop_fall": ("thud_soft", -15.0),
}


# What is underfoot, by place; weather on the ground outdoors wins.
SURFACE = {"room": "wood", "bedroom": "soft", "classroom": "wood", "kitchen": "tile", "lab": "tile", "store": "tile",
           "hallway": "tile", "office": "soft", "elevator": "tile", "space": "tile", "blank": "soft",
           "street": "hard", "city": "hard", "alley": "hard", "road": "hard", "rooftop": "hard", "parking": "hard",
           "basement": "hard", "stairwell": "hard", "forest": "grass", "field": "grass", "beach": "sand"}
OUTDOORS = {"street", "city", "alley", "road", "rooftop", "parking", "forest", "field", "beach"}
STEP_DB = {("walk", True): -27.0, ("walk", False): -25.0, ("run", True): -22.0, ("run", False): -21.0}


def surface_for(bg: dict | None) -> str:
    bg = bg or {}
    tmpl = bg.get("template", "blank")
    wx = bg.get("weather")
    if tmpl in OUTDOORS and wx in ("rain", "drizzle", "storm"):
        return "wet"
    if tmpl in OUTDOORS and wx == "snow":
        return "snow"
    words = f" {str(bg.get('location') or '').lower()} "
    if any(k in words for k in ("carpet", "bedroom", "hotel room", "living room")):
        return "soft"
    if any(k in words for k in ("gravel", "path", "park", "garden", "lawn", "trail")) and tmpl in OUTDOORS:
        return "grass"
    return SURFACE.get(tmpl, "hard")


def footsteps(scene: dict, fmt: str = "long") -> list[dict]:
    """One cue per foot landing for every walk and run in the scene, on the surface underfoot. Feet that land within
    a few frames of each other (two people in step) share one sound."""
    from ...animation.scene_runtime import footstep_times
    from ..registry import get_style
    bright = scene_look(scene.get("background")) == "bright"
    surf = surface_for(scene.get("background"))
    evs = {(e.get("target"), round(float(e.get("start", 0)), 2)): e.get("id") for e in scene.get("animation_events", [])
           if e.get("action") in ("walk_to", "run_to")}
    out, last = [], -1.0
    for i, st in enumerate(footstep_times(scene, get_style("CARTOON"), fmt)):
        if st["t"] - last < 0.07:
            continue
        last = st["t"]
        vol = STEP_DB[(st["kind"], bright)] - (1.5 if i % 2 else 0.0)  # the two feet never land quite alike
        out.append({"sfx": f"step_{surf}_{(i * 3 + len(st['ref'])) % 4}", "at": round(st["t"], 3), "volume_db": vol,
                    "event_id": evs.get((st["ref"], round(st["t0"], 2))), "reason": f"{st['ref']} {st['kind']}s on {surf}",
                    "auto": True, "footstep": True})
    return out


def plan(scene: dict, fmt: str = "long") -> list[dict]:
    bright = scene_look(scene.get("background")) == "bright"
    table = ACTION_SFX_BRIGHT if bright else ACTION_SFX
    cues = []
    hits: dict | None = None
    props = {p.get("ref"): p.get("prop_id") for p in scene.get("props", [])}
    for ev in scene.get("animation_events", []):
        a = ev.get("action")
        if a in ("drop", "prop_fall"):
            # the thud is on the landing, not on the let-go: the fall takes as long as the height says
            from ...animation.scene_runtime import flutters, impact_times
            from ..registry import get_style
            if hits is None:
                hits = impact_times(scene, get_style("CARTOON"))
            pid = props.get((ev.get("params") or {}).get("prop") or ev.get("target"))
            if pid and flutters(pid):
                continue  # paper lands without a sound
            at = hits.get(ev.get("id"))
            if at is not None and a in table:
                sfx, vol = table[a]
                cues.append({"sfx": sfx, "at": round(at - 0.02, 3), "volume_db": vol, "event_id": ev.get("id"),
                             "reason": f"{a} on {ev.get('target')} lands", "auto": True})
                continue
        if (ev.get("intent") or "").startswith("auto:") and a in ("expression", "look", "turn", "freeze"):
            continue  # silent acting beats keep the soundscape sparse
        if a in ("walk_to", "run_to"):
            continue  # footsteps are placed one by one below, on the landings
        if a in table:
            sfx, vol = table[a]
            cues.append({"sfx": sfx, "at": float(ev.get("start", 0)), "volume_db": vol, "event_id": ev.get("id"),
                         "reason": f"{a} on {ev.get('target')}", "auto": True})
        elif a == "prop_state":
            prop = next((p for p in scene.get("props", []) if p["ref"] == ev.get("target")), None)
            if prop:
                for k in (ev.get("params") or {}):
                    hit = STATE_SFX.get((prop["prop_id"], k))
                    if hit:
                        cues.append({"sfx": hit[0], "at": float(ev.get("start", 0)), "volume_db": hit[1],
                                     "event_id": ev.get("id"), "reason": f"{prop['prop_id']} {k}", "auto": True})
    cues.sort(key=lambda c: c["at"])
    out, last = [], -9.0
    for c in cues:
        if c["at"] - last >= 0.9:
            out.append(c)
            last = c["at"]
    try:
        out += footsteps(scene, fmt)
    except Exception:  # noqa: BLE001 - a scene the runtime cannot read keeps its other sounds
        pass
    return sorted(out, key=lambda c: c["at"])
