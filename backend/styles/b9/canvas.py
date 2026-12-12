"""Canvases that span several scenes, and film-level drawing rules.

A scene whose background says `continue_canvas` keeps the previous scene's finished ink: its figures, objects and
words are copied in as `predrawn` elements at the positions where they ended (after any drags), so the pen goes on
building the same explanation instead of redrawing the same figure for every sentence. A scene without the flag is
a clean cut to a fresh white canvas.

Every film gets at least one real editor drag: if the storyboard planned none, the best candidate label (written a
little off its place, then dragged home after it is finished) is chosen in the longest scene that has room.
"""
from __future__ import annotations

import copy

from ...animation.scene_runtime import SceneRuntime
from ...config.settings import FORMATS
from . import motion_rules, pen_plan

HIDE = ("prop_hide", "text_hide", "exit")
PRESENTER_KEEP_UNDER = 7.0  # seconds: a shorter wiped scene keeps its presenter (redrawing them took ~2 s of it)


def _hidden_at_end(scene: dict, ref: str) -> bool:
    return any(e.get("target") == ref and e.get("action") in HIDE for e in scene.get("animation_events", []))


def _unique(ref: str, taken: set[str]) -> str:
    if ref not in taken:
        return ref
    n = 2
    while f"{ref}_{n}" in taken:
        n += 1
    return f"{ref}_{n}"


def _same(kind: str, a: dict, b: dict) -> bool:
    key = {"characters": "character_id", "props": "prop_id", "texts": "text"}[kind]
    return a.get(key) == b.get(key)


def carry(prev: dict, scene: dict, style, fmt: str, presenter_only: bool = False) -> None:
    """Copy prev's final ink into scene as predrawn elements. An element of the scene with the same ref and identity
    (character, object or words) is that element continuing on the canvas: the kept ink replaces it, and its events
    still apply. presenter_only (a wiped board): keep only a figure that stands where it stood, so the pen spends the
    short scene on the new explanation instead of redrawing the same person every other sentence."""
    matched: set[str] = set()
    for kind in ("characters", "props", "texts"):
        if presenter_only and kind != "characters":
            continue
        mine = {x["ref"]: x for x in scene.get(kind, [])}
        for x in prev.get(kind, []):
            cur = mine.get(x["ref"])
            if cur is not None and _same(kind, cur, x) and (not presenter_only or (
                    abs(float(cur.get("x", 0.5)) - float(x.get("x", 0.5))) < 0.05 and cur.get("facing") == x.get("facing")
                    and x.get("visible", True) and cur.get("visible", True))):
                scene[kind] = [y for y in scene[kind] if y is not cur]
                matched.add(x["ref"])
    spec = FORMATS[fmt]
    W, H = spec.width, spec.height
    dur = float(prev.get("duration", 0) or 0)
    rt = SceneRuntime(prev, style, fmt, W, H, spec.fps)
    fs = rt.frame(max(0.0, dur - 0.01))
    taken = {x["ref"] for k in ("characters", "props", "texts", "lights") for x in scene.get(k, [])}
    chars = {c.ref: c for c in fs.characters}
    props = {p.ref: p for p in fs.props}
    texts = {t.ref: t for t in fs.texts}
    carried: dict[str, list] = {"characters": [], "props": [], "texts": []}
    for c in prev.get("characters", []):
        st = chars.get(c["ref"])
        if st is None or _hidden_at_end(prev, c["ref"]) or st.opacity < 0.5 or (presenter_only and c["ref"] not in matched):
            continue
        exprs = [e for e in prev.get("animation_events", []) if e.get("target") == c["ref"]
                 and (e.get("action") == "expression" or "expression" in (e.get("params") or {}))]
        expr = ((exprs[-1].get("params") or {}).get("expression") if exprs else None) or c.get("expression", "neutral")
        nc = {k: v for k, v in c.items() if k not in ("visible",)}
        nc.update({"ref": _unique(c["ref"], taken), "x": round(st.x / W, 4), "y": round(st.y / H, 4), "pose": c.get("pose", "stand"),
                   "expression": expr, "predrawn": True, "visible": True, "talking": False})
        taken.add(nc["ref"])
        carried["characters"].append(nc)
    for p in ([] if presenter_only else prev.get("props", [])):
        st = props.get(p["ref"])
        if st is None or _hidden_at_end(prev, p["ref"]) or st.opacity < 0.5 or p.get("held_by"):
            continue
        np_ = {k: v for k, v in p.items() if k not in ("held_by",)}
        np_.update({"ref": _unique(p["ref"], taken), "x": round(st.x / W, 4), "y": round(st.y / H, 4), "scale": st.scale,
                    "rotation": st.rotation, "predrawn": True, "visible": True})
        taken.add(np_["ref"])
        carried["props"].append(np_)
    for t in ([] if presenter_only else prev.get("texts", [])):
        st = texts.get(t["ref"])
        if st is None or _hidden_at_end(prev, t["ref"]) or st.opacity < 0.5:
            continue
        nt = dict(t)
        emph = any(e.get("target") == t["ref"] and e.get("action") == "emphasis" for e in prev.get("animation_events", []))
        nt.update({"ref": _unique(t["ref"], taken), "x": round(st.x / W, 4), "y": round(st.y / H, 4), "start": 0.0, "end": None,
                   "predrawn": True, "underline": bool(t.get("underline") or emph)})
        taken.add(nt["ref"])
        carried["texts"].append(nt)
    for k, items in carried.items():
        scene[k] = items + list(scene.get(k, []))


def link_scenes(scenes: list[dict], style, fmt: str) -> None:
    for i, sc in enumerate(scenes):
        if not i or not (sc.get("background") or {}).get("continue_canvas"):
            for k in ("characters", "props", "texts"):  # a fresh canvas: nothing is kept, so draw everything
                sc[k] = [x for x in sc.get(k, []) if not x.get("predrawn")]
                for x in sc.get(k, []):
                    x["predrawn"] = False
            if i and fmt == "short" and float(sc.get("duration") or 0) < PRESENTER_KEEP_UNDER:
                carry(scenes[i - 1], sc, style, fmt, presenter_only=True)
            continue
        for k in ("characters", "props", "texts"):  # rebuilding: drop ink carried by an earlier pass
            sc[k] = [x for x in sc.get(k, []) if not x.get("predrawn")]
        carry(scenes[i - 1], sc, style, fmt)


def finish_film(scenes: list[dict], style, fmt: str) -> None:
    if not scenes or any(e.get("action") == "drag" for sc in scenes for e in sc.get("animation_events", [])):
        return
    spec = FORMATS[fmt]
    best = None
    for sc in scenes:
        sp = pen_plan.build(sc, style, fmt)
        room = [(a, b) for a, b in motion_rules.gaps(sc, sp) if b - a >= motion_rules.DRAG_SECONDS + 0.4]
        if room:
            a, b = max(room, key=lambda g: g[1] - g[0])
            if best is None or b - a > best[2] - best[1]:
                best = (sc, a, b, sp)
    if best is None:
        # no room anywhere: lengthen nothing, but take the last scene's tail after the pen finishes
        sc = max(scenes, key=lambda s: float(s.get("duration", 0)))
        sp = pen_plan.build(sc, style, fmt)
        a = sp.plan.finish + 0.1 if sp.plan else 0.0
        b = float(sc.get("duration", 0))
        if b - a < motion_rules.DRAG_SECONDS + 0.2:
            return
        best = (sc, a, b, sp)
    sc, a, b, sp = best
    trial = copy.deepcopy(sc)
    ev = motion_rules._auto_drag(trial, sp, a, b, spec.width, spec.height)
    if ev is None:
        return
    sc.clear()
    sc.update(trial)
    ev["id"] = f"auto_{len(sc.get('animation_events', []))}"
    sc.setdefault("animation_events", []).append(ev)
    sc["animation_events"].sort(key=lambda e: e.get("start", 0))
