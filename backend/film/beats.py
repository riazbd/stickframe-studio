"""Narration -> placed clips, word timings and beats.

A beat is a stretch of narration that one shot carries: a sentence, or a clause of a long sentence. Its times come from
the narration audio itself (silences and speech found by captions.engine.word_timings), so cuts land on the words.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..audio import audio_io
from ..captions.engine import Word, measured_timings, word_timings

LEAD_IN = 0.35       # silence before the first word
GAP = 0.32           # between narration clips
TAIL = 1.2           # after the last word
MIN_BEAT = 1.2
MAX_BEAT = 4.0


@dataclass
class Beat:
    id: str
    segment_id: str
    text: str
    start: float
    end: float
    words: list[Word] = field(default_factory=list)

    @property
    def dur(self) -> float:
        return self.end - self.start

    def to_dict(self) -> dict:
        d = asdict(self)
        d["words"] = [asdict(w) for w in self.words]
        return d


def place_clips(segments: list[dict]) -> tuple[list[dict], float]:
    """segments: [{id, text, path, duration?}] in order -> ([{segment_id, path, start, duration, text}], film end)."""
    t = LEAD_IN
    clips = []
    for s in segments:
        p = Path(s["path"])
        x = audio_io.load_any(p)
        if x.ndim > 1:
            x = x.mean(axis=1)
        d = len(x) / audio_io.SR
        clips.append({"segment_id": s["id"], "path": str(p), "start": round(t, 3), "duration": round(d, 3),
                      "text": s["text"], "_audio": x})
        t += d + GAP
    end = (clips[-1]["start"] + clips[-1]["duration"] + TAIL) if clips else 0.0
    return clips, round(end, 3)


def words_for(clips: list[dict]) -> list[Word]:
    out: list[Word] = []
    for c in clips:
        # Phase B: the words' measured times when the clip has them, so cuts land on the spoken word
        ws = measured_timings(c["text"], c.get("path"), c["duration"], c["start"])
        timing = "measured"
        if not ws:
            ws, timing = word_timings(c["text"], c["duration"], c.get("_audio"), offset=c["start"])
        for w in ws:
            w.segment_id = c["segment_id"]  # type: ignore[attr-defined]
            w.timing = timing  # type: ignore[attr-defined]   # Phase C: the film timeline records where each time came from
        out.extend(ws)
    return out


_END = re.compile(r"[.!?;:]['\"]?$")
_SOFT = re.compile(r",['\"]?$")


def make_beats(clips: list[dict], words: list[Word]) -> list[Beat]:
    """Split each clip's words at sentence ends; split a beat longer than MAX_BEAT at a comma (or in the middle);
    merge a beat shorter than MIN_BEAT into its neighbour in the same clip."""
    beats: list[Beat] = []
    for c in clips:
        ws = [w for w in words if getattr(w, "segment_id", None) == c["segment_id"]]
        groups: list[list[Word]] = []
        cur: list[Word] = []
        for w in ws:
            cur.append(w)
            if _END.search(w.text):
                groups.append(cur)
                cur = []
        if cur:
            groups.append(cur)
        # split long groups
        split: list[list[Word]] = []
        for g in groups:
            stack = [g]
            while stack:
                x = stack.pop(0)
                if x[-1].end - x[0].start <= MAX_BEAT or len(x) < 4:
                    split.append(x)
                    continue
                mid = len(x) // 2
                commas = [i for i, w in enumerate(x[:-1]) if _SOFT.search(w.text)]
                cut = min(commas, key=lambda i: abs(i + 1 - mid)) + 1 if commas else mid
                stack[:0] = [x[:cut], x[cut:]]
        # merge short groups (forward, then the last one backward)
        merged: list[list[Word]] = []
        for g in split:
            if merged and (merged[-1][-1].end - merged[-1][0].start < MIN_BEAT):
                merged[-1] = merged[-1] + g
            else:
                merged.append(g)
        if len(merged) > 1 and merged[-1][-1].end - merged[-1][0].start < MIN_BEAT:
            last = merged.pop()
            merged[-1] = merged[-1] + last
        for g in merged:
            beats.append(Beat(id=f"b{len(beats) + 1:02d}", segment_id=c["segment_id"],
                              text=" ".join(w.text for w in g), start=g[0].start, end=g[-1].end, words=g))
    return beats


def shot_bounds(beats: list[Beat], beat_ids_per_shot: list[list[str]], film_end: float) -> list[tuple[float, float]]:
    """Each shot runs from a little before its first word to a little before the next shot's first word, so the cut
    comes just ahead of the words it belongs to (a picture arrives with its words, not after them)."""
    by = {b.id: b for b in beats}
    starts = [max(0.0, by[ids[0]].start - 0.12) for ids in beat_ids_per_shot]
    starts[0] = 0.0
    bounds = []
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else film_end
        bounds.append((round(s, 3), round(e, 3)))
    return bounds
