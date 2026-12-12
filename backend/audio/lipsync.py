"""Lip sync: the mouth shape for every moment of the narration, from the words and the voice track.

Mouth shapes are the classic animation set (also used by Rhubarb Lip Sync):
  A  lips pressed (M, B, P)          B  slightly open, teeth (K, S, T, EE, most consonants)
  C  open (EH, AE, AH)               D  wide open (AA)
  E  slightly rounded (AO, ER)       F  puckered, small round (OO, OW, W)
  G  upper teeth on the lower lip (F, V)
  H  open with the tongue up (L)     X  at rest (silence)

How it works, with no downloaded program: each word is turned into its mouth shapes by spelling rules, the voiced
stretches of the audio are found from its loudness, and the shapes are laid along the voiced time in proportion to
how long each sound takes. Pauses close the mouth; quiet moments never show a wide-open mouth. The result is cached
next to the audio file.
"""
from __future__ import annotations

import bisect
import hashlib
import json
import re
from pathlib import Path

import numpy as np

SHAPES = "ABCDEFGHX"
HOP = 0.01            # analysis step, seconds
MIN_SHAPE = 0.06      # shortest mouth shape kept on screen
MIN_PAUSE = 0.12      # an unvoiced gap at least this long closes the mouth
VERSION = 1

# spelling -> shape, longest match first
_RULES = [
    ("tion", "BCB"), ("ough", "F"), ("augh", "E"), ("eigh", "C"),
    ("ee", "B"), ("ea", "B"), ("ie", "B"), ("ey", "B"), ("oo", "F"), ("ou", "F"), ("ow", "F"), ("ew", "F"),
    ("oa", "E"), ("oi", "EB"), ("oy", "EB"), ("ai", "C"), ("ay", "C"), ("au", "E"), ("aw", "E"), ("ar", "D"),
    ("or", "E"), ("er", "E"), ("ir", "E"), ("ur", "E"), ("wh", "F"), ("qu", "BF"), ("th", "B"), ("sh", "B"),
    ("ch", "B"), ("ph", "G"), ("ck", "B"), ("ng", "B"), ("ll", "H"), ("mm", "A"), ("bb", "A"), ("pp", "A"),
    ("ff", "G"),
    ("a", "D"), ("e", "C"), ("i", "C"), ("o", "E"), ("u", "C"), ("y", "B"), ("w", "F"),
    ("m", "A"), ("b", "A"), ("p", "A"), ("f", "G"), ("v", "G"), ("l", "H"),
]
_VOWELISH = set("CDEF")
_WEIGHT = {"A": 0.8, "B": 0.7, "C": 1.2, "D": 1.4, "E": 1.2, "F": 1.2, "G": 0.8, "H": 0.8}
_NUM = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six", "7": "seven",
        "8": "eight", "9": "nine"}


def word_shapes(word: str) -> list[str]:
    w = re.sub(r"[^a-z]", "", "".join(_NUM.get(ch, ch) for ch in word.lower()))
    if w.endswith("e") and len(w) > 3 and w[-2] not in "aeiouy":  # silent final e ("make", "time")
        w = w[:-1]
    out: list[str] = []
    i = 0
    while i < len(w):
        for pat, sh in _RULES:
            if w.startswith(pat, i):
                out.extend(sh)
                i += len(pat)
                break
        else:  # any other consonant (t, d, s, z, k, g, n, r, c, x, h, j)
            out.append("B")
            i += 1
    merged: list[str] = []
    for s in out:
        if not merged or merged[-1] != s:
            merged.append(s)
    return merged


def text_shapes(text: str) -> list[str]:
    shapes: list[str] = []
    for word in re.findall(r"[A-Za-z0-9']+", re.sub(r"<[^>]+>", " ", text or "")):
        shapes.extend(word_shapes(word))
    return shapes


def _envelope(x: np.ndarray, sr: int) -> np.ndarray:
    hop = max(1, int(sr * HOP))
    n = len(x) // hop
    if n == 0:
        return np.zeros(0, dtype=np.float32)
    frames = x[: n * hop].astype(np.float32).reshape(n, hop)
    return np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12)


def _voiced(env: np.ndarray) -> np.ndarray:
    if not len(env):
        return np.zeros(0, dtype=bool)
    db = 20 * np.log10(env + 1e-9)
    thr = max(float(np.percentile(db, 95)) - 28.0, -50.0)
    on = db > thr
    # fill short gaps (between syllables) so a word is one voiced run
    gap = int(MIN_PAUSE / HOP)
    idx = np.flatnonzero(on)
    for a, b in zip(idx[:-1], idx[1:]):
        if 1 < b - a <= gap:
            on[a:b] = True
    return on


def cues_for(x: np.ndarray, sr: int, text: str) -> list[tuple[float, str]]:
    """[(time, shape)] for one narration clip, times from the clip's start; ends with X."""
    env = _envelope(x, sr)
    on = _voiced(env)
    shapes = text_shapes(text)
    if not on.any():
        return [(0.0, "X")]
    if not shapes:  # no words (should not happen): open and close with the loudness
        shapes = ["C", "B"] * max(1, int(on.sum() * HOP / 0.25))
    # voiced time, as one continuous "speech clock"
    vidx = np.flatnonzero(on)
    weights = np.array([_WEIGHT.get(s, 1.0) for s in shapes])
    pos = np.concatenate([[0.0], np.cumsum(weights)]) / weights.sum() * len(vidx)
    peak = float(np.percentile(env[on], 90)) or 1.0
    cues: list[tuple[float, str]] = [(0.0, "X")]
    for k, s in enumerate(shapes):
        j = min(len(vidx) - 1, int(pos[k]))
        t = float(vidx[j]) * HOP
        mid = vidx[min(len(vidx) - 1, int((pos[k] + pos[k + 1]) / 2))]
        if s == "D" and env[mid] < 0.45 * peak:  # quiet: never a wide-open mouth
            s = "C"
        cues.append((t, s))
    # pauses close the mouth: every voiced run ends with X
    edges = np.flatnonzero(np.diff(on.astype(np.int8)) == -1)
    for e in edges:
        cues.append(((e + 1) * HOP, "X"))
    cues.append((len(on) * HOP, "X"))
    cues.sort(key=lambda c: c[0])
    # inside a pause nothing but X; drop shapes that start in unvoiced time
    out: list[tuple[float, str]] = []
    for t, s in cues:
        i = min(len(on) - 1, int(t / HOP))
        if s != "X" and not on[i]:
            continue
        if out and t - out[-1][0] < MIN_SHAPE and s != "X":
            continue  # too short to read
        if out and out[-1][1] == s:
            continue
        out.append((round(t, 3), s))
    return out


def clip_cues(path: str | Path, text: str, cache_dir: Path | None = None) -> list[tuple[float, str]]:
    from . import audio_io
    p = Path(path)
    key = hashlib.sha256(f"{VERSION}|{p.stat().st_size}|{p.stat().st_mtime_ns}|{text}".encode()).hexdigest()[:20]
    cache = (cache_dir or p.parent) / f".lipsync_{p.stem}_{key}.json"
    if cache.exists():
        try:
            return [(float(t), str(s)) for t, s in json.loads(cache.read_text(encoding="utf-8"))]
        except Exception:  # noqa: BLE001 - rebuild a damaged cache
            pass
    x = audio_io.load_any(p)
    if x.ndim > 1:
        x = x.mean(axis=1)
    cues = cues_for(x, audio_io.SR, text)
    try:
        cache.write_text(json.dumps(cues), encoding="utf-8")
    except OSError:
        pass
    return cues


class MouthTrack:
    """Episode-wide mouth shapes: shape_at(t) for any episode time (X when nobody is speaking)."""

    def __init__(self, cues: list[tuple[float, str]]):
        cues = sorted(cues, key=lambda c: c[0])
        self.times = [t for t, _ in cues]
        self.shapes = [s for _, s in cues]

    def shape_at(self, t: float) -> str:
        i = bisect.bisect_right(self.times, t) - 1
        return self.shapes[i] if i >= 0 else "X"

    def __call__(self, t: float) -> str:
        return self.shape_at(t)


def episode_track(narration: list[dict], texts: dict[str, str], cache_dir: Path | None = None) -> MouthTrack:
    """narration: the audio plan's clips ({path, start, segment_id}); texts: segment id -> spoken text."""
    cues: list[tuple[float, str]] = []
    for clip in narration:
        if clip.get("muted"):
            continue
        try:
            part = clip_cues(clip["path"], texts.get(clip.get("segment_id", ""), ""), cache_dir)
        except Exception:  # noqa: BLE001 - a clip that cannot be read keeps its mouth at rest
            continue
        start = float(clip.get("start", 0.0))
        cues.extend((start + t, s) for t, s in part)
    return MouthTrack(cues)
