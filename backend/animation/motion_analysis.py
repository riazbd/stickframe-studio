"""Classify planned events and measure static (no meaningful picture change) windows.

Camera moves, caption changes, decorative flicker, idle breathing and FX never count as
meaningful picture motion. Text reveals count only when the style says so (B1 semantic builds).
"""
from __future__ import annotations

from ..storyboard.schema import CAMERA_ACTIONS, TEXT_ACTIONS

DECORATIVE = {"light_flicker", "fx", "idle", "talk"}
STATE_REVEAL = {"prop_reveal", "prop_hide", "prop_state", "draw_on", "expression", "shadow_approach"}
ENVIRONMENT = {"light_on", "light_off", "light_move", "ambient_change", "prop_fall", "prop_move", "prop_bounce", "prop_shake"}


def classify(action: str) -> str:
    if action in CAMERA_ACTIONS:
        return "camera"
    if action in TEXT_ACTIONS:
        return "text"
    if action in DECORATIVE:
        return "decorative"
    if action in STATE_REVEAL:
        return "state_reveal"
    if action in ENVIRONMENT:
        return "environment"
    return "local_action"


def meaningful(ev: dict, count_text: bool) -> bool:
    kind = ev.get("motion_kind") or classify(ev.get("action", ""))
    if kind in ("camera", "decorative"):
        return False
    if kind == "text":
        return count_text
    if kind == "motivated_hold":
        return False
    return True


def change_windows(scene: dict, count_text: bool) -> list[tuple[float, float]]:
    wins: list[tuple[float, float]] = []
    for ev in scene.get("animation_events", []):
        if meaningful(ev, count_text):
            s = float(ev.get("start", 0))
            d = max(0.25, float(ev.get("duration", 0.5)))
            wins.append((s, s + d))
    if count_text:
        for tx in scene.get("texts", []):
            if tx.get("reveal", "write_on") != "none":
                s = float(tx.get("start", 0))
                wins.append((s, s + 0.5))
    wins.sort()
    return wins


def static_gaps(scene: dict, count_text: bool, scene_start_counts: bool = True) -> list[tuple[float, float]]:
    """Intervals without any meaningful change. A change *finishing* resets the clock:
    an unchanged state lasts from the end of one change to the start of the next."""
    dur = float(scene.get("duration", 0))
    wins = change_windows(scene, count_text)
    gaps = []
    cursor = 0.0 if scene_start_counts else -1e9
    for s, e in wins:
        if s > cursor:
            gaps.append((max(0.0, cursor), s))
        cursor = max(cursor, e)
    if dur > cursor:
        gaps.append((max(0.0, cursor), dur))
    return [(a, b) for a, b in gaps if b - a > 1e-3]


def longest_gap(scene: dict, count_text: bool) -> tuple[float, float, float]:
    gaps = static_gaps(scene, count_text)
    if not gaps:
        return (0.0, 0.0, 0.0)
    a, b = max(gaps, key=lambda g: g[1] - g[0])
    return (b - a, a, b)


def motion_report(scene: dict, count_text: bool, limit: float) -> dict:
    gaps = static_gaps(scene, count_text)
    over = [(round(a, 2), round(b, 2)) for a, b in gaps if b - a > limit + 1e-6]
    kinds: dict[str, int] = {}
    for ev in scene.get("animation_events", []):
        k = ev.get("motion_kind") or classify(ev.get("action", ""))
        kinds[k] = kinds.get(k, 0) + 1
    lg = max((b - a for a, b in gaps), default=0.0)
    return {"scene_id": scene.get("scene_id"), "duration": scene.get("duration"), "longest_static": round(lg, 2),
            "limit": limit, "violations": over, "event_kinds": kinds,
            "only_camera_or_decorative": all(k in ("camera", "decorative", "text") for k in kinds) if kinds else True}
