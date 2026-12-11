"""Keyframe tracks with per-segment easing."""
from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from typing import Any

from .easing import get_ease, lerp


@dataclass(order=True)
class Keyframe:
    t: float
    value: float = field(compare=False)
    ease: str = field(default="ease_in_out", compare=False)  # easing used to arrive at this key


class Track:
    """A scalar property over time. Before the first key / after the last key it holds."""

    def __init__(self, default: float = 0.0):
        self.default = default
        self.keys: list[Keyframe] = []

    def add(self, t: float, value: float, ease: str = "ease_in_out") -> "Track":
        kf = Keyframe(float(t), float(value), ease)
        idx = bisect.bisect_left([k.t for k in self.keys], kf.t)
        if idx < len(self.keys) and abs(self.keys[idx].t - kf.t) < 1e-6:
            self.keys[idx] = kf
        else:
            self.keys.insert(idx, kf)
        return self

    def value_at(self, t: float) -> float:
        ks = self.keys
        if not ks:
            return self.default
        if t <= ks[0].t:
            return ks[0].value
        if t >= ks[-1].t:
            return ks[-1].value
        times = [k.t for k in ks]
        i = bisect.bisect_right(times, t)
        a, b = ks[i - 1], ks[i]
        span = b.t - a.t
        u = (t - a.t) / span if span > 0 else 1.0
        return lerp(a.value, b.value, get_ease(b.ease)(u))

    def last_value_before(self, t: float) -> float:
        return self.value_at(t)

    def velocity(self, t: float, dt: float = 1 / 30) -> float:
        return (self.value_at(t + dt) - self.value_at(t - dt)) / (2 * dt)

    def to_list(self) -> list[dict[str, Any]]:
        return [{"t": k.t, "v": k.value, "ease": k.ease} for k in self.keys]


class TrackSet:
    """Named tracks for one animated object (x, y, scale, rotation, opacity, ...)."""

    def __init__(self, defaults: dict[str, float]):
        self.tracks: dict[str, Track] = {k: Track(v) for k, v in defaults.items()}

    def track(self, name: str, default: float = 0.0) -> Track:
        if name not in self.tracks:
            self.tracks[name] = Track(default)
        return self.tracks[name]

    def key(self, name: str, t: float, value: float, ease: str = "ease_in_out") -> None:
        tr = self.track(name)
        if not tr.keys and t > 0:
            # anchor the current value at the start so the move begins at its event time
            tr.add(0.0, tr.default, "linear")
        tr.add(t, value, ease)

    def hold_then_move(self, name: str, t0: float, t1: float, value: float, ease: str = "ease_in_out") -> None:
        """Hold the current value until t0, then move to value by t1."""
        tr = self.track(name)
        current = tr.value_at(t0)
        self.key(name, t0, current, "linear")
        self.key(name, t1, value, ease)

    def sample(self, t: float) -> dict[str, float]:
        return {k: tr.value_at(t) for k, tr in self.tracks.items()}

    def motion_energy(self, t: float, names: tuple[str, ...], dt: float = 1 / 15) -> float:
        total = 0.0
        for n in names:
            tr = self.tracks.get(n)
            if tr and tr.keys:
                total += abs(tr.velocity(t, dt))
        return total
