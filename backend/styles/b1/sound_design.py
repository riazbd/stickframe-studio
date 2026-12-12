"""B1 sound direction: light music, clear voice, restrained story-related cues below the voice.

Levels are dB relative to the narration reference (all sources are normalized to -20 dBFS RMS):
music sits ~14 dB under the voice between lines and ~22 dB under it while speaking."""

MUSIC = {"profile": "light", "volume_db": -14.0, "duck_db": -8.0, "fade_in": 1.0, "fade_out": 2.0,
         "description": "Gentle plucked major-key motif with soft pad (original procedural)."}

AMBIENCE = {"default": ("amb_room_soft", -40.0),
            # outdoors by day: air, distant life and birds; the rooftop is windy; indoors the soft room tone
            "street": ("amb_day_out", -33.0), "city": ("amb_day_out", -33.0), "road": ("amb_day_out", -34.0),
            "forest": ("amb_day_out", -30.0), "field": ("amb_day_out", -30.0), "beach": ("amb_wind", -32.0),
            "rooftop": ("amb_wind", -33.0), "alley": ("amb_city_night", -36.0), "space": ("amb_drone_low", -36.0)}

ACTION_SFX = {
    "draw_on": ("pencil_scribble", -18.0),
    "text_reveal": ("pen_write", -20.0),
    "emphasis": ("ding_soft", -18.0),
    "prop_reveal": ("pop", -16.0),
    "prop_bounce": ("pop", -19.0),
    "jump": ("whoosh_small", -17.0),
    "fall": ("thud_soft", -14.0),
    "react": ("whoosh_small", -18.0),
    "celebrate": ("chime", -16.0),
    "drop": ("thud_soft", -15.0),
    "pick_up": ("paper_rustle", -20.0),
    "light_on": ("click", -18.0),
    "light_off": ("click", -18.0),
    "walk_to": ("footsteps_soft", -24.0),
    "run_to": ("footsteps_soft", -20.0),
    "prop_fall": ("thud_soft", -15.0),
}

STATE_SFX = {("door", "open"): ("door_creak_soft", -18.0), ("phone", "buzz"): ("phone_buzz", -18.0)}


def plan(scene: dict) -> list[dict]:
    cues = []
    for ev in scene.get("animation_events", []):
        a = ev.get("action")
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
    # keep cues sparse: at most one cue per 0.6 s
    cues.sort(key=lambda c: c["at"])
    out, last = [], -9.0
    for c in cues:
        if c["at"] - last >= 0.6:
            out.append(c)
            last = c["at"]
    return out
