"""The channel's bumpers: the logo intro after a long video's hook, the outro at the end of a Short."""
from pathlib import Path

import numpy as np

from backend.audio import audio_io
from backend.captions.engine import Cue, Word
from backend.rendering import brand


def test_the_intro_goes_after_the_hook_never_at_the_start():
    assert brand.intro_at([4.0, 9.5, 14.2, 31.0]) == 14.2       # first scene change from 10 s on
    assert brand.intro_at([6.0, 8.0, 50.0]) == 8.0              # no change by 45 s: the last one after 5 s
    assert brand.intro_at([60.0]) == 60.0                       # the only change there is, still not at 0:00
    assert brand.intro_at([]) is None


def test_the_files_the_owner_sent_are_there():
    assert brand.clip_for("long") == ("intro", brand.INTRO)
    assert brand.clip_for("short") == ("outro", brand.OUTRO)


def test_captions_after_the_intro_move_by_its_length():
    cues = [Cue(1.0, 2.0, "a", [Word("a", 1.0, 2.0)]), Cue(15.0, 16.0, "b", [Word("b", 15.0, 16.0)])]
    a, b = brand.shift_cues(cues, 14.2, 3.0)
    assert (a.start, a.end) == (1.0, 2.0)
    assert (b.start, b.end, b.words[0].start) == (18.0, 19.0, 18.0)
    tl = brand.shift_timeline({"duration": 60.0, "scenes": [{"start": 0.0}, {"start": 14.2}]}, 14.2, 3.0)
    assert [s["start"] for s in tl["scenes"]] == [0.0, 17.2] and tl["duration"] == 63.0


def test_the_bumpers_sound_is_put_in_at_its_moment(tmp_path: Path):
    sr = audio_io.SR
    mix = np.full((sr * 4, 2), 0.1, dtype=np.float32)
    mix[sr * 2:] = 0.2                                          # the part after the cut is louder, so it can be found
    mp = audio_io.write_wav(tmp_path / "mix.wav", mix, sr)
    out = brand.splice_audio(mp, brand.INTRO, 2.0, 3.0, tmp_path / "out.wav")
    y = brand._read_stereo(out, sr)
    assert abs(len(y) / sr - 7.0) < 0.01
    assert np.allclose(y[: sr * 2 - 10], 0.1, atol=1e-3)
    assert np.allclose(y[sr * 5 + 10:], 0.2, atol=1e-3)
    assert np.abs(y[sr * 2: sr * 5]).max() <= 10 ** (-1 / 20) + 1e-3  # peaks kept under -1 dB


def test_the_bumper_is_encoded_like_a_scene(tmp_path: Path):
    seg = brand.segment(brand.OUTRO, 540, 960, 30, 28, "ultrafast", tmp_path)
    info = __import__("backend.rendering.encoder", fromlist=["x"]).probe_summary(seg)
    assert info["video"]["width"] == 540 and info["video"]["height"] == 960
    assert abs(info["video"]["fps"] - 30) < 0.01 and info["audio"] is None
    assert abs(brand.duration(seg) - 2.5) < 0.05
    assert brand.segment(brand.OUTRO, 540, 960, 30, 28, "ultrafast", tmp_path) == seg   # cached
