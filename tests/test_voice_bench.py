"""The blind voice benchmark's own helpers (bench/voice/voice_bench.py)."""
from __future__ import annotations

import importlib.util
import shutil
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _bench():
    spec = importlib.util.spec_from_file_location("voice_bench", ROOT / "bench" / "voice" / "voice_bench.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_the_reference_flac_records_its_length(tmp_path):
    # Kaggle run 2026-12-15 21:22: a FLAC written to a pipe had no sample count and librosa failed to load it
    sr, n = 24000, 24000 * 3
    p = tmp_path / "ref.wav"
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.sin(np.arange(n) / 7.0) * 9000).astype("<i2").tobytes())
    vb = _bench()
    data = vb.flac(p)
    assert data[:4] == b"fLaC" and vb.flac_samples(data) == n
    assert vb.flac_samples(b"fLaC" + bytes(40)) == 0


def test_speaker_scores_use_one_name_per_clip():
    vb = _bench()
    assert vb.speaker_key("s2", "orpheus_daniel") == "O_s2"
    tags = {vb.speaker_key("s1", c["name"]) for c in vb.CONFIGS}
    assert len(tags) == len(vb.CONFIGS) and all(t.endswith("_s1") for t in tags)
