"""B9 sound: light tiptoeing music (original procedural profile), clear voice, and only restrained short cues for
meaningful edits and state changes. The pen itself is not scored (no scratchy pencil bed)."""

MUSIC = {"profile": "tiptoe", "volume_db": -15.0, "duck_db": -8.0, "fade_in": 0.8, "fade_out": 1.8,
         "description": "Playful staccato tiptoe motif over a light walking bass (original procedural)."}

AMBIENCE = {"default": ("amb_room_soft", -48.0)}

ACTION_SFX = {
    "emphasis": ("ding_soft", -24.0),
    "prop_state": ("click", -24.0),
    "celebrate": ("chime", -20.0),
    "drop": ("thud_soft", -20.0),
    "prop_fall": ("thud_soft", -20.0),
    "fall": ("thud_soft", -18.0),
}

DRAG_SFX = ("click", -24.0)


def plan(scene: dict) -> list[dict]:
    from ...animation.scene_runtime import drag_phases
    cues = []
    for ev in scene.get("animation_events", []):
        a = ev.get("action")
        t0 = float(ev.get("start", 0))
        if a == "drag":
            m0, m1 = drag_phases(t0, max(0.05, float(ev.get("duration", 0.6))))
            click = t0 + (m0 - t0) * 0.72
            cues.append({"sfx": DRAG_SFX[0], "at": round(click, 3), "volume_db": DRAG_SFX[1], "event_id": ev.get("id"),
                         "reason": f"select {ev.get('target')}", "auto": True})
            cues.append({"sfx": DRAG_SFX[0], "at": round(m1 + 0.05, 3), "volume_db": DRAG_SFX[1] - 2, "event_id": ev.get("id"),
                         "reason": f"release {ev.get('target')}", "auto": True})
        elif a in ACTION_SFX:
            sfx, vol = ACTION_SFX[a]
            cues.append({"sfx": sfx, "at": t0, "volume_db": vol, "event_id": ev.get("id"), "reason": f"{a} on {ev.get('target')}",
                         "auto": True})
    cues.sort(key=lambda c: c["at"])
    out, last = [], -9.0
    for c in cues:
        if c["at"] - last >= 0.5:
            out.append(c)
            last = c["at"]
    return out
