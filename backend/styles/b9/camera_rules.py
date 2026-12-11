"""B9 camera: the canvas never moves. Explanations change with clean cuts between canvases."""

ALLOWED_MOVES = ["static"]
MAX_INTENSITY = 0.0


def clamp_camera(scene: dict) -> dict:
    scene["camera"] = {**(scene.get("camera") or {}), "move": "static", "intensity": 0.0, "zoom": 1.0}
    scene["shots"] = []
    scene["transition"] = {"type": "cut", "duration": 0.0}
    scene["animation_events"] = [e for e in scene.get("animation_events", []) if not str(e.get("action", "")).startswith("camera_")]
    return scene
