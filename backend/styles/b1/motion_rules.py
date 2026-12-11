"""B1 motion rules: principal-picture progress within 2.5 s via semantic reveals and local acting."""
from __future__ import annotations

from ...animation.motion_analysis import static_gaps

MAX_STATIC = 2.5
TARGET_GAP = 2.1
SAFETY = 0.3  # compiled motion counts gesture ease-in/out as still, so planned gaps need headroom
COUNT_TEXT = True  # B1 hand-lettered scene text builds are semantic picture progress

GESTURE_CYCLE = ["nod", "lean_in", "think", "shrug", "point"]


def ensure_motion_density(scene: dict) -> dict:
    """Fill static windows with story-relevant secondary actions (marked as auto so the user can edit)."""
    evs = scene.setdefault("animation_events", [])
    chars = [c for c in scene.get("characters", []) if c.get("visible", True)]
    props = [p for p in scene.get("props", []) if p.get("visible", True) and not p.get("held_by")]
    hidden = [p for p in scene.get("props", []) if not p.get("visible", True)]
    revealed = {e.get("target") for e in evs if e.get("action") in ("prop_reveal", "draw_on")}
    pending = [p for p in hidden if p["ref"] not in revealed]
    gi = 0
    for _ in range(12):
        gaps = [g for g in static_gaps(scene, COUNT_TEXT) if g[1] - g[0] > MAX_STATIC - SAFETY]
        if not gaps:
            break
        a, b = gaps[0]
        t = round(min(a + TARGET_GAP * 0.85, b - 0.3), 2)
        t = max(t, a + 0.2)
        if pending:
            p = pending.pop(0)
            evs.append({"id": f"auto_{len(evs)}", "action": "draw_on", "target": p["ref"], "start": t, "duration": 0.8,
                        "ease": "ease_out", "intent": "auto: semantic reveal of the next idea element"})
        elif chars:
            c = chars[gi % len(chars)]
            g = GESTURE_CYCLE[gi % len(GESTURE_CYCLE)]
            params = {}
            if g == "point" and props:
                params = {"at": props[0]["ref"]}
            elif g == "point":
                g = "nod"
            evs.append({"id": f"auto_{len(evs)}", "action": g, "target": c["ref"], "start": t, "duration": 0.9,
                        "params": params, "intent": "auto: secondary acting keeps the picture alive"})
            gi += 1
        elif props:
            p = props[gi % len(props)]
            evs.append({"id": f"auto_{len(evs)}", "action": "prop_bounce", "target": p["ref"], "start": t, "duration": 0.6,
                        "intent": "auto: object emphasis"})
            gi += 1
        else:
            break
    evs.sort(key=lambda e: e.get("start", 0))
    return scene
