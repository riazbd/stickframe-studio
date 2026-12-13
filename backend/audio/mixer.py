"""Multi-track mixer: narration, music, ambience and SFX buses with sidechain ducking,
fades, loudness normalization (EBU R128 measurement via FFmpeg) and a look-ahead peak limiter.

Mix plan (all times in seconds on the episode timeline):
{
  "duration": 42.0,
  "narration": [{"path": "...wav", "start": 0.4, "volume_db": 0.0}],
  "music": {"enabled": True, "profile": "light", "seed": "proj", "volume_db": -21, "duck_db": -9,
            "fade_in": 1.0, "fade_out": 2.0, "path": None, "muted": False},
  "ambience": [{"name": "amb_room_soft", "start": 0, "duration": 42, "volume_db": -40, "fade_in": 0.5, "fade_out": 0.5,
                "path": None, "duck": True}],
  "sfx": [{"sfx": "pop", "at": 3.2, "volume_db": -16, "path": None}],
  "target_lufs": -14.0, "true_peak_db": -1.0
}
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from ..core.logging_setup import get_logger
from . import audio_io, synth

log = get_logger("mixer")
SR = audio_io.SR


TP_MARGIN_DB = 1.2   # sample-peak limit below the true-peak ceiling: room for inter-sample and AAC overshoot

def _gain(db: float) -> float:
    return 10 ** (db / 20.0)


def _smooth_env(env: np.ndarray, win: float, attack: float, release: float) -> np.ndarray:
    """One-pole attack/release smoothing on a low-rate envelope (python loop over frames, cheap)."""
    a = math.exp(-win / max(attack, 1e-3))
    r = math.exp(-win / max(release, 1e-3))
    out = np.empty_like(env)
    y = 0.0
    for i, v in enumerate(env):
        c = a if v > y else r
        y = c * y + (1 - c) * v
        out[i] = y
    return out


def _hold_gaps(active: np.ndarray, frames: int) -> np.ndarray:
    """Fill silent runs shorter than `frames` that sit between two active runs: pauses between words and short breaths
    keep the duck down, so the music does not pump up and down inside a sentence."""
    out = active.copy()
    idx = np.flatnonzero(active > 0.5)
    if len(idx) < 2:
        return out
    gaps = np.diff(idx)
    for i in np.flatnonzero((gaps > 1) & (gaps <= frames + 1)):
        out[idx[i]:idx[i + 1]] = 1.0
    return out


def duck_curve(voice: np.ndarray, n: int, duck_db: float, win: float = 0.02, thresh_db: float = -38.0,
               attack: float = 0.08, release: float = 0.45, lead: float = 0.12, hold: float = 0.6) -> np.ndarray:
    """Per-sample gain (<= 1) that dips by duck_db while the voice is active (with a short pre-roll). Gaps shorter
    than `hold` seconds stay ducked; the music comes back up only in real pauses between lines."""
    if duck_db >= 0 or len(voice) == 0:
        return np.ones(n, dtype=np.float32)
    env = audio_io.rms_envelope(voice, SR, win)
    active = (20 * np.log10(np.maximum(env, 1e-9)) > thresh_db).astype(np.float32)
    active = _hold_gaps(active, int(hold / win))
    shift = int(lead / win)
    if shift:
        active = np.maximum(active, np.concatenate([active[shift:], np.zeros(shift, dtype=np.float32)]))
    sm = _smooth_env(active, win, attack, release)
    depth = 1 - _gain(duck_db)
    g_frames = 1 - depth * np.clip(sm, 0, 1)
    xs = (np.arange(len(g_frames)) + 0.5) * win * SR
    g = np.interp(np.arange(n), xs, g_frames, left=g_frames[0] if len(g_frames) else 1, right=1.0)
    return g.astype(np.float32)


def _fades(x: np.ndarray, fin: float, fout: float) -> np.ndarray:
    n = len(x)
    a, b = min(n, int(fin * SR)), min(n, int(fout * SR))
    if a > 1:
        x[:a] *= np.linspace(0, 1, a, dtype=np.float32) ** 2
    if b > 1:
        x[-b:] *= np.linspace(1, 0, b, dtype=np.float32) ** 2
    return x


def limiter(x: np.ndarray, ceiling_db: float = -1.0, lookahead: float = 0.005, release: float = 0.08) -> tuple[np.ndarray, float]:
    """Block look-ahead peak limiter. x: (n, ch). Returns (y, max gain reduction dB)."""
    thr = _gain(ceiling_db)
    blk = max(16, int(lookahead * SR))
    n = x.shape[0]
    m = (n + blk - 1) // blk
    pad = np.zeros((m * blk - n, x.shape[1]), dtype=x.dtype)
    xp = np.vstack([x, pad])
    pk = np.max(np.abs(xp).reshape(m, blk, -1), axis=(1, 2))
    need = np.minimum(1.0, thr / np.maximum(pk, 1e-9))
    need = np.minimum(need, np.concatenate([need[1:], [1.0]]))  # look ahead one block
    rel = math.exp(-blk / (release * SR))
    g = np.empty(m)
    y = 1.0
    for i, v in enumerate(need):
        y = v if v < y else rel * y + (1 - rel) * v
        g[i] = y
    gs = np.interp(np.arange(m * blk), (np.arange(m) + 0.5) * blk, g)[:n]
    gs = np.minimum(gs, np.repeat(need, blk)[:n])
    out = x * gs[:, None].astype(np.float32)
    return out, 20 * math.log10(max(float(gs.min()), 1e-9))


def _pseudo_stereo(x: np.ndarray, delay: float = 0.011) -> np.ndarray:
    d = int(delay * SR)
    r = np.concatenate([np.zeros(d, dtype=np.float32), x[:-d]]) if d and len(x) > d else x
    return np.stack([x * 0.98 + r * 0.02, r * 0.98 + x * 0.02], axis=1)


# The owner, 2026-12-11: background music "not too loud and not too low". Measured while the narrator speaks, the
# voice sits this far above the music and ambience together. Under the lower bound words get lost; above the upper
# one the music is gone. The bed is moved into the window before the mix is mastered, not only reported after.
VOICE_OVER_BED = (15.0, 22.0)
BED_MOVE_MAX = 12.0  # dB the bed may be moved either way


def balance_bed(voice: np.ndarray, mus: np.ndarray, amb: np.ndarray, duck: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """(music, ambience, dB moved). Moves music and ambience together so the voice sits VOICE_OVER_BED above them."""
    speaking = duck < 0.97
    if not np.any(speaking) or not np.any(mus) and not np.any(amb):
        return mus, amb, 0.0
    v = audio_io.rms_db(voice[speaking])
    b = audio_io.rms_db((mus + amb)[speaking])
    if not (np.isfinite(v) and np.isfinite(b)):
        return mus, amb, 0.0
    gap = v - b
    lo, hi = VOICE_OVER_BED
    move = (gap - lo) if gap < lo else (gap - hi) if gap > hi else 0.0  # negative: the bed comes down
    move = max(-BED_MOVE_MAX, min(BED_MOVE_MAX, move))
    if abs(move) < 0.1:
        return mus, amb, 0.0
    g = _gain(move)
    return mus * g, amb * g, move


def render_mix(plan: dict, out_path: Path, stems_dir: Path | None = None, cache_dir: Path | None = None) -> dict:
    dur = float(plan["duration"])
    n = int(math.ceil(dur * SR))
    voice = np.zeros(n, dtype=np.float32)
    for seg in plan.get("narration", []):
        if seg.get("muted"):
            continue
        x = audio_io.load_any(Path(seg["path"]))
        synth.place(voice, x * _gain(float(seg.get("volume_db", 0))), int(round(float(seg["start"]) * SR)))

    mus = np.zeros(n, dtype=np.float32)
    m = plan.get("music") or {}
    if m.get("enabled", True) and not m.get("muted") and (m.get("profile") or m.get("path")):
        if m.get("path"):
            src = audio_io.load_any(Path(m["path"]))
            if m.get("loop", True) and len(src) < n and len(src) > SR:
                src = np.tile(src, n // len(src) + 1)
            src = synth.norm_rms(src[:n], -20.0)
        else:
            cache = None
            if cache_dir:
                cache = Path(cache_dir) / f"music_{m['profile']}_{synth._seed(m.get('seed', ''))}_{int(dur * 10)}.wav"
            if cache and cache.exists():
                src, _ = audio_io.read_wav(cache)
            else:
                src = synth.music(m["profile"], dur, str(m.get("seed", "")))
                if cache:
                    audio_io.write_wav(cache, src)
        mus[: len(src[:n])] = src[:n]
        mus = _fades(mus, float(m.get("fade_in", 1.0)), float(m.get("fade_out", 2.0)))
        mus *= _gain(float(m.get("volume_db", -16)))  # sources sit at -20 dBFS RMS = narration reference level
    duck = duck_curve(voice, n, float(m.get("duck_db", -8.0)))
    mus *= duck

    amb = np.zeros(n, dtype=np.float32)
    for a in plan.get("ambience", []):
        if a.get("muted"):
            continue
        start = float(a.get("start", 0))
        d = float(a.get("duration", dur - start))
        if d <= 0.05:
            continue
        src = audio_io.load_any(Path(a["path"])) if a.get("path") else synth.ambience(a["name"], d)
        if len(src) < int(d * SR) and len(src) > SR:
            src = np.tile(src, int(d * SR) // len(src) + 1)
        src = _fades(src[: int(d * SR)].copy(), float(a.get("fade_in", 0.6)), float(a.get("fade_out", 0.6)))
        g = _gain(float(a.get("volume_db", -34)))
        if a.get("duck", True):
            i0 = int(start * SR)
            dc = duck[i0:i0 + len(src)]
            soft = 1 - (1 - dc) * 0.5
            src[: len(soft)] *= soft
        synth.place(amb, src * g, int(start * SR))

    fx = np.zeros(n, dtype=np.float32)
    for c in plan.get("sfx", []):
        if c.get("muted"):
            continue
        src = audio_io.load_any(Path(c["path"])) if c.get("path") else synth.sfx(c["sfx"])
        if c.get("duration"):
            src = synth.fade(src[: int(float(c["duration"]) * SR)], 0.002, 0.05).astype(np.float32)
        synth.place(fx, src * _gain(float(c.get("volume_db", -18))), int(float(c["at"]) * SR))

    mus, amb, bed_adjust = balance_bed(voice, mus, amb, duck)
    mix = np.stack([voice, voice], axis=1) + _pseudo_stereo(mus) + _pseudo_stereo(amb, 0.017) + np.stack([fx, fx], axis=1)

    # loudness normalization: measure, gain, limit, verify
    target = float(plan.get("target_lufs", -14.0))
    ceiling = float(plan.get("true_peak_db", -1.0))
    out_path = Path(out_path)
    tmp = out_path.with_suffix(".premaster.wav")
    pre_peak = float(np.max(np.abs(mix))) if n else 0.0
    if pre_peak > 0:
        mix *= min(1.0, 0.89 / pre_peak)  # headroom so the 16-bit premaster never clips
    audio_io.write_wav(tmp, mix)
    meas = audio_io.loudness(tmp)
    gain_db = 0.0
    if meas.get("integrated_lufs") not in (None, float("-inf")):
        gain_db = max(-20.0, min(20.0, target - meas["integrated_lufs"]))
    mix *= _gain(gain_db)
    # 2026-12-12: a mix limited to -1.3 dBFS sample peaks measured -0.3 dBTP after AAC encoding and failed QC; the
    # limiter now leaves room for inter-sample and encoder overshoot, and the true peak is checked before handing over
    mix, gr = limiter(mix, ceiling - TP_MARGIN_DB)
    audio_io.write_wav(out_path, mix)
    tmp.unlink(missing_ok=True)
    final = audio_io.loudness(out_path)
    tp = final.get("true_peak_dbtp")
    if tp is not None and tp > ceiling - TP_MARGIN_DB + 0.3:
        mix *= _gain(ceiling - TP_MARGIN_DB - tp)
        audio_io.write_wav(out_path, mix)
        final = audio_io.loudness(out_path)

    # narration vs bed balance while speaking
    speaking = duck < 0.97
    if np.any(speaking):
        v_rms = audio_io.rms_db(voice[speaking])
        bed_rms = audio_io.rms_db((mus + amb)[speaking])
    else:
        v_rms, bed_rms = audio_io.rms_db(voice), audio_io.rms_db(mus + amb)
    if stems_dir:
        stems_dir = Path(stems_dir)
        for name, bus in (("narration", voice), ("music", mus), ("ambience", amb), ("sfx", fx)):
            audio_io.write_wav(stems_dir / f"{name}.wav", bus)
    report = {
        "path": str(out_path), "duration": n / SR, "sample_rate": SR, "channels": 2,
        "integrated_lufs": final.get("integrated_lufs"), "true_peak_dbtp": final.get("true_peak_dbtp"), "lra": final.get("lra"),
        "target_lufs": target, "applied_gain_db": round(gain_db, 2), "bed_adjust_db": round(bed_adjust, 1), "limiter_max_reduction_db": round(gr, 2),
        "clipping_ratio": audio_io.clipping_ratio(mix),
        "narration_rms_db": round(v_rms, 1), "bed_rms_db_under_voice": round(bed_rms, 1),
        "voice_to_bed_db": round(v_rms - bed_rms, 1) if np.isfinite(bed_rms) else None,
        "counts": {"narration": len(plan.get("narration", [])), "sfx": len(plan.get("sfx", [])), "ambience": len(plan.get("ambience", []))},
    }
    log.info("mix rendered", extra={"lufs": report["integrated_lufs"], "peak": report["true_peak_dbtp"]})
    return report
