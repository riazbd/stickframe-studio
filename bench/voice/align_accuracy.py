"""Phase B benchmark: how accurate are word times, measured (CTC aligner) versus the old estimate?

Ground truth comes from the audio itself where it is unambiguous: the clip's first sound and last sound, and the
edges of every pause of at least 0.18 s inside a clip (energy drops under -45 dBFS). The word that ends before a
pause should end where the sound stops; the word after it should start where the sound comes back.
Run on the development box:  PYTHONPATH=/src python bench/voice/align_accuracy.py <clips.json> <out.json>
clips.json: [{"id", "text", "path"}]. Reads the clips only; writes only <out.json>.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from backend.audio import aligner, audio_io, textnorm
from backend.captions.engine import word_timings

THRESH_DB = -45.0
MIN_PAUSE = 0.18


def edges(x: np.ndarray, sr: int) -> tuple[float, float, list[tuple[float, float]]]:
    a, b = audio_io.speech_bounds(x, sr, THRESH_DB)
    sil = [(s0, s1) for s0, s1 in audio_io.find_silences(x, sr, THRESH_DB, MIN_PAUSE, 0.01) if s0 > a + 0.05 and s1 < b - 0.05]
    return a, b, sil


def display_times(text: str, toks: list[aligner.Aligned]) -> list[tuple[float, float]]:
    _, owner = textnorm.normalize(text)
    out, prev = [], 0.0
    for i, _w in enumerate(textnorm.display_words(text)):
        ks = [k for k, o in enumerate(owner) if o == i]
        if ks:
            s, e = min(toks[k].start for k in ks), max(toks[k].end for k in ks)
        else:
            s = e = prev
        out.append((s, e))
        prev = e
    return out


def errors(times: list[tuple[float, float]], a: float, b: float, sil: list[tuple[float, float]]) -> dict:
    """Signed errors in seconds at each known boundary."""
    spoken = [(s, e) for s, e in times if e > s]
    res = {"first_start": spoken[0][0] - a, "last_end": spoken[-1][1] - b, "pause_end_of_word": [], "pause_start_of_word": []}
    mids = [(s + e) / 2 for s, e in spoken]
    for s0, s1 in sil:
        before = [k for k, m in enumerate(mids) if m < (s0 + s1) / 2]
        if not before or before[-1] + 1 >= len(spoken):
            continue
        k = before[-1]
        res["pause_end_of_word"].append(spoken[k][1] - s0)
        res["pause_start_of_word"].append(spoken[k + 1][0] - s1)
    return res


def summary(vals: list[float]) -> dict:
    v = np.abs(np.array(vals))
    if not len(v):
        return {}
    return {"n": int(len(v)), "median_ms": round(float(np.median(v)) * 1000), "p90_ms": round(float(np.percentile(v, 90)) * 1000),
            "max_ms": round(float(v.max()) * 1000), "within_50ms": round(float(np.mean(v <= 0.05)), 3),
            "within_100ms": round(float(np.mean(v <= 0.10)), 3),
            "mean_signed_ms": round(float(np.mean(np.array(vals))) * 1000)}


def main(src: str, dst: str) -> None:
    clips = json.loads(Path(src).read_text())
    per = []
    agg = {m: {"starts": [], "ends": []} for m in ("measured", "estimate")}
    word_diff = []
    for c in clips:
        x = audio_io.load_any(Path(c["path"]), audio_io.SR)
        sr = audio_io.SR
        a, b, sil = edges(x, sr)
        toks, _ = textnorm.normalize(c["text"])
        al, greedy = aligner.align_audio(x, sr, toks)
        meas = display_times(c["text"], al)
        est_words, mode = word_timings(c["text"], len(x) / sr, x, 0.0)
        est = [(w.start, w.end) for w in est_words]
        row = {"id": c["id"], "duration": round(len(x) / sr, 3), "pauses": len(sil), "estimate_mode": mode}
        for name, times in (("measured", meas), ("estimate", est)):
            e = errors(times, a, b, sil)
            row[name] = {k: (round(v, 3) if isinstance(v, float) else [round(z, 3) for z in v]) for k, v in e.items()}
            agg[name]["starts"] += [e["first_start"]] + e["pause_start_of_word"]
            agg[name]["ends"] += [e["last_end"]] + e["pause_end_of_word"]
        word_diff += [abs(m[0] - s[0]) for m, s in zip(meas, est) if m[1] > m[0]]
        row["words"] = [{"w": w, "measured": [round(m[0], 3), round(m[1], 3)], "estimate": [round(s[0], 3), round(s[1], 3)]}
                        for w, m, s in zip(textnorm.display_words(c["text"]), meas, est)]
        per.append(row)
        print(c["id"], "pauses", len(sil), "measured first", row["measured"]["first_start"], "estimate first", row["estimate"]["first_start"], flush=True)
    out = {"method": __doc__.strip().splitlines()[2:5],
           "aligner": {"repo": aligner.REPO, "revision": aligner.REVISION},
           "word_starts": {m: summary(agg[m]["starts"]) for m in agg},
           "word_ends": {m: summary(agg[m]["ends"]) for m in agg},
           "estimate_vs_measured_start": summary(word_diff), "clips": per}
    Path(dst).write_text(json.dumps(out, indent=1))
    print(json.dumps({k: out[k] for k in ("word_starts", "word_ends", "estimate_vs_measured_start")}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
