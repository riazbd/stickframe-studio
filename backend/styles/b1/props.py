"""B1 prop treatment: thin wobbly ink outline over a slightly off-register marker fill.
Supports draw-on (outline first, then the marker fill washes in)."""
from __future__ import annotations

from ...animation.state import PropState
from ...assets.prop_geometry import PROPS
from ...rendering import sketch
from ...rendering.canvas import Canvas
from .color_palette import INK, ROLE_FILL

LINE_W = 0.0042  # fraction of character height


def draw(cv: Canvas, st: PropState, boil: int, char_height: float) -> None:
    pd = PROPS.get(st.prop_id)
    if pd is None or st.opacity <= 0.003:
        return
    params = dict(pd.defaults)
    params.update(st.params)
    prims = pd.draw(params)
    unit = char_height / 100.0 * st.scale
    lw = char_height * LINE_W * max(0.6, min(1.6, st.scale ** 0.5))
    seed = sketch.seed_of(st.ref, st.prop_id)
    prog = st.progress
    outline_p = min(1.0, prog / 0.7) if prog < 1 else 1.0
    fill_a = 0.0 if prog < 0.7 else min(1.0, (prog - 0.7) / 0.3)
    overrides = st.params.get("colors") or {}
    for i, pr in enumerate(prims):
        role_color = overrides.get(pr.role) or ROLE_FILL.get(pr.role, ROLE_FILL["body"])
        op = st.opacity * pr.opacity
        if pr.kind == "ellipse":
            cx, cy, rx, ry = pr.ell
            pts = sketch.ellipse_pts(cx, cy, rx, ry, 28)
        else:
            pts = pr.pts or []
        wpts = sketch.transform(pts, st.x, st.y, unit, st.rotation, st.flip)
        if pr.kind != "line" and pr.role not in ("none",) and fill_a > 0:
            off = (unit * 0.8, unit * 0.6)  # marker fill slightly off-register
            fpts = [(x + off[0], y + off[1]) for x, y in wpts] if pr.role not in ("glow", "dark", "ink") else wpts
            fop = 0.92 if pr.role in ("dark", "ink") else 0.85
            cv.polygon(fpts, fill=role_color, opacity=op * fill_a * fop)
        if pr.kind == "line":
            color = INK if pr.role == "ink" else role_color
            cv.ink(sketch.wobble(wpts, lw * 0.25, seed + i, boil), color, lw * pr.width, opacity=op, taper=0.25, progress=outline_p)
        elif pr.stroke:
            closed = wpts + [wpts[0]] if wpts and wpts[0] != wpts[-1] else wpts
            cv.ink(sketch.wobble(closed, lw * 0.3, seed + i, boil), INK, lw * pr.width, opacity=op, taper=0.05, progress=outline_p)
