"""B4 openings.

Landscape `b4-hook-v1`: left half-shadow scrim, setup group first, then the *whole* payoff group
together with a 1.035->1 settle over 0.2 s; the picture shows a readable principal change inside
the first three seconds (0.3 s local reveal + hold).

Portrait `b4-portrait-poster-v1`: poster headline in the upper area (Nunito setup, Anton payoff),
story picture in the lower area with a soft tonal transition, short accent line that resolves with
the emphasis."""
from __future__ import annotations


def apply(scene: dict, fmt: str, setup: str, payoff: str) -> dict:
    portrait = fmt == "short"
    texts = [t for t in scene.get("texts", []) if t.get("role") not in ("setup", "payoff")]
    if portrait:
        texts = [{"ref": "open_setup", "text": setup, "role": "setup", "x": 0.5, "y": 0.105, "size": 1.0, "start": 0.0, "reveal": "group", "group": 0},
                 {"ref": "open_payoff", "text": payoff, "role": "payoff", "x": 0.5, "y": 0.225, "size": 1.0, "start": 0.75, "reveal": "group", "group": 1, "underline": True}] + texts
        tpl = "b4-portrait-poster-v1"
        for c in scene.get("characters", []):
            c["y"] = max(c.get("y") or 0.7, 0.7)
            c["scale"] = min(c.get("scale", 1.0), 0.95)
    else:
        texts = [{"ref": "open_setup", "text": setup, "role": "setup", "x": 0.25, "y": 0.34, "size": 1.0, "start": 0.0, "reveal": "group", "group": 0},
                 {"ref": "open_payoff", "text": payoff, "role": "payoff", "x": 0.25, "y": 0.5, "size": 1.0, "start": 0.85, "reveal": "group", "group": 1}] + texts
        tpl = "b4-hook-v1"
        for c in scene.get("characters", []):
            c["x"] = max(c.get("x", 0.6), 0.58)
        for p in scene.get("props", []):
            if p.get("layer") != "background":
                p["x"] = max(p.get("x", 0.6), 0.55)
    scene["texts"] = [t for t in texts if t.get("text")]
    scene["opening"] = {"template": tpl, "setup": setup, "payoff": payoff, "accent": True}
    # first-three-second principal-picture change (default: 0.3 s local reveal then hold)
    evs = scene.setdefault("animation_events", [])
    early = [e for e in evs if e.get("start", 9) < 2.2 and e.get("action") in
             ("prop_reveal", "prop_state", "shadow_approach", "expression", "react", "light_off", "light_on", "light_move", "look", "turn", "step_back")]
    if not early:
        threat = next((p for p in scene.get("props", []) if p["prop_id"] in ("shadow_figure", "eye", "footprints")), None)
        if threat:
            threat["visible"] = False
            evs.append({"id": "open_reveal", "action": "prop_reveal", "target": threat["ref"], "start": 1.0, "duration": 0.3,
                        "ease": "ease_out", "intent": "opening: the threat becomes visible (0.3 s local reveal)"})
        chars = scene.get("characters", [])
        if chars:
            evs.append({"id": "open_react", "action": "expression", "target": chars[0]["ref"], "start": 1.35, "duration": 0.3,
                        "params": {"expression": "afraid"}, "intent": "opening: concern turns to fear"})
            evs.append({"id": "open_look", "action": "look", "target": chars[0]["ref"], "start": 1.3, "duration": 0.45,
                        "params": {"direction": "back"}, "intent": "opening: turns toward the danger"})
    return scene
