"""Event params come from a model and are untrusted: numbers sometimes arrive as words ("rotation": "fast").

`clean_params` keeps every known numeric param a finite float and drops the ones that can't be read as a number,
so the event falls back to its default instead of crashing the render."""
from __future__ import annotations

import math
from typing import Any

NUMERIC = frozenset({
    "x", "y", "dx", "dy", "depth", "distance", "height", "ground_y", "spin", "bounciness", "amp", "rotation",
    "scale", "grow", "reach", "dangle", "angle", "intensity", "level", "size", "amount", "price",
})


def clean_params(p: Any) -> dict:
    if not isinstance(p, dict):
        return {}
    out: dict = {}
    for k, v in p.items():
        if k in NUMERIC:
            if isinstance(v, bool):
                continue
            if isinstance(v, str):
                try:
                    v = float(v.strip().rstrip("%"))
                except ValueError:
                    continue
            if not isinstance(v, (int, float)) or not math.isfinite(v):
                continue
            v = float(v)
        out[k] = v
    return out
