"""Caption engine: word timing, phrase grouping, SRT/VTT export and burned-in rendering.

Word timing uses the measured narration audio when available: detected silences are skipped
and words are distributed over the remaining speech time by syllable weight (with pause
weight for punctuation). Without audio it falls back to the segment's estimated duration and
says so in the cue's `timing` field.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

from ..audio import audio_io
from ..audio.narration import strip_tags, syllables
from ..rendering.canvas import rgb
from ..rendering.text import get_font, missing_glyphs, paste_scaled, render_text_block, wrap_balanced

PUNCT_W = {",": 0.9, ";": 1.1, ":": 1.1, ".": 1.6, "!": 1.6, "?": 1.7}


@dataclass
class Word:
    text: str
    start: float
    end: float


@dataclass
class Cue:
    start: float
    end: float
    text: str
    words: list[Word] = field(default_factory=list)
    segment_id: str | None = None
    timing: str = "audio"  # measured | audio | estimate | manual

    def to_dict(self) -> dict:
        d = asdict(self)
        d["start"], d["end"] = round(self.start, 3), round(self.end, 3)
        return d


def measured_timings(text: str, path: str | Path | None, duration: float, offset: float = 0.0) -> list[Word] | None:
    """Word times measured in this exact clip by the speech check (Phase B), or None when there is no valid
    measurement for this audio and these words. Times past the placed duration are clipped to it."""
    from ..audio import speech_check
    try:
        got = speech_check.measured_words(text, Path(path) if path else None, offset)
    except Exception:  # noqa: BLE001 - a damaged sidecar falls back to the estimate, which is labelled as such
        return None
    if not got:
        return None
    end = offset + duration
    out = [Word(w, min(s, end), min(e, end)) for w, s, e in got]
    return out if out and out[0].start < end else None


def word_timings(text: str, duration: float, audio: np.ndarray | None = None, offset: float = 0.0) -> tuple[list[Word], str]:
    """Estimated word times: syllable weights spread over the detected speech ("audio") or the duration
    ("estimate"). Measured times (measured_timings) are used instead wherever a clip has them."""
    words = strip_tags(text).split()
    if not words or duration <= 0:
        return [], "estimate"
    weights = []
    for w in words:
        weights.append(max(1, syllables(w)) + 0.35)
    pause_after = [PUNCT_W.get(w[-1], 0.0) for w in words]
    # speech intervals (seconds within the segment)
    speech: list[tuple[float, float]]
    mode = "estimate"
    if audio is not None and len(audio) > 0:
        mode = "audio"
        sil = audio_io.find_silences(audio, audio_io.SR, -40.0, 0.16, 0.01)
        a, b = audio_io.speech_bounds(audio, audio_io.SR, -42.0)
        speech, cur = [], a
        for s0, s1 in sil:
            if s1 <= a or s0 >= b:
                continue
            if s0 > cur:
                speech.append((cur, s0))
            cur = max(cur, s1)
        if b > cur:
            speech.append((cur, b))
        if not speech:
            speech = [(0.0, duration)]
            mode = "estimate"
        # pauses are carried by real silences here
        pause_after = [0.0] * len(words)
    else:
        speech = [(0.0, duration)]
    total_speech = sum(e - s for s, e in speech)
    total_w = sum(weights) + sum(pause_after)

    def warp(u: float) -> float:
        """speech-time fraction -> real segment time (skipping silences)."""
        target = u * total_speech
        acc = 0.0
        for s, e in speech:
            if acc + (e - s) >= target:
                return s + (target - acc)
            acc += e - s
        return speech[-1][1]

    out = []
    cum = 0.0
    for w, wt, pa in zip(words, weights, pause_after):
        s = warp(cum / total_w)
        cum += wt
        e = warp(cum / total_w)
        cum += pa
        out.append(Word(w, round(offset + s, 3), round(offset + max(e, s + 0.06), 3)))
    return out, mode


# A cue never ends on one of these: "streetlight slicing across the" / "pillow seam" reads as a broken line.
_LEANS_FORWARD = {"a", "an", "the", "my", "your", "his", "her", "its", "our", "their", "this", "that", "these", "those",
                  "of", "to", "in", "on", "at", "by", "for", "from", "with", "into", "onto", "across", "over", "under",
                  "and", "but", "or", "nor", "so", "if", "than", "as", "is", "are", "was", "were", "be", "not", "no",
                  "very", "just", "i", "you", "we", "they", "he", "she", "it", "who", "which", "when", "where", "what",
                  "don't", "do", "does", "did", "can", "can't", "will", "won't", "would", "should", "could", "has", "have", "had",
                  "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "second", "third", "every", "each",
                  # inflation Short 2026-12-13: "is to think a single / ..." left the noun on the next card
                  "single", "little", "big", "small", "few", "such", "whole", "another", "same", "really", "never",
                  "always", "between", "against", "without"}
# A cue may well start on one of these: they open a new phrase ("across the pillow seam", "then inhales").
_OPENS_PHRASE = {"of", "to", "in", "on", "at", "by", "for", "from", "with", "into", "onto", "across", "over", "under", "through",
                 "behind", "like", "and", "but", "or", "so", "then", "when", "while", "until", "before", "after", "because",
                 "if", "where", "which", "who", "that", "as"}


def _clauses(words: list[Word]) -> list[list[Word]]:
    """Runs of words between hard stops: sentence ends or a pause in the voice (a comma is a preferred break)."""
    out: list[list[Word]] = []
    cur: list[Word] = []
    for w in words:
        if cur and w.start - cur[-1].end > 0.35:
            out.append(cur)
            cur = []
        cur.append(w)
        if w.text.rstrip("'\"")[-1:] in tuple(".!?;:"):   # "this.'" ends a sentence too
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def _split_clause(ws: list[Word], max_chars: int, max_words: int, max_dur: float) -> list[list[Word]]:
    """Fewest, most even cues, never ending a cue on a word that leans on the next one (judge 2026-12-12: "captions
    split awkwardly mid-sentence")."""
    n = len(ws)
    best = [0.0] + [float("inf")] * n
    back = [0] * (n + 1)
    for j in range(1, n + 1):
        for i in range(j - 1, -1, -1):
            part = ws[i:j]
            chars = len(" ".join(w.text for w in part))
            if (chars > max_chars or len(part) > max_words or part[-1].end - part[0].start > max_dur) and len(part) > 1:
                break
            cost = 10.0 + ((max_chars - chars) / max_chars) ** 2 * 4
            last = part[-1].text.lower().strip(",\"'")
            if j < n and last in _LEANS_FORWARD:
                cost += 9.0
            if j < n and part[-1].text.endswith(",") and len(part) >= 2:
                cost -= 4.0
            elif j < n:
                nxt = ws[j].text.lower().strip(",\"'")
                cost += -3.0 if nxt in _OPENS_PHRASE else (-1.5 if nxt.endswith("ing") else 2.0)
            if len(part) == 1 and n > 1:
                cost += 6.0
            if best[i] + cost < best[j]:
                best[j], back[j] = best[i] + cost, i
    parts, j = [], n
    while j > 0:
        parts.append(ws[back[j]:j])
        j = back[j]
    return parts[::-1]


def phrase_cues(words: list[Word], max_chars: int, max_words: int, segment_id: str | None = None, timing: str = "audio",
                min_dur: float = 0.7, max_dur: float = 3.4) -> list[Cue]:
    cues: list[Cue] = []
    for clause in _clauses(words):
        for part in _split_clause(clause, max_chars, max_words, max_dur):
            cues.append(Cue(part[0].start, part[-1].end, " ".join(w.text for w in part), list(part), segment_id, timing))
    # avoid one-word orphans by merging tiny trailing cues
    merged: list[Cue] = []
    for c in cues:
        if merged and len(c.words) == 1 and len(merged[-1].text) + len(c.text) + 1 <= max_chars and c.start - merged[-1].end < 0.3:
            m = merged[-1]
            merged[-1] = Cue(m.start, c.end, m.text + " " + c.text, m.words + c.words, m.segment_id, m.timing)
        else:
            merged.append(c)
    for c in merged:
        c.text = balance_quotes(c.text)
    # minimum on-screen time without overlapping the next cue
    for i, c in enumerate(merged):
        nxt = merged[i + 1].start if i + 1 < len(merged) else None
        end = max(c.end + 0.15, c.start + min_dur)
        if nxt is not None:
            end = min(end, nxt - 0.02)
        c.end = round(max(c.end, end), 3)
    return merged


_QUOTES = "'\""


def balance_quotes(text: str) -> str:
    """A quote that opens or closes in another cue leaves a lone mark on screen: 2026-12-14 Short "Cereal Aisle" showed
    "Really.' Walks off." and "you seem to know these.'". Quote marks at a word's edge are kept only in pairs within
    the cue; an apostrophe inside a word (don't, you're) is left alone."""
    toks = text.split(" ")
    opens: list[tuple[int, str]] = []
    pairs: set[tuple[int, str]] = set()
    for i, t in enumerate(toks):
        core = t.rstrip(".,!?;:")
        if t[:1] in _QUOTES and len(t) > 1:
            opens.append((i, t[0]))
        if len(core) > 1 and core[-1] in _QUOTES and not (core[-1] == "'" and core[-2:-1] == "s" and t[:1] != "'"
                                                          and not any(q == "'" for _, q in opens)):
            q = core[-1]
            for k in range(len(opens) - 1, -1, -1):
                if opens[k][1] == q and (opens[k][0] < i or (opens[k][0] == i and len(core) > 2)):
                    pairs.add(opens.pop(k))
                    pairs.add((i, "end"))
                    break
            else:
                pairs.add((i, "lone_end"))
    out = []
    for i, t in enumerate(toks):
        if t[:1] in _QUOTES and len(t) > 1 and (i, t[0]) not in pairs:
            t = t[1:]
        if (i, "lone_end") in pairs:
            core = t.rstrip(".,!?;:")
            t = core[:-1] + t[len(core):]
        out.append(t)
    return " ".join(out)


def limits_for(fmt: str) -> tuple[int, int]:
    return (30, 6) if fmt == "short" else (48, 9)


_PUNCT = str.maketrans({"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": ", ", "\u2015": ", ",
                        "\u2212": "-", "\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u200b": "", "\u2018": "'",
                        "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2026": "..."})


def plain_punctuation(text: str) -> str:
    """Model-written scripts carry typographic dashes/spaces that caption fonts may lack (QC fails on a missing glyph)."""
    # "it expands\u2014just like" became "expands-just" on screen: a long dash between words is a pause, a comma
    out = str(text or "").translate(_PUNCT)
    out = re.sub(r"(?<=\w)\s*--\s*(?=\w)", ", ", out)
    return re.sub(r" {2,}", " ", re.sub(r"\s+,", ",", re.sub(r",\s*,", ",", out)))


def build_captions(placements, segments: dict[str, dict], fmt: str, disabled_ranges: list[tuple[float, float]] | None = None) -> list[Cue]:
    """placements: timeline placements; segments: id -> {"text", "path"(processed WAV or None)}."""
    max_chars, max_words = limits_for(fmt)
    cues: list[Cue] = []
    for p in placements:
        seg = segments.get(p.segment_id) or {}
        text = plain_punctuation(seg.get("text", ""))
        measured = measured_timings(text, seg.get("path"), p.duration, p.start)
        if measured:
            cues.extend(phrase_cues(measured, max_chars, max_words, p.segment_id, "measured"))
            continue
        audio = None
        if seg.get("path") and Path(seg["path"]).exists():
            try:
                audio = audio_io.load_any(Path(seg["path"]))
            except Exception:  # noqa: BLE001 - fall back to estimated timing
                audio = None
        words, mode = word_timings(text, p.duration, audio, p.start)
        cues.extend(phrase_cues(words, max_chars, max_words, p.segment_id, mode))
    if disabled_ranges:
        cues = [c for c in cues if not any(a <= (c.start + c.end) / 2 < b for a, b in disabled_ranges)]
    return cues


def _ts(t: float, sep: str) -> str:
    t = max(0.0, t)
    h, rem = divmod(int(round(t * 1000)), 3600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def to_srt(cues: list[Cue]) -> str:
    return "\n".join(f"{i}\n{_ts(c.start, ',')} --> {_ts(c.end, ',')}\n{c.text}\n" for i, c in enumerate(cues, 1))


def to_vtt(cues: list[Cue]) -> str:
    return "WEBVTT\n\n" + "\n".join(f"{_ts(c.start, '.')} --> {_ts(c.end, '.')}\n{c.text}\n" for c in cues)


def parse_srt(text: str) -> list[Cue]:
    cues = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [ln for ln in block.strip().splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        tl = next((ln for ln in lines if "-->" in ln), None)
        if not tl:
            continue
        a, _, b = tl.partition("-->")

        def sec(s: str) -> float:
            s = s.strip().replace(",", ".")
            parts = s.split(":")
            return float(parts[0]) * 3600 + float(parts[1]) * 60 + float(parts[2])
        body = " ".join(lines[lines.index(tl) + 1:])
        cues.append(Cue(sec(a), sec(b), body, [], None, "manual"))
    return cues


def glyph_report(cues: list[Cue], font: str) -> list[str]:
    missing: set[str] = set()
    for c in cues:
        missing.update(missing_glyphs(font, c.text))
    return sorted(missing)


PLATE_PAD = (0.32, 0.12)   # the plate's margin around the words, as shares of the font size (across, down)
PLATE_RADIUS = 0.28


@lru_cache(maxsize=256)
def _cue_image(text: str, font: str, weight: int | None, px: int, fill: str, outline: str | None, outline_px: int,
               shadow: tuple[int, int] | None, shadow_rgba: tuple[int, int, int, int], max_w: int, blur: int,
               plate: tuple[int, int, int, int] | None = None) -> Image.Image:
    f = get_font(font, px, weight)
    lines = wrap_balanced(text, f, max_w, outline_px)[:3]
    im = render_text_block([(ln, f, rgb(fill) + (255,)) for ln in lines], align="center", stroke=outline_px,
                           stroke_color=rgb(outline) if outline else (0, 0, 0), shadow=shadow, shadow_color=shadow_rgba,
                           shadow_blur=blur, line_gap=max(2, px // 8))
    if not plate:
        return im
    # 2026-12-15: cream words with a thin outline vanished on light painted rooms ("voice shaking like a leaf" over a
    # window; "low-contrast, hard to read on mobile" on five Shorts). A plate behind them reads on any picture.
    px_x, px_y = int(px * PLATE_PAD[0]), int(px * PLATE_PAD[1])
    out = Image.new("RGBA", (im.width + 2 * px_x, im.height + 2 * px_y), (0, 0, 0, 0))
    from PIL import ImageDraw
    ImageDraw.Draw(out).rounded_rectangle((0, 0, out.width - 1, out.height - 1), radius=int(px * PLATE_RADIUS), fill=tuple(plate))
    out.alpha_composite(im, (px_x, px_y))
    return out


class CaptionDrawer:
    """Burns cues into frames using the style's caption grammar."""

    def __init__(self, cues: list[Cue], style, fmt: str, design_w: int, design_h: int, caption_style=None):
        self.cues = sorted(cues, key=lambda c: c.start)
        # the video's own caption look (rendering/treatment.py) when it has one, else the style's
        self.cs = caption_style or style.caption_style(fmt, design_w, design_h)
        self.style = style
        self.dw = design_w
        self._starts = [c.start for c in self.cues]

    def active(self, t: float) -> Cue | None:
        import bisect
        i = bisect.bisect_right(self._starts, t) - 1
        if 0 <= i < len(self.cues) and self.cues[i].start <= t < self.cues[i].end:
            return self.cues[i]
        return None

    def __call__(self, img: Image.Image, t: float, ctx) -> None:
        cue = self.active(t)
        if cue is None:
            return
        if self.style.draw_caption(img, cue.text, t, ctx):
            return
        s = img.width / self.dw
        cs = self.cs
        px = max(8, int(cs.size * s))
        sh = (int(round(cs.shadow[0] * s)), int(round(cs.shadow[1] * s))) if cs.shadow else None
        im = _cue_image(cue.text, cs.font, cs.weight, px, cs.fill, cs.outline, max(0, int(round(cs.outline_w * s))), sh,
                        tuple(cs.shadow_color), int(cs.max_width * s), int(round(cs.shadow_blur * s)),
                        tuple(cs.box_rgba) if cs.box and cs.box_rgba else None)
        fade_in = min(1.0, (t - cue.start) / 0.08)
        fade_out = min(1.0, (cue.end - t) / 0.08)
        paste_scaled(img, im, img.width / 2, cs.y * s, 1.0, max(0.0, min(fade_in, fade_out)), 1.0)
