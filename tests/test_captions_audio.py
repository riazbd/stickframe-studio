"""Captions formatting/timing and the audio mixer's loudness target."""
import numpy as np

from backend.audio import audio_io, mixer, narration, synth
from backend.captions.engine import Cue, phrase_cues, to_srt, to_vtt, word_timings


def test_word_timings_cover_duration_and_cues_respect_limits():
    words, mode = word_timings("This is a short caption test for timing words properly", 3.0)
    assert words[0].start >= 0 and words[-1].end <= 3.0 + 1e-6
    cues = phrase_cues(words, 30, 6)
    assert all(len(c.text) <= 30 for c in cues)
    assert all(b.start >= a.end - 1e-6 for a, b in zip(cues, cues[1:]))


def test_srt_vtt_format():
    cues = [Cue(0.0, 1.5, "Hello world"), Cue(1.6, 3.25, "Second line")]
    srt = to_srt(cues)
    assert srt.startswith("1\n00:00:00,000 --> 00:00:01,500\nHello world")
    assert to_vtt(cues).startswith("WEBVTT")


def test_mix_hits_loudness_target(work):
    sr = audio_io.SR
    voice = narration.synthetic_test_voice("This is a test of the mixing engine with several words in it.", "t1")
    raw = work / "mix_voice_raw.wav"
    audio_io.write_wav(raw, voice)
    seg = work / "mix_voice.wav"
    info = narration.process_segment(raw, seg, "test")
    plan = {"duration": info["duration"] + 1.0, "narration": [{"path": str(seg), "start": 0.3, "volume_db": 0.0}],
            "music": {"profile": "light", "volume_db": -14, "duck_db": -8, "enabled": True, "fade_in": 0.5, "fade_out": 0.5},
            "ambience": [{"name": synth.AMBIENCES[0], "start": 0, "duration": info["duration"], "volume_db": -30, "duck": True}],
            "sfx": [{"sfx": "pop", "at": 0.5, "volume_db": -12}], "target_lufs": -14.0, "true_peak_db": -1.0}
    rep = mixer.render_mix(plan, work / "mix.wav", cache_dir=work / "mixcache")
    assert abs(rep["integrated_lufs"] - (-14.0)) <= 1.0
    assert rep["true_peak_dbtp"] <= -0.5
    x, r = audio_io.read_wav(work / "mix.wav")
    assert r == sr and np.isfinite(x).all()


def test_caption_wrap_has_no_orphan_word():
    from backend.rendering.text import get_font, wrap_balanced, wrap_text
    f = get_font("nunito", 60)
    text = "The light shows them where you"
    probe = f.getbbox(text)
    max_w = (probe[2] - probe[0]) * 0.9  # forces two lines
    greedy, balanced = wrap_text(text, f, max_w), wrap_balanced(text, f, max_w)
    assert len(greedy) == 2 and len(balanced) == 2
    assert len(balanced[1].split()) >= 2
    assert " ".join(balanced) == text
