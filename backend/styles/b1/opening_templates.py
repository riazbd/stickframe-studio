"""B1 opening: a large hand-lettered question written on in the upper area, the character
reacting beneath it and an emphasis underline that draws on after the question is readable."""
from __future__ import annotations


def apply(scene: dict, fmt: str, setup: str, payoff: str) -> dict:
    portrait = fmt == "short"
    texts = [t for t in scene.get("texts", []) if t.get("role") not in ("setup", "payoff")]
    words = (payoff or setup).split()
    emph = [max(words, key=len)] if words else []
    if setup:
        texts.insert(0, {"ref": "open_setup", "text": setup, "role": "setup", "x": 0.5, "y": 0.14 if portrait else 0.16,
                         "size": 1.0, "start": 0.0, "reveal": "write_on"})
    if payoff:
        texts.insert(1, {"ref": "open_payoff", "text": payoff, "role": "payoff", "x": 0.5, "y": 0.24 if portrait else 0.3,
                         "size": 1.0, "start": 0.9, "reveal": "write_on", "emphasis": emph, "underline": True})
    scene["texts"] = texts
    scene["opening"] = {"template": "b1-headline-v1", "setup": setup, "payoff": payoff, "accent": True}
    evs = scene.setdefault("animation_events", [])
    chars = scene.get("characters", [])
    if chars and not any(e.get("start", 9) < 1.6 and e.get("action") in ("react", "expression", "look") for e in evs):
        evs.append({"id": "open_react", "action": "react", "target": chars[0]["ref"], "start": 1.1, "duration": 0.7,
                    "params": {"expression": "surprised"}, "intent": "opening: the hero reacts to the question"})
    for t in scene["texts"]:
        if portrait and t["role"] not in ("setup", "payoff") and t.get("y", 0.5) < 0.3:
            t["y"] = 0.34
    return scene
