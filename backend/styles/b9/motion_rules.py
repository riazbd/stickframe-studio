"""B9 motion rules: the pen writing is the picture's main action.

A window counts as "still" when the pen is not writing, no editor operation is running and no figure or object acts.
Gaps longer than MAX_STATIC are filled with explanation work, in this order: reveal an object the scene has but has not
drawn yet, underline a label that matters, place a finished label with an editor drag (written slightly off its spot,
then dragged into place), and only then a small gesture by a figure.
"""
from __future__ import annotations

from ...animation.motion_analysis import change_windows
from . import pen_plan

MAX_STATIC = 3.0
TARGET_GAP = 2.4
COUNT_TEXT = False      # text is counted through the pen schedule itself
DRAG_SECONDS = 1.5
GESTURES = ["nod", "point", "think", "lean_in"]


def activity_windows(scene: dict, plan: pen_plan.ScenePlan) -> list[tuple[float, float]]:
    wins = list(change_windows(scene, False))
    for o in plan.owners:
        if o.strokes:
            wins.append((o.strokes[0].start, o.finish))
    wins += [(d.t0, d.t1) for d in plan.drags]
    return sorted(wins)


def gaps(scene: dict, plan: pen_plan.ScenePlan) -> list[tuple[float, float]]:
    dur = float(scene.get("duration", 0))
    out, cursor = [], 0.0
    for s, e in activity_windows(scene, plan):
        if s > cursor:
            out.append((cursor, s))
        cursor = max(cursor, e)
    if dur > cursor:
        out.append((cursor, dur))
    return [(a, b) for a, b in out if b - a > 1e-3]


def _free_spot(label: pen_plan.OwnerInfo, plan: pen_plan.ScenePlan, x: float, y: float, W: float, H: float):
    """Where to write a label before dragging it home: off its place, on clear canvas, inside the safe area."""
    b = [s.bounds() for s in label.strokes]
    lx0, ly0, lx1, ly1 = min(v[0] for v in b), min(v[1] for v in b), max(v[2] for v in b), max(v[3] for v in b)
    pad = 0.012 * min(W, H)
    others = []
    for o in plan.owners:
        if o.gid in (label.gid, f"{label.gid}~ul") or not o.strokes:
            continue
        ob = [s.bounds() for s in o.strokes]
        others.append((min(v[0] for v in ob) - pad, min(v[1] for v in ob) - pad, max(v[2] for v in ob) + pad, max(v[3] for v in ob) + pad))
    portrait = H > W
    y_max = 0.74 if portrait else 0.86  # stay clear of the caption line
    for dx, dy in ((-0.14, 0.06), (0.14, 0.06), (-0.14, -0.06), (0.14, -0.06), (0.0, 0.08), (0.0, -0.08), (-0.22, 0.0), (0.22, 0.0)):
        if portrait:
            dx, dy = dx * 1.2, dy * 0.8
        ox, oy = dx * W, dy * H
        box = (lx0 + ox, ly0 + oy, lx1 + ox, ly1 + oy)
        if box[0] < 0.05 * W or box[2] > 0.95 * W or box[1] < 0.05 * H or box[3] > y_max * H:
            continue
        if any(box[0] < r[2] and box[2] > r[0] and box[1] < r[3] and box[3] > r[1] for r in others):
            continue
        return round(x + dx, 3), round(y + dy, 3)
    return None


def _auto_drag(scene: dict, plan: pen_plan.ScenePlan, a: float, b: float, W: float, H: float) -> dict | None:
    """Write a finished label a little off its place and drag it home (placing the label is the edit's reason)."""
    if any(e.get("action") == "drag" for e in scene.get("animation_events", [])) or b - a < DRAG_SECONDS + 0.4:
        return None
    for o in reversed(plan.owners):
        if o.kind != "text" or o.finish > a:
            continue
        tx = next((t for t in scene.get("texts", []) if t["ref"] == o.ref), None)
        if tx is None or tx.get("predrawn") or tx.get("role") not in ("label", "note", "number", "payoff", "setup") or str(tx["ref"]).startswith("open_"):
            continue
        x, y = float(tx.get("x", 0.5)), float(tx.get("y", 0.2))
        spot = _free_spot(o, plan, x, y, W, H)
        if spot is None:
            continue
        sx, sy = spot
        tx["x"], tx["y"] = round(sx, 3), round(sy, 3)
        return {"action": "drag", "target": tx["ref"], "start": round(a + 0.2, 2), "duration": DRAG_SECONDS,
                "params": {"x": round(x, 3), "y": round(y, 3)}, "motion_kind": "local_action",
                "intent": "auto: drag the finished label into its place in the explanation"}
    return None


def ensure_motion_density(scene: dict, style, fmt: str) -> dict:
    from ...config.settings import FORMATS
    spec = FORMATS[fmt]
    evs = scene.setdefault("animation_events", [])
    # objects are drawn by the pen: a reveal is a draw_on (never a scale pop)
    for e in evs:
        if e.get("action") == "prop_reveal":
            e["action"] = "draw_on"
    gi = 0
    for _ in range(10):
        plan = pen_plan.build(scene, style, fmt)
        long_gaps = [g for g in gaps(scene, plan) if g[1] - g[0] > MAX_STATIC]
        # the hold at the very end of a scene is reading time for the finished canvas, up to the limit
        if not long_gaps:
            break
        a, b = long_gaps[0]
        t = round(max(a + 0.2, min(a + TARGET_GAP * 0.8, b - 0.4)), 2)
        revealed = {e.get("target") for e in evs if e.get("action") in ("draw_on", "prop_reveal")}
        pending = [p for p in scene.get("props", []) if not p.get("visible", True) and p["ref"] not in revealed]
        plain = [tx for tx in scene.get("texts", []) if not tx.get("underline")
                 and not any(e.get("action") == "emphasis" and e.get("target") == tx["ref"] for e in evs)
                 and float(tx.get("start", 0)) < a and tx.get("role") in ("payoff", "number", "warning", "setup", "headline")]
        ev = None
        if pending:
            ev = {"action": "draw_on", "target": pending[0]["ref"], "start": t, "duration": 0.8,
                  "intent": "auto: draw the next element of the explanation"}
        elif plain:
            ev = {"action": "emphasis", "target": plain[0]["ref"], "start": t, "duration": 0.6,
                  "intent": "auto: underline the point being made"}
        else:
            ev = _auto_drag(scene, plan, a, b, spec.width, spec.height)
            if ev is None:
                chars = [c for c in scene.get("characters", []) if c.get("visible", True)]
                if not chars:
                    break
                g = GESTURES[gi % len(GESTURES)]
                params = {}
                if g == "point":
                    tgts = [p["ref"] for p in scene.get("props", [])]
                    if tgts:
                        params = {"at": tgts[0]}
                    else:
                        g = "nod"
                ev = {"action": g, "target": chars[gi % len(chars)]["ref"], "start": t, "duration": 0.9, "params": params,
                      "intent": "auto: the figure reacts to the explanation"}
                gi += 1
        ev["id"] = f"auto_{len(evs)}"
        evs.append(ev)
        evs.sort(key=lambda e: e.get("start", 0))
    return scene
