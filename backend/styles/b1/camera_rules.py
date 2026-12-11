"""B1 camera rules: mostly settled frames; gentle purposeful moves; no constant motion."""

ALLOWED_MOVES = ["static", "push_in", "pull_out", "pan_left", "pan_right", "drift"]
MAX_INTENSITY = 0.08       # zoom/pan amount
MAX_MOVING_SHARE = 0.4     # at most 40% of scenes with a camera move


def clamp_camera(scene: dict) -> dict:
    cam = scene.setdefault("camera", {})
    if cam.get("move") not in ALLOWED_MOVES:
        cam["move"] = "static"
    cam["intensity"] = min(float(cam.get("intensity", 0.05)), MAX_INTENSITY)
    scene["shots"] = scene.get("shots") or []
    return scene

