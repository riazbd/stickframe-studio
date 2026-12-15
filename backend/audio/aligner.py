"""Measured word times: CTC forced alignment of narration audio to the words it should say, on the CPU, for free.

Phase B (owner 2026-12-15, "Implement accurate measured word-level timestamps for captions and scene
synchronization"). The old caption timing spreads words over the speech by syllable count; this module measures
where each word is actually spoken.

  * Model: facebook/wav2vec2-base-960h (Apache-2.0, English, 16 kHz, characters A-Z and '), the int8 ONNX export
    published by onnx-community. Pinned by repository revision and SHA-256; scripts/get_aligner.py fetches it and
    refuses a file whose hash differs. About 95 MB, runs in onnxruntime (already installed with kokoro-onnx).
  * Method: the model gives, every 20 ms, the probability of each character or of "nothing new" (the CTC blank).
    A Viterbi pass finds the single most likely path that spells the known words in order, so each word gets the
    frames it is heard in. This is alignment, not recognition: it says where the given words are, and a low score
    says a word may not be there at all (speech_check uses that alongside a transcription).
  * Accuracy limits: a 20 ms frame; CTC places a character on its most typical frame, so onsets are good and word
    ends tend to come a little early. Measured against known boundaries in tests/bench, not assumed.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from functools import lru_cache
from math import gcd
from pathlib import Path

import numpy as np

from ..core.paths import ROOT

REPO = "onnx-community/wav2vec2-base-960h-ONNX"
REVISION = "729c1a6730fb549c20a1c73a3d3f96f11020225e"
BASE_MODEL = "facebook/wav2vec2-base-960h"
# local name -> (path in the repository at REVISION, sha256, bytes)
FILES = {
    "model_int8.onnx": ("onnx/model_int8.onnx",
                        "2aa77535eea4282df0374ff011c330e7abd84010f5d0cc079e5ed6c8ede2b6c5", 95212776),
    "vocab.json": ("vocab.json", "4178db26b3c7570f6a47f14ac6a1c7b32950b8c2800fb097287e53776934f1c5", 358),
}
URL = f"https://huggingface.co/{REPO}/resolve/{REVISION}/"
# models/ is read-only on the development box, so the location can be moved with an environment variable.
MODEL_DIR = Path(os.environ.get("STICKFRAME_ALIGNER_DIR") or (ROOT / "models" / "aligner"))

SR = 16000
BLANK = 0            # "<pad>" is the CTC blank in this vocabulary
SEP = "|"            # word delimiter
WINDOW_S = 20.0      # the model's attention grows with the square of the length: long audio goes in windows
OVERLAP_S = 1.0


class AlignerUnavailable(RuntimeError):
    pass


def available() -> bool:
    return all((MODEL_DIR / n).is_file() for n in FILES)


@lru_cache(maxsize=1)
def vocab() -> dict[str, int]:
    return json.loads((MODEL_DIR / "vocab.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _session():
    if not available():
        raise AlignerUnavailable(f"aligner model files are missing in {MODEL_DIR}; run scripts/get_aligner.py")
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = max(1, min(4, os.cpu_count() or 1))
    return ort.InferenceSession(str(MODEL_DIR / "model_int8.onnx"), opts, providers=["CPUExecutionProvider"])


# ---------------------------------------------------------------------------------------------- resampling
def resample(x: np.ndarray, sr_in: int, sr_out: int = SR) -> np.ndarray:
    """Rational resampling with a windowed-sinc low-pass. Used only to go DOWN to the model's 16 kHz (48 or 24 kHz
    narration in); going up adds no information and is never used to claim better quality."""
    x = np.asarray(x, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if sr_in == sr_out or len(x) == 0:
        return x.astype(np.float32)
    g = gcd(int(sr_in), int(sr_out))
    up, down = int(sr_out) // g, int(sr_in) // g
    cutoff = 0.5 / max(up, down) * 0.92           # fraction of the upsampled rate
    half = 24 * max(up, down)
    n = np.arange(-half, half + 1)
    h = (2 * cutoff * np.sinc(2 * cutoff * n) * np.kaiser(len(n), 8.0)).astype(np.float64)
    h *= up / h.sum()
    if up > 1:
        y = np.zeros(len(x) * up, dtype=np.float64)
        y[::up] = x
    else:
        y = x.astype(np.float64)
    y = np.convolve(y, h, mode="same")[::down]
    return y.astype(np.float32)


# ---------------------------------------------------------------------------------------------- emissions
def emissions(x16: np.ndarray) -> tuple[np.ndarray, float]:
    """16 kHz mono -> (log-probabilities [frames, 32], seconds per frame)."""
    x16 = np.asarray(x16, dtype=np.float32)
    if len(x16) < SR // 10:
        x16 = np.pad(x16, (0, SR // 10 - len(x16)))
    sess = _session()
    name = sess.get_inputs()[0].name
    win, hop = int(WINDOW_S * SR), int((WINDOW_S - OVERLAP_S) * SR)

    def run(seg: np.ndarray) -> np.ndarray:
        seg = (seg - seg.mean()) / np.sqrt(seg.var() + 1e-7)
        logits = sess.run(None, {name: seg[None, :].astype(np.float32)})[0][0]
        return log_softmax(logits)

    if len(x16) <= win:
        e = run(x16)
        return e, len(x16) / SR / len(e)
    parts, starts = [], list(range(0, max(1, len(x16) - int(OVERLAP_S * SR)), hop))
    fps = None
    for k, s0 in enumerate(starts):
        e = run(x16[s0:s0 + win])
        fps = fps or (min(win, len(x16) - s0) / SR / len(e))
        keep_from = 0 if k == 0 else int(round(OVERLAP_S / 2 / fps))
        keep_to = len(e) if k == len(starts) - 1 else int(round((WINDOW_S - OVERLAP_S / 2) / fps))
        parts.append(e[keep_from:keep_to])
    return np.concatenate(parts), float(fps)


def log_softmax(z: np.ndarray) -> np.ndarray:
    z = z - z.max(axis=-1, keepdims=True)
    return z - np.log(np.exp(z).sum(axis=-1, keepdims=True))


def greedy_text(em: np.ndarray) -> str:
    """Plain CTC reading of the emissions (no language model): a second, local opinion on what was said."""
    inv = {i: c for c, i in vocab().items()}
    ids = em.argmax(axis=1)
    out, prev = [], -1
    for i in ids:
        if i != prev and i != BLANK:
            out.append(inv.get(int(i), ""))
        prev = i
    s = "".join(c for c in out if len(c) == 1)
    return " ".join(s.replace(SEP, " ").lower().split())


# ---------------------------------------------------------------------------------------------- alignment
@dataclass
class Aligned:
    token: str        # normalized word (lower case)
    start: float      # seconds
    end: float
    score: float      # mean probability of its characters on their frames (0..1)


def _ids(token: str, voc: dict[str, int]) -> list[int]:
    return [voc[c] for c in token.upper() if c in voc and c != SEP]


def viterbi(em: np.ndarray, labels: list[int]) -> np.ndarray | None:
    """Most likely CTC path that spells `labels`. Returns, for every frame, the index into `labels` it emits, or -1
    for a blank frame. None when the audio is too short to hold the labels."""
    T, L = len(em), len(labels)
    if L == 0:
        return np.full(T, -1)
    S = 2 * L + 1
    lab = np.full(S, BLANK, dtype=np.int64)
    lab[1::2] = labels
    # a skip from one character to the next past the blank between them is allowed unless they are the same
    skip = np.zeros(S, dtype=bool)
    skip[3::2] = lab[3::2] != lab[1:-2:2]
    need = L + int(np.sum(~skip[3::2]))
    if T < need:
        return None
    NEG = -1e30
    dp = np.full(S, NEG)
    dp[0] = em[0, BLANK]
    dp[1] = em[0, lab[1]]
    back = np.zeros((T, S), dtype=np.int8)
    for t in range(1, T):
        stay = dp
        prev1 = np.concatenate(([NEG], dp[:-1]))
        prev2 = np.where(skip, np.concatenate(([NEG, NEG], dp[:-2])), NEG)
        cand = np.stack([stay, prev1, prev2])
        arg = cand.argmax(axis=0)
        dp = cand[arg, np.arange(S)] + em[t, lab]
        back[t] = arg
    s = S - 1 if dp[S - 1] >= dp[S - 2] else S - 2
    if dp[s] <= NEG / 2:
        return None
    path = np.empty(T, dtype=np.int64)
    for t in range(T - 1, -1, -1):
        path[t] = s
        s -= int(back[t, s])
    return np.where(path % 2 == 1, (path - 1) // 2, -1)


def align_tokens(em: np.ndarray, frame_s: float, tokens: list[str], offset: float = 0.0) -> list[Aligned] | None:
    """Times for each normalized word in `tokens` (lower-case words). A word with no letters the model knows gets
    zero length at the previous word's end."""
    voc = vocab()
    labels: list[int] = []
    owner: list[int] = []          # label index -> token index (-1 for the delimiter)
    for k, tok in enumerate(tokens):
        ids = _ids(tok, voc)
        if not ids:
            continue
        if labels:
            labels.append(voc[SEP])
            owner.append(-1)
        labels.extend(ids)
        owner.extend([k] * len(ids))
    path = viterbi(em, labels)
    if path is None:
        return None
    first: dict[int, int] = {}
    last: dict[int, int] = {}
    probs: dict[int, list[float]] = {}
    for t, li in enumerate(path):
        if li < 0:
            continue
        k = owner[li]
        if k < 0:
            continue
        first.setdefault(k, t)
        last[k] = t
        probs.setdefault(k, []).append(float(np.exp(em[t, labels[li]])))
    out: list[Aligned] = []
    prev_end = offset
    for k, tok in enumerate(tokens):
        if k in first:
            s = offset + first[k] * frame_s
            e = offset + (last[k] + 1) * frame_s
            out.append(Aligned(tok, round(s, 3), round(e, 3), round(float(np.mean(probs[k])), 3)))
            prev_end = e
        else:
            out.append(Aligned(tok, round(prev_end, 3), round(prev_end, 3), 0.0))
    return out


def align_audio(x: np.ndarray, sr: int, tokens: list[str]) -> tuple[list[Aligned] | None, str]:
    """Audio at any rate -> (aligned words or None, plain local reading of the audio)."""
    em, fs = emissions(resample(x, sr, SR))
    return align_tokens(em, fs, tokens), greedy_text(em)


def refine_edges(words: list[Aligned], x: np.ndarray, sr: int, thresh_db: float = -45.0,
                 max_back: float = 0.25, max_fwd: float = 0.6, lead: float = 0.04) -> list[Aligned]:
    """CTC puts a character on its most typical 20 ms frame, so a measured start is a little late and an end clearly
    early. Between two words: when there is silence between them, the first ends where the sound stops and the next
    starts where it comes back; in continuous speech they meet `lead` seconds before the next word's measured start
    (about how late CTC starts were against known edges). The first word's start moves back, and the last word's end
    forward, across sound until silence."""
    x = np.asarray(x, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    hop = max(1, int(sr * 0.01))
    m = len(x) // hop
    spoken = [k for k, w in enumerate(words) if w.end > w.start]
    if m == 0 or not spoken:
        return words
    env = 20 * np.log10(np.sqrt(np.mean(x[:m * hop].reshape(m, hop).astype(np.float64) ** 2, axis=1)) + 1e-9)
    loud = env >= thresh_db
    st = {k: words[k].start for k in spoken}
    en = {k: words[k].end for k in spoken}
    first, last = spoken[0], spoken[-1]
    f = min(int(st[first] / 0.01), m)
    lo = max(0, int((st[first] - max_back) / 0.01))
    while f - 1 >= lo and loud[f - 1]:
        f -= 1
    st[first] = min(st[first], f * 0.01)
    g = int(np.ceil(en[last] / 0.01))
    hi = min(m, int((en[last] + max_fwd) / 0.01))
    while g < hi and loud[g]:
        g += 1
    en[last] = max(en[last], g * 0.01)
    for p, n in zip(spoken, spoken[1:]):
        a, b = int(np.ceil(words[p].end / 0.01)), int(words[n].start / 0.01)
        quiet = [i for i in range(a, min(b, m)) if not loud[i]]
        if quiet:
            en[p], st[n] = quiet[0] * 0.01, (quiet[-1] + 1) * 0.01
        else:
            meet = max(words[p].end, words[n].start - lead)
            en[p], st[n] = meet, meet
    out = list(words)
    for k in spoken:
        out[k] = Aligned(words[k].token, round(st[k], 3), round(max(en[k], st[k] + 0.02), 3), words[k].score)
    return out
