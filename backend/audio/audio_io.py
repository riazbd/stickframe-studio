"""Audio file I/O, conversion and analysis (WAV via the stdlib, other formats via FFmpeg)."""
from __future__ import annotations

import io
import math
import re
import wave
from pathlib import Path

import numpy as np

from ..rendering import encoder

SR = 48000


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    """Returns (float32 mono samples in [-1, 1], sample rate). Supports 16/24/32-bit PCM."""
    with wave.open(str(path), "rb") as w:
        ch, sw, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if sw == 2:
        x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif sw == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
        v = (b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16))
        v = np.where(v & 0x800000, v - 0x1000000, v)
        x = v.astype(np.float32) / 8388608.0
    elif sw == 4:
        x = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    elif sw == 1:
        x = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128) / 128.0
    else:
        raise ValueError(f"unsupported sample width {sw}")
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    return x, sr


def write_wav(path: Path, x: np.ndarray, sr: int = SR) -> Path:
    """Writes 16-bit PCM; x is mono (n,) or stereo (n, 2) float in [-1, 1] (clipped)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    y = np.clip(np.asarray(x, dtype=np.float32), -1.0, 1.0)
    ch = 1 if y.ndim == 1 else y.shape[1]
    pcm = (y * 32767.0).round().astype("<i2")
    tmp = path.with_suffix(path.suffix + ".part")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    tmp.replace(path)
    return path


def pcm16_bytes_to_wav(pcm: bytes, sr: int, channels: int = 1) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm)
    return buf.getvalue()


def wav_info(path: Path) -> dict:
    with wave.open(str(path), "rb") as w:
        return {"channels": w.getnchannels(), "sample_width": w.getsampwidth(), "sample_rate": w.getframerate(),
                "frames": w.getnframes(), "duration": w.getnframes() / float(w.getframerate())}


def decode_to_wav(src: Path, dst: Path, sr: int = SR, channels: int = 1) -> Path:
    """Decode/resample any audio file FFmpeg understands to 16-bit PCM WAV."""
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".tmp.wav")
    encoder.run([encoder.ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vn",
                 "-ac", str(channels), "-ar", str(sr), "-c:a", "pcm_s16le", str(tmp)], timeout=600)
    tmp.replace(dst)
    return dst


def load_any(path: Path, sr: int = SR) -> np.ndarray:
    """Load an audio file as float32 mono at `sr` (resampling through FFmpeg when needed)."""
    path = Path(path)
    if path.suffix.lower() == ".wav":
        try:
            x, r = read_wav(path)
            if r == sr:
                return x
        except (wave.Error, ValueError, EOFError):
            pass
    proc = encoder.run([encoder.ffmpeg(), "-hide_banner", "-loglevel", "error", "-i", str(path), "-vn", "-ac", "1",
                        "-ar", str(sr), "-f", "f32le", "-"], timeout=600)
    return np.frombuffer(proc.stdout, dtype="<f4").copy()


# --------------------------------------------------------------------------- analysis
def db(x: float) -> float:
    return 20 * math.log10(max(x, 1e-9))


def peak_db(x: np.ndarray) -> float:
    return db(float(np.max(np.abs(x))) if len(x) else 0.0)


def rms_db(x: np.ndarray) -> float:
    return db(math.sqrt(float(np.mean(np.square(x, dtype=np.float64)))) if len(x) else 0.0)


def rms_envelope(x: np.ndarray, sr: int = SR, win: float = 0.02) -> np.ndarray:
    """Frame RMS (one value per `win` seconds)."""
    n = max(1, int(sr * win))
    m = len(x) // n
    if m == 0:
        return np.zeros(1, dtype=np.float32)
    fr = x[: m * n].reshape(m, n).astype(np.float64)
    return np.sqrt(np.mean(fr * fr, axis=1)).astype(np.float32)


def find_silences(x: np.ndarray, sr: int = SR, thresh_db: float = -42.0, min_len: float = 0.18, win: float = 0.02) -> list[tuple[float, float]]:
    env = rms_envelope(x, sr, win)
    quiet = 20 * np.log10(np.maximum(env, 1e-9)) < thresh_db
    out = []
    i = 0
    while i < len(quiet):
        if quiet[i]:
            j = i
            while j < len(quiet) and quiet[j]:
                j += 1
            if (j - i) * win >= min_len:
                out.append((i * win, j * win))
            i = j
        else:
            i += 1
    return out


def speech_bounds(x: np.ndarray, sr: int = SR, thresh_db: float = -42.0) -> tuple[float, float]:
    """(first, last) time with signal above threshold - used to trim leading/trailing silence."""
    env = rms_envelope(x, sr, 0.01)
    loud = np.nonzero(20 * np.log10(np.maximum(env, 1e-9)) >= thresh_db)[0]
    if len(loud) == 0:
        return 0.0, 0.0
    return loud[0] * 0.01, (loud[-1] + 1) * 0.01


def clipping_ratio(x: np.ndarray, level: float = 0.999) -> float:
    return float(np.mean(np.abs(x) >= level)) if len(x) else 0.0


def loudness(path: Path) -> dict:
    """Integrated loudness / LRA / true peak via FFmpeg's EBU R128 meter."""
    proc = encoder.run([encoder.ffmpeg(), "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true",
                        "-f", "null", "-"], timeout=1800, check=False)
    text = proc.stderr.decode("utf-8", "replace")
    summ = text[text.rfind("Summary:"):] if "Summary:" in text else text

    def grab(label: str) -> float | None:
        m = re.search(label + r":\s*(-?[0-9.]+|-inf)", summ)
        if not m:
            return None
        return float("-inf") if m.group(1) == "-inf" else float(m.group(1))

    return {"integrated_lufs": grab(r"I"), "lra": grab(r"LRA"), "true_peak_dbtp": grab(r"Peak")}
