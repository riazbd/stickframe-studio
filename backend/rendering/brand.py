"""The channel's own bumpers (ADHD RIOT brand bible, 2026-12-15).

- A long video opens on its hook, then plays the 3-second logo intro at the first scene change 10 to 30 seconds in
  (never at 0:00), then carries on. It has no end screen.
- A Short ends on the 2.5-second outro.

The bumper clips are the owner's own files in assets/brand. Each is re-encoded once with the scene encoder's settings
(same size, fps, codec and GOP), so it joins the scene segments by stream copy, and its sound is spliced into the mix
at the same moment and matched to the mix's loudness.
"""
from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path

import numpy as np

from ..core.paths import ASSETS_DIR
from . import encoder

BRAND_DIR = ASSETS_DIR / "brand"
INTRO = BRAND_DIR / "adhd-riot_intro_1080p60.mp4"
OUTRO = BRAND_DIR / "adhd-riot_shorts-outro_1080x1920.mp4"
HOOK_MIN, HOOK_MAX, HOOK_LATEST = 10.0, 30.0, 45.0   # where the intro may go after the cold open
PEAK_CAP_DB = -1.0


def clip_for(fmt: str) -> tuple[str, Path] | None:
    """('intro' | 'outro', file) for this format, or None when the file is missing."""
    kind, path = ("intro", INTRO) if fmt == "long" else ("outro", OUTRO)
    return (kind, path) if path.exists() else None


def intro_at(starts: list[float]) -> float | None:
    """The scene change that ends the cold open: the first one from 10 s on, as long as it comes by 45 s; else the
    last one before 10 s that is at least 5 s in. Never 0:00."""
    later = [s for s in starts if s >= HOOK_MIN - 1e-6]
    if later and later[0] <= HOOK_LATEST:
        return later[0]
    early = [s for s in starts if 5.0 <= s < HOOK_MIN]
    return early[-1] if early else (later[0] if later else None)


def duration(path: Path) -> float:
    info = encoder.probe_summary(path)
    return float(info.get("duration") or 0.0)


def segment(path: Path, width: int, height: int, fps: int, crf: int, preset: str, cache_dir: Path) -> Path:
    """The clip re-encoded like a scene segment (cached by file, size and encoder settings)."""
    h = hashlib.sha256(f"{path.name}|{path.stat().st_size}|{width}x{height}|{fps}|{crf}|{preset}|v1".encode()).hexdigest()[:16]
    out = Path(cache_dir) / f"brand_{path.stem}_{h}.mp4"
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_suffix(".part.mp4")
    vf = (f"fps={fps},scale={width}:{height}:force_original_aspect_ratio=decrease:flags=lanczos,"
          f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=0xEFE8DA,format=yuv420p")
    encoder.run([encoder.ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(path), "-an", "-vf", vf,
                 "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
                 "-profile:v", "high", "-level", "4.1" if width * height <= 1920 * 1088 else "5.1",
                 "-g", str(fps * 2), "-bf", "2", "-r", str(fps), "-video_track_timescale", str(fps * 1000),
                 "-movflags", "+faststart", str(part)], timeout=600)
    part.replace(out)
    return out


def _read_stereo(path: Path, sr: int) -> np.ndarray:
    proc = encoder.run([encoder.ffmpeg(), "-hide_banner", "-loglevel", "error", "-i", str(path), "-vn", "-ac", "2",
                        "-ar", str(sr), "-f", "f32le", "-"], timeout=600)
    return np.frombuffer(proc.stdout, dtype="<f4").reshape(-1, 2).copy()


def _rms_db(x: np.ndarray) -> float:
    return 20 * np.log10(max(1e-9, float(np.sqrt(np.mean(np.square(x)))) if len(x) else 1e-9))


def splice_audio(mix: Path, clip: Path, at: float, clip_s: float, out: Path) -> Path:
    """The mix with the clip's sound put in at `at` seconds (the rest moves later), padded or cut to the clip's
    length and brought to the mix's level, peaks kept under -1 dB."""
    from ..audio import audio_io
    sr = audio_io.SR
    m = _read_stereo(mix, sr)
    c = _read_stereo(clip, sr)
    n = int(round(clip_s * sr))
    c = np.pad(c, ((0, max(0, n - len(c))), (0, 0)))[:n]
    loud = m[np.abs(m).max(axis=1) > 10 ** (-40 / 20)] if len(m) else m
    gain_db = (_rms_db(loud) - _rms_db(c[np.abs(c).max(axis=1) > 10 ** (-40 / 20)])) if len(loud) and len(c) else 0.0
    peak = float(np.abs(c).max()) if len(c) else 0.0
    if peak > 0:
        gain_db = min(gain_db, PEAK_CAP_DB - 20 * np.log10(peak))
    c = c * (10 ** (gain_db / 20))
    i = min(len(m), int(round(at * sr)))
    audio_io.write_wav(out, np.concatenate([m[:i], c, m[i:]]), sr)
    return out


def shift_cues(cues: list, at: float, by: float) -> list:
    return [replace(c, start=c.start + by, end=c.end + by,
                    words=[replace(w, start=w.start + by, end=w.end + by) for w in c.words]) if c.start >= at - 1e-6 else c
            for c in cues]


def shift_timeline(tl: dict, at: float, by: float) -> dict:
    out = dict(tl)
    out["scenes"] = [dict(s, start=s["start"] + by) if s.get("start", 0) >= at - 1e-6 else s for s in tl.get("scenes", [])]
    if "duration" in out:
        out["duration"] = out["duration"] + by
    out["brand"] = {"at": round(at, 3), "seconds": round(by, 3)}
    return out
