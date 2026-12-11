"""B4 sound direction: one subtle continuous scene-matched bed ~20 dB under narration,
sparse story-driven SFX with a cause, meaningful silence, no hit on every cut.

Levels are dB relative to the narration reference (all sources normalized to -20 dBFS RMS):
the bed sits ~21 dB under the voice while speaking."""

MUSIC = {"profile": "tension", "volume_db": -16.0, "duck_db": -5.0, "fade_in": 0.0, "fade_out": 2.5,
         "description": "Low restrained tension pad with a slow pulse (original procedural)."}

AMBIENCE = {
    "street": ("amb_city_night", -30.0), "alley": ("amb_city_night", -31.0), "road": ("amb_wind", -31.0),
    "forest": ("amb_forest_night", -29.0), "rooftop": ("amb_wind", -30.0), "hallway": ("amb_hum", -32.0),
    "office": ("amb_hum", -32.0), "elevator": ("amb_hum", -31.0), "basement": ("amb_basement", -30.0),
    "stairwell": ("amb_basement", -31.0), "parking": ("amb_basement", -31.0), "room": ("amb_room_night", -33.0),
    "bedroom": ("amb_room_night", -33.0), "kitchen": ("amb_room_night", -33.0), "store": ("amb_hum", -32.0),
    "blank": ("amb_drone_low", -32.0),
}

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


def plan(scene: dict) -> list[dict]:
    cues = []
    for ev in scene.get("animation_events", []):
        a = ev.get("action")
        if (ev.get("intent") or "").startswith("auto:") and a in ("expression", "look", "turn", "freeze"):
            continue  # silent acting beats keep the soundscape sparse
        if a in ACTION_SFX:
            sfx, vol = ACTION_SFX[a]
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
    return out
