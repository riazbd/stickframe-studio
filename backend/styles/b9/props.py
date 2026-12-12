"""B9 objects: the shared prop geometry drawn as outline pen paths (no fills, no shading).

Each outlined primitive is one path. Accent roles are drawn in red; everything else in black. Small unstroked dots
(the point of a question mark, a pupil) become tiny pen marks; colour fields with no outline are left out, the way a
whiteboard drawing would leave them.
"""
from __future__ import annotations

from ...animation.state import PropState
from ...assets.prop_geometry import PROPS
from ...rendering import sketch
from ..kit import pen
from ..kit.pen import Stroke
from .color_palette import INK, RED

LINE_W = 0.0068   # fraction of the figure height
SKIP_ROLES = {"glow", "none"}
RED_ROLES = {"accent"}
INK_PROPS = {"arrow"}  # relations are drawn in black; red is kept for what matters


def strokes(st: PropState, char_height: float) -> list[Stroke]:
    pd = PROPS.get(st.prop_id)
    if pd is None:
        return []
    params = dict(pd.defaults)
    params.update(st.params)
    unit = char_height / 100.0 * st.scale
    lw = char_height * LINE_W * max(0.7, min(1.4, st.scale ** 0.5))
    amp = char_height * 0.0016
    seed = sketch.seed_of(st.ref, st.prop_id)
    out: list[Stroke] = []
    for i, pr in enumerate(pd.draw(params)):
        if pr.role in SKIP_ROLES:
            continue
        color = RED if pr.role in RED_ROLES and st.prop_id not in INK_PROPS else INK
        width = lw * max(0.7, min(1.5, pr.width))
        if pr.kind == "ellipse":
            cx, cy, rx, ry = pr.ell
            (wx, wy), = sketch.transform([(cx, cy)], st.x, st.y, unit, st.rotation, st.flip)
            rxs, rys = abs(rx * unit), abs(ry * unit)
            if not pr.stroke:
                if max(rxs, rys) / max(st.scale, 1e-6) > char_height * 0.03:
                    continue  # a colour field: not drawn on a whiteboard (judged at scale 1: a big "?" keeps its dot)
                # a dot is a solid pen mark: a small loop under a stroke wide enough to fill it (a big one read as a ring)
                r = max(rxs, rys, width * 0.3)
                pts = pen.loop(wx, wy, max(rxs * 0.5, width * 0.3), max(rys * 0.5, width * 0.3), seed + i, 0.0, step=2.0)
                out.append(Stroke(st.ref, pts, max(width * 1.4, r * 1.15), color, "mark", meta={"seed": seed + i}))
                continue
            pts = pen.loop(wx, wy, rxs, rys, seed + i, amp, step=max(2.5, char_height * 0.01))
            out.append(Stroke(st.ref, pts, width, color, "line", 1.1, meta={"seed": seed + i}))
            continue
        if not pr.stroke or not pr.pts:
            continue
        wpts = sketch.transform(pr.pts, st.x, st.y, unit, st.rotation, st.flip)
        closed = pr.kind == "poly" and pr.closed
        pts = pen.organic(wpts, seed + i, amp, step=max(2.5, char_height * 0.01), closed=closed,
                          overshoot=0.25 if closed else 0.0)
        out.append(Stroke(st.ref, pts, width, color, "line", 1.1 if closed else 1.0, meta={"seed": seed + i}))
    return out
