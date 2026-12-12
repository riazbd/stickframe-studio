"""One pen for a whole canvas.

Every growing path in a scene (figures, props, letters, arrows, late additions) goes through one queue: the pen
finishes a path, lifts, travels, and only then starts the next. Owners (a character, a label, an arrow) have a
semantic onset from the storyboard; the pen never starts an owner before its onset, and never draws while an editor
operation (select / drag / release) holds the canvas. When the work does not fit the narration, the pen speeds up
and its pauses shorten, within limits, instead of drawing two things at once.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from .pen import Stroke, ease_pen

BASE_SPEED = 950.0          # design units per second for an ordinary contour line (a confident marker hand)
LETTER_SPEED = 400.0        # handwriting at a 40-unit cap height: slower per unit of ink, but its strokes are short
LETTER_REF = 40.0           # big letters are written with faster, larger movements (time grows slower than size)
MIN_DUR = {"line": 0.12, "arrow": 0.10, "letter": 0.045, "mark": 0.06}
MAX_DUR = 1.4
LIFT = {"line": (0.05, 0.12), "arrow": (0.04, 0.09), "letter": (0.012, 0.035), "mark": (0.03, 0.07)}
WORD_GAP = (0.06, 0.12)     # pen lift between words
OWNER_PAUSE = 0.16          # breath after an owner is complete
MAX_SPEEDUP = 3.2


@dataclass
class Owner:
    gid: str
    strokes: list[Stroke]
    onset: float = 0.0
    pause_after: float = OWNER_PAUSE


@dataclass
class Plan:
    strokes: list[Stroke] = field(default_factory=list)
    finish: float = 0.0
    speedup: float = 1.0
    overflow: float = 0.0       # seconds the drawing still runs past the budget at maximum speed
    blocked: list[tuple[float, float]] = field(default_factory=list)


def _draw_owner(ow: Owner, t: float, k: float, rng: random.Random) -> float:
    """Assign times to one owner's strokes from t at speed factor k; returns when the owner is complete."""
    pause_k = 1.0 / k
    for i, st in enumerate(ow.strokes):
        if st.kind == "letter":
            speed = LETTER_SPEED * max(0.8, float(st.meta.get("size", LETTER_REF)) / LETTER_REF) ** 0.7 * k
        else:
            speed = BASE_SPEED * k
        dur = st.length / speed * st.pace * rng.uniform(0.88, 1.14)
        dur = max(MIN_DUR.get(st.kind, 0.1) / min(k, 1.6), min(MAX_DUR, dur))
        st.start, st.end = t, t + dur
        if i + 1 < len(ow.strokes):
            nxt = ow.strokes[i + 1]
            lo, hi = WORD_GAP if st.meta.get("word_end") else LIFT.get(nxt.kind, LIFT["line"])
            t = st.end + rng.uniform(lo, hi) * pause_k
        else:
            t = st.end
    return t


def _segment(owners: list[Owner], t: float, k: float, deadline: float | None, seed: int) -> tuple[int, float]:
    """Draw owners in order from t; stop before an owner that would still be writing at the deadline (an editor
    operation must never cut an owner in half). Returns (owners drawn, time the pen is free)."""
    rng = random.Random(seed)
    for n, ow in enumerate(owners):
        start = max(t, ow.onset)
        saved = [(s.start, s.end) for s in ow.strokes]
        end = _draw_owner(ow, start, k, rng)
        if deadline is not None and end > deadline:
            for s, (a, b) in zip(ow.strokes, saved):
                s.start, s.end = a, b
            return n, t
        t = end + ow.pause_after / k
    return len(owners), t


GROUP_GAP = 0.5      # owners whose onsets are this close are one beat (drawn at one pace)
LAG = 1.4            # a beat may still be finishing this long after the next beat's onset (a viewer follows a short lag)
SOFT_SPEEDUP = 2.0   # catching up with the narration may speed the pen this much; editor operations and the cut more


def _ladder(limit: float) -> list[float]:
    ks, k = [1.0], 1.0
    while k < limit:
        k = min(limit, k * 1.12)
        ks.append(k)
    return ks


KMIN_STEPS = (1.0, 1.25, 1.5, 1.8, 2.2, 2.6)
SHORT_SCENE = 8.0  # seconds of drawing budget


def schedule(owners: list[Owner], budget_end: float, blocked: list[tuple[float, float]] | None = None,
             seed: int = 0) -> Plan:
    """Beat by beat at the slowest pace that keeps each beat on time (below). If that runs past the budget (the
    last words of a short scene were still being written at the cut, or never appeared), every beat gets a higher
    floor pace if that makes the whole scene fit; the earlier beats give up a little calm so the label is readable."""
    plan = None
    for kmin in KMIN_STEPS + (MAX_SPEEDUP,):
        plan = _schedule_once(owners, budget_end, blocked, seed, kmin)
        if plan.overflow <= 1e-6:
            return plan
    if budget_end < SHORT_SCENE:
        return plan  # a few seconds: everything already moves fast, and the least overrun shows the most words
    # a long scene that cannot fit anyway: only the crowded beat hurries, so the calm beats stay calm
    return _schedule_once(owners, budget_end, blocked, seed, 1.0)


def _schedule_once(owners: list[Owner], budget_end: float, blocked: list[tuple[float, float]] | None = None,
                   seed: int = 0, kmin: float = 1.0) -> Plan:
    """Serial schedule, beat by beat. Each beat (owners with nearly the same onset) runs at the slowest pen speed that
    keeps it from running late into the next beat, so one tight passage does not rush the whole scene. Editor
    operations are hard walls: an owner is never cut in half by one; work that cannot fit before it is drawn after."""
    blocked = sorted(blocked or [])
    owners = sorted(owners, key=lambda o: o.onset)  # stable: same onset keeps storyboard order
    beats: list[list[Owner]] = []
    for ow in owners:
        if beats and ow.onset - beats[-1][0].onset <= GROUP_GAP:
            beats[-1].append(ow)
        else:
            beats.append([ow])
    t, kmax, seg = 0.0, 1.0, 0
    queue = [list(b) for b in beats]
    while queue:
        beat = queue.pop(0)
        t = max(t, beat[0].onset)
        for a, b in blocked:  # nothing starts inside an operation
            if a - 1e-9 <= t < b:
                t = b + 0.08
        nxt_block = next(((a, b) for a, b in blocked if a >= t), None)
        hard = (nxt_block[0] - 0.05) if nxt_block else budget_end
        soft = min(hard, queue[0][0].onset + LAG) if queue else hard
        chosen, n, free = 1.0, 0, t
        for k in [kmin] + [k for k in _ladder(MAX_SPEEDUP) if k > kmin]:
            n, free = _segment(beat, t, k, hard if nxt_block else None, seed + seg * 101)
            chosen = k
            fits_soft = n == len(beat) and free <= soft + 1e-9
            if fits_soft or (k >= SOFT_SPEEDUP and n == len(beat) and free <= hard + 1e-9):
                break
        if nxt_block and n < len(beat):  # will not fit before the operation: natural pace, rest after it
            chosen = 1.15
            n, free = _segment(beat, t, chosen, hard, seed + seg * 101)
            rest = beat[n:]
            if rest:
                queue.insert(0, rest)
            t = max(free, nxt_block[1] + 0.08)
        else:
            t = free
        if n:
            kmax = max(kmax, chosen)
        seg += 1
    strokes = [s for o in owners for s in o.strokes]
    for n_, s in enumerate(strokes):
        s.sid = s.sid or f"{s.gid}#{n_}"
    finish = max((s.end for s in strokes), default=0.0)
    return Plan(strokes, finish, kmax, max(0.0, finish - budget_end), blocked)


def progress(st: Stroke, t: float) -> float:
    if t <= st.start:
        return 0.0
    if t >= st.end:
        return 1.0
    return ease_pen((t - st.start) / max(1e-6, st.end - st.start))


def max_concurrency(strokes: list[Stroke]) -> tuple[int, list[tuple[str, str]]]:
    """How many paths are being written at the same moment (must be 1), and the overlapping pairs if not."""
    ev = sorted(strokes, key=lambda s: s.start)
    worst, pairs = (1 if ev else 0), []
    for i, a in enumerate(ev):
        live = 1
        for b in ev[i + 1:]:
            if b.start >= a.end - 1e-9:
                break
            live += 1
            pairs.append((a.sid, b.sid))
        worst = max(worst, live)
    return worst, pairs


def ledger(plan: Plan, scene_id: str) -> list[dict]:
    """The inspectable stroke ledger: one row per growing path."""
    return [{"scene": scene_id, "stroke": s.sid, "gid": s.gid, "kind": s.kind, "start": round(s.start, 3),
             "end": round(s.end, 3)} for s in plan.strokes]
