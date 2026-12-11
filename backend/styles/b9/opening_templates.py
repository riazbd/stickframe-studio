"""B9 opening: the pen writes the question at the top of a fresh canvas, then the answer line, which it underlines in
red once it is readable. When the scene has an object, the canvas holds just the question and that object (the figure
joins on the next beat), so the hook is drawn in time with the first sentence."""
from __future__ import annotations


def apply(scene: dict, fmt: str, setup: str, payoff: str) -> dict:
    portrait = fmt == "short"
    # the written question replaces any other words on the opening canvas (labels come with the next beats)
    texts = [] if (setup or payoff) else [t for t in scene.get("texts", []) if t.get("role") not in ("setup", "payoff")]
    if setup:
        texts.insert(0, {"ref": "open_setup", "text": setup, "role": "setup", "x": 0.5, "y": 0.13 if portrait else 0.14,
                         "size": 1.0, "start": 0.0, "reveal": "write_on"})
    if payoff:
        texts.insert(1, {"ref": "open_payoff", "text": payoff, "role": "payoff", "x": 0.5, "y": 0.22 if portrait else 0.27,
                         "size": 1.0, "start": 0.3, "reveal": "write_on", "underline": True})
    scene["texts"] = texts
    if scene.get("props") and (setup or payoff):
        # a fresh canvas holds the written question and its first object; the figure arrives on the next canvas beat
        gone = {c["ref"] for c in scene.get("characters", [])}
        scene["characters"] = []
        scene["animation_events"] = [e for e in scene.get("animation_events", []) if e.get("target") not in gone]
    scene["opening"] = {"template": "b9-pen-title-v1", "setup": setup, "payoff": payoff, "accent": True}
    for t in scene["texts"]:
        if t["role"] not in ("setup", "payoff") and t.get("y", 0.5) < (0.3 if portrait else 0.36):
            t["y"] = 0.32 if portrait else 0.4
    return scene
