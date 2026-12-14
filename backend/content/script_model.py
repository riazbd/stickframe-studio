"""Script document model and local (deterministic) narrative / originality checks."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..audio.narration import estimate_duration, strip_tags

CLICHES = [
    "in today's video", "smash that like", "you won't believe", "let's dive in", "without further ado", "stay tuned",
    "in this video", "make sure to subscribe", "ever wondered", "buckle up", "game changer", "mind-blowing",
    "a world where", "little did they know", "in a world", "and that's not all",
    "adhd is a superpower", "adhd superpower", "your superpower",
]


# Long videos run for many minutes (about 15 words a segment); 400 segments is well over an hour.
MAX_SEGMENTS = 400


class ScriptSegment(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(pattern=r"^seg_[0-9]{3}$")
    text: str = Field(min_length=1, max_length=1800)
    speaker: str = "narrator"
    delivery: str | None = Field(None, max_length=300)
    beat: Literal["hook", "setup", "build", "turn", "payoff", "cta"] = "build"
    visual: str | None = Field(None, max_length=400)

    @field_validator("text")
    @classmethod
    def _clean(cls, v: str) -> str:
        v = re.sub(r"\s+", " ", v).strip()
        if not v:
            raise ValueError("empty segment")
        return v


class ScriptDoc(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str = Field(min_length=3, max_length=120)
    hook: str = Field(min_length=3, max_length=300)
    segments: list[ScriptSegment] = Field(min_length=1, max_length=MAX_SEGMENTS)
    language: str = "en"

    @field_validator("segments")
    @classmethod
    def _ids(cls, v: list[ScriptSegment]) -> list[ScriptSegment]:
        ids = [s.id for s in v]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate segment ids")
        return v

    def full_text(self) -> str:
        return " ".join(strip_tags(s.text) for s in self.segments)

    def word_count(self) -> int:
        return len(self.full_text().split())

    def estimated_seconds(self) -> float:
        return round(sum(estimate_duration(s.text) + 0.25 for s in self.segments), 1)


def _ngrams(text: str, n: int = 5) -> set[tuple[str, ...]]:
    w = re.findall(r"[a-z0-9']+", text.lower())
    return {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}


def overlap_ratio(a: str, b: str, n: int = 5) -> float:
    A, B = _ngrams(a, n), _ngrams(b, n)
    if not A or not B:
        return 0.0
    return len(A & B) / min(len(A), len(B))


def check_script(doc: ScriptDoc, fmt: str, min_s: float, max_s: float, previous_texts: list[str] | None = None) -> dict:
    """Deterministic checks. Returns {passed, items:[{id, passed, level, detail}], metrics}."""
    items = []

    def add(cid, ok, detail, level="error"):
        items.append({"id": cid, "passed": bool(ok), "level": level if not ok else "info", "detail": detail})

    est = doc.estimated_seconds()
    add("duration", min_s * 0.85 <= est <= max_s * 1.1, f"Estimated {est:.0f}s for target {min_s:.0f}-{max_s:.0f}s",
        "warning")
    first = strip_tags(doc.segments[0].text)
    hook_words = len(first.split())
    add("hook_first", hook_words <= (22 if fmt == "short" else 35),
        f"First line has {hook_words} words (shorter hooks hold attention)", "warning")
    beats = [s.beat for s in doc.segments]
    add("has_payoff", "payoff" in beats or "turn" in beats, "Script marks a turn or payoff beat", "warning")
    long_segs = [s.id for s in doc.segments if len(strip_tags(s.text).split()) > (40 if fmt == "short" else 70)]
    add("segment_length", not long_segs, f"Segments too long for clean scene sync: {long_segs}" if long_segs else "Segment lengths OK",
        "warning")
    text_low = doc.full_text().lower()
    cl = [c for c in CLICHES if c in text_low]
    add("cliches", not cl, f"Generic phrases: {cl}" if cl else "No stock filler phrases", "warning")
    rep = _repetition(doc.full_text())
    add("repetition", rep < 0.12, f"Repeated 4-word phrases ratio {rep:.2f}", "warning")
    worst = 0.0
    for prev in previous_texts or []:
        worst = max(worst, overlap_ratio(doc.full_text(), prev))
    add("originality", worst < 0.25, f"Max 5-gram overlap with your earlier scripts: {worst:.0%}", "error")
    claims = re.findall(r"\b(\d{2,}%|studies show|scientists (?:say|found)|according to)\b", text_low)
    add("claims", not claims, "Factual-claim markers found - verify sources before publishing: " + ", ".join(sorted(set(claims)))
        if claims else "No unsourced statistic markers", "warning")
    passed = all(i["passed"] or i["level"] != "error" for i in items)
    return {"passed": passed, "items": items,
            "metrics": {"words": doc.word_count(), "estimated_seconds": est, "segments": len(doc.segments),
                        "max_overlap": round(worst, 3)}}


def _repetition(text: str) -> float:
    w = re.findall(r"[a-z0-9']+", text.lower())
    grams = [tuple(w[i:i + 4]) for i in range(len(w) - 3)]
    if not grams:
        return 0.0
    return 1 - len(set(grams)) / len(grams)
