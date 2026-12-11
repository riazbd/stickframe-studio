"""B4 prop treatment: flat painted fills, confident dark contour, restrained cel-shade patch."""
from __future__ import annotations

from ...animation.state import PropState
from ...assets.prop_geometry import PROPS
from ...rendering import sketch
from ...rendering.canvas import Canvas, shade
from .backgrounds import clip_halfplane
from .color_palette import CONTOUR, ROLE_FILL

LINE_W = 0.0068


def draw(cv: Canvas, st: PropState, char_height: float) -> None:
    pd = PROPS.get(st.prop_id)
    if pd is None or st.opacity <= 0.003:
        return
    params = dict(pd.defaults)
    params.update(st.params)
    prims = pd.draw(params)
    unit = char_height / 100.0 * st.scale
    lw = char_height * LINE_W * max(0.55, min(1.5, st.scale ** 0.5))
    overrides = st.params.get("colors") or {}
    reveal = st.progress
    for pr in prims:
        op = st.opacity * pr.opacity * (1.0 if reveal >= 1 else reveal)
        if op <= 0.003:
            continue
        col = overrides.get(pr.role) or ROLE_FILL.get(pr.role, ROLE_FILL["body"])
        if pr.kind == "ellipse":
            cx, cy, rx, ry = pr.ell
            pts = sketch.ellipse_pts(cx, cy, rx, ry, 28)[:-1]
        else:
            pts = list(pr.pts or [])
        wp = sketch.transform(pts, st.x, st.y, unit, st.rotation, st.flip)
        if pr.kind == "line":
            cv.ink(wp, CONTOUR if pr.role == "ink" else col, lw * pr.width * 1.1, opacity=op, taper=0.05)
            continue
        if len(wp) < 3:
            continue
        cv.polygon(wp, fill=col, opacity=op)
        if pr.shade and pr.role not in ("glow", "glass", "dark", "ink"):
            xs = [p[0] for p in wp]
            span = (max(xs) - min(xs)) or 1.0
            cut = sum(xs) / len(xs) + span * 0.14
            sh = clip_halfplane(wp, 1.0, 0.0, cut)
            if len(sh) >= 3:
                cv.polygon(sh, fill=shade(col, 0.74), opacity=op)
        if pr.stroke:
            cv.ink_closed(wp + [wp[0]], CONTOUR, lw * pr.width, opacity=op)
