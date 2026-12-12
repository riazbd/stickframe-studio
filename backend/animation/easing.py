"""Easing curves. All map u in [0,1] -> [0,1] (overshooting curves may exceed it briefly)."""
from __future__ import annotations

import math
from typing import Callable

EaseFn = Callable[[float], float]


def _clamp(u: float) -> float:
    return 0.0 if u <= 0 else 1.0 if u >= 1 else u


def linear(u: float) -> float:
    return _clamp(u)


def ease_in(u: float) -> float:
    u = _clamp(u)
    return u * u * u


def ease_out(u: float) -> float:
    u = _clamp(u)
    return 1 - (1 - u) ** 3


def ease_in_out(u: float) -> float:
    u = _clamp(u)
    return 4 * u * u * u if u < 0.5 else 1 - (-2 * u + 2) ** 3 / 2


def anticipate(u: float, s: float = 1.6) -> float:
    """Pulls back first (anticipation) then moves through."""
    u = _clamp(u)
    return u * u * ((s + 1) * u - s)


def overshoot(u: float, s: float = 1.7) -> float:
    """Overshoots the target then settles (follow-through)."""
    u = _clamp(u) - 1
    return u * u * ((s + 1) * u + s) + 1


def anticipate_overshoot(u: float, s: float = 1.6) -> float:
    u = _clamp(u)
    s *= 1.525
    if u < 0.5:
        return ((2 * u) ** 2 * ((s + 1) * 2 * u - s)) / 2
    return ((2 * u - 2) ** 2 * ((s + 1) * (u * 2 - 2) + s) + 2) / 2


def bounce(u: float) -> float:
    u = _clamp(u)
    n1, d1 = 7.5625, 2.75
    if u < 1 / d1:
        return n1 * u * u
    if u < 2 / d1:
        u -= 1.5 / d1
        return n1 * u * u + 0.75
    if u < 2.5 / d1:
        u -= 2.25 / d1
        return n1 * u * u + 0.9375
    u -= 2.625 / d1
    return n1 * u * u + 0.984375


def elastic_settle(u: float) -> float:
    u = _clamp(u)
    if u in (0.0, 1.0):
        return u
    return 2 ** (-10 * u) * math.sin((u * 10 - 0.75) * (2 * math.pi) / 3) + 1


def ease_in_quad(u: float) -> float:
    """Free fall from rest: distance grows with the square of time."""
    u = _clamp(u)
    return u * u


def ease_out_quad(u: float) -> float:
    """Thrown upward: fast at first, slowing to the top of the arc."""
    u = _clamp(u)
    return u * (2 - u)


def step(u: float) -> float:
    return 1.0 if u >= 1 else 0.0


EASINGS: dict[str, EaseFn] = {
    "linear": linear,
    "ease_in": ease_in,
    "ease_out": ease_out,
    "ease_in_out": ease_in_out,
    "anticipate": anticipate,
    "overshoot": overshoot,
    "anticipate_overshoot": anticipate_overshoot,
    "bounce": bounce,
    "ease_in_quad": ease_in_quad,
    "ease_out_quad": ease_out_quad,
    "elastic": elastic_settle,
    "step": step,
}


def get_ease(name: str | None) -> EaseFn:
    return EASINGS.get(name or "ease_in_out", ease_in_out)


def lerp(a: float, b: float, u: float) -> float:
    return a + (b - a) * u


def lerp_angle(a: float, b: float, u: float) -> float:
    d = (b - a + 180) % 360 - 180
    return a + d * u


def smoothstep(e0: float, e1: float, x: float) -> float:
    if e1 == e0:
        return 1.0 if x >= e1 else 0.0
    u = _clamp((x - e0) / (e1 - e0))
    return u * u * (3 - 2 * u)
