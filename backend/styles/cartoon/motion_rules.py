"""Motion rules: no shot and no unchanged principal-picture state longer than 3 s.

Camera push/zoom, crops, subtitle changes, decorative flicker, long drift and background color
changes never count. Gaps are filled with story-relevant local actions (marked auto)."""
from __future__ import annotations

from ...animation.motion_analysis import static_gaps

MAX_STATIC = 3.0
TARGET_GAP = 2.4
COUNT_TEXT = False  # Text animation is reviewed separately; it never counts as picture motion

THREAT_PROPS = {"shadow_figure", "eye", "door", "footprints"}
LIGHT_PROPS = {"flashlight", "lamp", "candle", "streetlight", "tv", "phone", "laptop", "car", "car_side"}
ESCALATION = ["worried", "afraid", "shocked"]


def ensure_motion_density(scene: dict) -> dict:
    evs = scene.setdefault("animation_events", [])
    chars = [c for c in scene.get("characters", []) if c.get("visible", True)]
    props = scene.get("props", [])
    threats = [p for p in props if p["prop_id"] in THREAT_PROPS]
    lights = scene.get("lights", [])
    rot = 0
    esc = 0
    for _ in range(16):
        gaps = [g for g in static_gaps(scene, COUNT_TEXT) if g[1] - g[0] > MAX_STATIC - 0.05]
        if not gaps:
            break
        a, b = gaps[0]
        t = round(max(a + 0.2, min(a + TARGET_GAP * 0.9, b - 0.4)), 2)
        ev = None
        for _try in range(4):  # rotate through the options; a scene without threats or characters still gets one
            choice = rot % 4
            rot += 1
            ev, esc = _pick(choice, rot, esc, chars, threats, lights)
            if ev is not None:
                break
        if ev is None and chars:
            ev = {"action": "tremble", "target": chars[0]["ref"], "duration": 0.8, "intent": "auto: visible tension"}
        movable = [p for p in props if p.get("visible", True) and not p.get("held_by")]
        if ev is None and movable:
            p = movable[rot % len(movable)]
            ev = {"action": "prop_shake", "target": p["ref"], "params": {}, "duration": 0.6,
                  "intent": "auto: something rattles in the dark"}
        if ev is None:
            break
        ev["id"] = f"auto_{len(evs)}"
        ev["start"] = t
        ev.setdefault("ease", "ease_in_out")
        evs.append(ev)
    evs.sort(key=lambda e: e.get("start", 0))
    return scene


def _pick(choice: int, rot: int, esc: int, chars: list, threats: list, lights: list) -> tuple[dict | None, int]:
    if choice == 0 and threats:
        p = threats[(rot // 4) % len(threats)]
        if p["prop_id"] == "shadow_figure":
            return {"action": "shadow_approach", "target": p["ref"], "params": {"dx": -0.04}, "duration": 0.9,
                    "intent": "auto: the threat edges closer"}, esc
        if p["prop_id"] == "door":
            try:
                cur = float((p.get("state") or {}).get("open", 0) or 0)
            except (TypeError, ValueError):
                cur = 0.0
            return {"action": "prop_state", "target": p["ref"], "params": {"open": min(1.0, cur + 0.18 + 0.1 * (rot % 2))},
                    "duration": 0.8, "intent": "auto: the door creeps open"}, esc
        if p["prop_id"] == "eye":
            return {"action": "prop_state", "target": p["ref"], "params": {"look": 0.8 if rot % 2 else -0.6}, "duration": 0.6,
                    "intent": "auto: the eye tracks"}, esc
        return {"action": "prop_reveal", "target": p["ref"], "duration": 0.6, "intent": "auto: trace becomes visible"}, esc
    if choice == 1 and lights:
        lt = lights[(rot // 4) % len(lights)]
        return {"action": "light_move", "target": lt["ref"], "params": {"dx": 0.05 if rot % 2 else -0.05, "dangle": 12 if rot % 2 else -12},
                "duration": 1.0, "intent": "auto: the light source shifts and reveals"}, esc
    if choice in (2, 3) and chars:
        c = chars[(rot // 2) % len(chars)]
        if choice == 2 and c.get("pose") == "lying":  # a step or a turn would stand the figure up off the bed
            return {"action": "tremble", "target": c["ref"], "params": {"amp": 0.6}, "duration": 0.8,
                    "intent": "auto: lies rigid, trembling"}, esc
        if choice == 2:
            act = ["look", "step_back", "freeze", "turn"][(rot // 3) % 4]
            return {"action": act, "target": c["ref"], "params": {"direction": "back"} if act == "look" else {}, "duration": 0.7,
                    "intent": "auto: reaction to an unseen noise"}, esc
        expr = ESCALATION[min(esc, len(ESCALATION) - 1)]
        return {"action": "expression", "target": c["ref"], "params": {"expression": expr}, "duration": 0.35,
                "intent": "auto: fear escalates"}, esc + 1
    return None, esc
