"""Episode timeline / sync engine.

Scene timing follows the *measured* narration: each scene lasts as long as its narration
segments (plus lead-in, inter-segment gaps and a tail) unless the scene duration is locked.
Events inside the scene are retimed proportionally so actions still land on their lines.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field

from ..storyboard.schema import retime_scene

SCENE_TAIL = 0.35        # breath after the last line of a scene
FIRST_LEAD = 0.25        # first line starts slightly after picture
MIN_SCENE = 1.2


@dataclass
class Placement:
    segment_id: str
    scene_id: str
    start: float          # episode time
    duration: float
    measured: bool        # False -> estimated duration (no audio yet)


@dataclass
class Timeline:
    scenes: list[dict]                        # retimed scene dicts with "_start"
    placements: list[Placement] = field(default_factory=list)
    duration: float = 0.0
    warnings: list[str] = field(default_factory=list)

    def scene_at(self, t: float) -> tuple[dict, float]:
        for sc in self.scenes:
            if sc["_start"] <= t < sc["_start"] + sc["duration"]:
                return sc, t - sc["_start"]
        last = self.scenes[-1]
        return last, min(t - last["_start"], last["duration"])

    def to_dict(self) -> dict:
        return {"duration": round(self.duration, 3),
                "scenes": [{"scene_id": s["scene_id"], "start": round(s["_start"], 3), "duration": s["duration"],
                            "segments": s.get("narration_segment_ids", [])} for s in self.scenes],
                "placements": [p.__dict__ for p in self.placements], "warnings": self.warnings}


def cast_seed_of(scenes: list[dict]) -> str:
    """One seed per video, from its own story: styles that dress their cast per video use it, so every scene of a
    video shares one cast look and two different videos get different ones."""
    import hashlib
    text = "|".join(str(s.get("summary") or s.get("main_action") or s.get("scene_id") or "")
                    for s in sorted(scenes, key=lambda s: s.get("sequence", 0)))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def cast_wear_of(scenes: list[dict]) -> dict[str, str]:
    """What each character wears for the whole video, from the first scene whose storyboard says so: one outfit
    per person, so a man the voice calls "the one in the yellow raincoat" wears it in every scene."""
    out: dict[str, str] = {}
    for s in sorted(scenes, key=lambda s: s.get("sequence", 0)):
        for c in s.get("characters", []) or []:
            w, cid = str(c.get("wears") or "").strip(), str(c.get("character_id") or "")
            if w and cid and cid not in out:
                out[cid] = w[:80]
    return out


def build_timeline(scenes: list[dict], segments: dict[str, dict], fmt_spec=None) -> Timeline:
    """segments: id -> {"duration": measured or None, "estimated_duration": float, "lead_pad": s, "gap_after": s}."""
    out: list[dict] = []
    placements: list[Placement] = []
    warnings: list[str] = []
    t = 0.0
    seed = cast_seed_of(scenes)
    wear = cast_wear_of(scenes)
    for i, sc0 in enumerate(sorted(scenes, key=lambda s: s["sequence"])):
        sc = copy.deepcopy(sc0)
        sc.setdefault("cast_seed", seed)
        if wear:
            sc.setdefault("cast_wear", wear)
        ids = sc.get("narration_segment_ids", [])
        local = FIRST_LEAD if i == 0 and ids else 0.0
        for k, sid in enumerate(ids):
            seg = segments.get(sid)
            if seg is None:
                warnings.append(f"{sc['scene_id']}: narration segment '{sid}' is missing")
                continue
            measured = seg.get("duration") is not None and seg.get("duration", 0) > 0
            d = float(seg["duration"] if measured else (seg.get("estimated_duration") or 2.0))
            local += float(seg.get("lead_pad", 0.0) or 0.0)
            placements.append(Placement(sid, sc["scene_id"], t + local, d, measured))
            local += d
            if k < len(ids) - 1:
                local += float(seg.get("gap_after", 0.25) if seg.get("gap_after") is not None else 0.25)
        if ids:
            need = max(MIN_SCENE, local + SCENE_TAIL)
            if not sc.get("duration_locked"):
                retime_scene(sc, round(need, 3))
            elif sc["duration"] + 1e-3 < local:
                warnings.append(f"{sc['scene_id']}: locked duration {sc['duration']}s is shorter than its narration ({local:.2f}s)")
        sc["_start"] = round(t, 3)
        t += float(sc["duration"])
        out.append(sc)
    tl = Timeline(out, placements, round(t, 3), warnings)
    if fmt_spec is not None:
        if t < fmt_spec.default_min_s - 0.5:
            warnings.append(f"Total {t:.1f}s is below the {fmt_spec.default_min_s}s target for this format")
        if t > fmt_spec.default_max_s + 0.5:
            warnings.append(f"Total {t:.1f}s is above the {fmt_spec.default_max_s}s target for this format")
    return tl
