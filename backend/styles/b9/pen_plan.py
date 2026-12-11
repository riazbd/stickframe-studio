"""The scene's pen: one writing queue for the whole canvas.

Owners are the scene's figures, objects, labels and underlines. Each has a semantic onset taken from the storyboard
(visible from the start, revealed by an event, or written at its text start). Owners with the same onset are drawn in
the order an explanation needs them: the figure and its action first, then objects, then labels. The kit scheduler
turns that into one serial list of growing paths that never overlap, waits out every editor operation, and speeds the
pen up (within limits) when the narration is short.

Figures and objects keep acting while and after they are drawn, so their paths are rebuilt every frame from the
current state; the schedule refers to them by position in the owner's fixed path list. Labels are written once at
their onset position and carried along when an editor drag moves them.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

from ...animation.scene_runtime import SceneRuntime
from ...config.settings import FORMATS
from ...rendering import sketch
from ..kit import lettering, pen, pen_schedule
from ..kit.pen import Stroke
from . import character_system, editor, props, typography
from .color_palette import INK

KIND_ORDER = {"char": 0, "prop": 1, "text": 2, "underline": 3}
END_HOLD = 1.0             # the finished canvas stays readable this long before the cut (and at the end)
REVEAL_ACTIONS = ("draw_on", "prop_reveal", "enter", "text_reveal")


@dataclass
class OwnerInfo:
    gid: str
    kind: str               # char | prop | text | underline
    ref: str                # the scene element (for an underline: its text)
    onset: float
    strokes: list[Stroke]   # scheduled paths (geometry at onset; times assigned)
    origin: tuple[float, float] = (0.0, 0.0)  # text position the lettering was written at
    hide_at: float | None = None

    @property
    def finish(self) -> float:
        return self.strokes[-1].end if self.strokes else self.onset


@dataclass
class ScenePlan:
    owners: list[OwnerInfo] = field(default_factory=list)
    plan: pen_schedule.Plan | None = None
    drags: list[editor.Drag] = field(default_factory=list)
    duration: float = 0.0
    fmt: str = "short"
    kept: set[str] = field(default_factory=set)

    def owner(self, gid: str) -> OwnerInfo | None:
        return next((o for o in self.owners if o.gid == gid), None)

    def active_at(self, t: float) -> bool:
        """The pen is writing, or an editor operation is under way."""
        return any(s.start <= t < s.end for s in (self.plan.strokes if self.plan else [])) or any(d.active(t) for d in self.drags)

    def ledger(self, scene_id: str) -> list[dict]:
        return pen_schedule.ledger(self.plan, scene_id) if self.plan else []


def text_strokes(spec_text: str, role: str, x: float, y: float, size_mult: float, portrait: bool, gid: str,
                 max_w: float, color: str | None = None) -> list[Stroke]:
    size = typography.role_size(role, portrait) * size_mult
    col = color or typography.ROLE_COLOR.get(role, INK)
    return lettering.write(spec_text, x, y, size, gid, sketch.seed_of(gid, spec_text), max_w=max_w, color=col,
                           width=typography.letter_width(size))


def underline_for(letters: list[Stroke], gid: str, size: float) -> list[Stroke]:
    if not letters:
        return []
    last_line = max(s.meta.get("line", 0) for s in letters)
    xs, ys = [], []
    for s in letters:
        if s.meta.get("line", 0) == last_line:
            x0, y0, x1, y1 = s.bounds()
            xs += [x0, x1]
            ys.append(y1)
    y = max(ys) + size * 0.32
    a, b = (min(xs) - size * 0.15, y + size * 0.04), (max(xs) + size * 0.2, y - size * 0.06)
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 + size * 0.08)
    pts = pen.organic(sketch.quad(a, mid, b, 16), sketch.seed_of(gid), size * 0.03, step=4.0)
    return [Stroke(gid, pts, typography.letter_width(size) * 1.25, typography.UNDERLINE_COLOR, "line", 0.8,
                   meta={"seed": sketch.seed_of(gid)})]


def _first_event(scene: dict, ref: str, actions: tuple[str, ...]) -> float | None:
    ts = [float(e.get("start", 0)) for e in scene.get("animation_events", []) if e.get("target") == ref and e.get("action") in actions]
    return min(ts) if ts else None


def build(scene: dict, style, fmt: str) -> ScenePlan:
    spec = FORMATS[fmt]
    W, H = spec.width, spec.height
    portrait = H > W
    rt = SceneRuntime(scene, style, fmt, W, H, spec.fps)
    dur = float(scene.get("duration", 0) or 0)
    char_h = style.char_base_height(fmt)
    owners: list[tuple[tuple, OwnerInfo]] = []

    def hide_time(ref: str) -> float | None:
        return _first_event(scene, ref, ("prop_hide", "text_hide", "exit"))

    for i, c in enumerate(scene.get("characters", [])):
        ref = c["ref"]
        on = 0.0 if c.get("visible", True) else (_first_event(scene, ref, REVEAL_ACTIONS) or 0.0)
        actor = rt.chars[ref]
        st = actor.state(min(dur, on + 0.05))
        sts = character_system.strokes(st, fmt)
        owners.append(((on, 0, i), OwnerInfo(ref, "char", ref, on, sts, hide_at=hide_time(ref))))
    for i, p in enumerate(scene.get("props", [])):
        ref = p["ref"]
        on = 0.0 if p.get("visible", True) else (_first_event(scene, ref, REVEAL_ACTIONS) or 0.0)
        pst = rt.props[ref].state(min(dur, on + 0.05))
        sts = props.strokes(pst, char_h)
        owners.append(((on, 1, i), OwnerInfo(ref, "prop", ref, on, sts, hide_at=hide_time(ref))))
    for i, tx in enumerate(scene.get("texts", [])):
        ref = tx["ref"]
        ta = rt.texts[ref]
        on = float(ta.start)
        x, y = float(tx.get("x", 0.5)) * W, float(tx.get("y", 0.2)) * H
        max_w = float(tx.get("max_width") or 0) * W if tx.get("max_width") else W * (0.84 if portrait else 0.7)
        size_mult = float(tx.get("size", 1.0) or 1.0)
        letters = text_strokes(tx["text"], tx.get("role", "headline"), x, y, size_mult, portrait, ref, max_w, tx.get("color"))
        owners.append(((on, 2, i), OwnerInfo(ref, "text", ref, on, letters, origin=(x, y), hide_at=hide_time(ref))))
        emph_t = _first_event(scene, ref, ("emphasis",))
        if tx.get("underline") or emph_t is not None:
            size = typography.role_size(tx.get("role", "headline"), portrait) * size_mult
            gid = f"{ref}~ul"
            ul = underline_for(letters, gid, size)
            u_on = emph_t if emph_t is not None else on
            owners.append(((u_on, 3, i), OwnerInfo(gid, "underline", ref, u_on, ul, origin=(x, y), hide_at=hide_time(ref))))
    owners.sort(key=lambda o: o[0])
    infos = [o for _, o in owners]
    drags = editor.drags(scene)
    blocked = [(d.t0, d.t1) for d in drags]
    kept = {x["ref"] for k in ("characters", "props", "texts") for x in scene.get(k, []) if x.get("predrawn")}
    for o in infos:  # ink kept from the previous scene: on the canvas from the first frame, never re-drawn
        if o.ref in kept:
            o.onset = -1.0
            for st_ in o.strokes:
                st_.start = st_.end = -1.0
                st_.sid = st_.sid or f"{o.gid}#kept"
    live = [o for o in infos if o.ref not in kept]
    plan = pen_schedule.schedule([pen_schedule.Owner(o.gid, o.strokes, o.onset) for o in live],
                                 max(0.5, dur - END_HOLD), blocked, seed=sketch.seed_of(scene.get("scene_id", "scene")))
    return ScenePlan(infos, plan, drags, dur, fmt, kept)


# ------------------------------------------------------------------ cache (one plan per rendered scene)
_CACHE: dict[str, ScenePlan] = {}


def scene_key(scene: dict, fmt: str, style_version: str) -> str:
    clean = {k: v for k, v in scene.items() if not k.startswith("_")}
    raw = json.dumps(clean, sort_keys=True, default=str)
    return hashlib.sha1(f"{fmt}|{style_version}|{raw}".encode("utf-8")).hexdigest()


def plan_for(scene: dict, style, fmt: str) -> ScenePlan:
    """The scene's plan, built once per distinct scene content (the scene dict is never modified)."""
    key = scene_key(scene, fmt, style.info.version)
    hit = _CACHE.get(key)
    if hit is None:
        hit = build(scene, style, fmt)
        if len(_CACHE) > 24:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = hit
    return hit
