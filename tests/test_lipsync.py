"""Lip sync: mouth shapes come from the words and land on the voiced parts of the narration."""
import numpy as np

from backend.audio import audio_io, lipsync, narration
from backend.animation.state import CharacterState


def test_words_map_to_the_classic_mouth_shapes():
    assert lipsync.word_shapes("map")[0] == "A"          # lips pressed for M
    assert "G" in lipsync.word_shapes("five")             # teeth on lip for F/V
    assert "F" in lipsync.word_shapes("you")              # pucker for OO
    assert "H" in lipsync.word_shapes("level")            # tongue up for L
    assert set("".join(lipsync.text_shapes("Hello, world! 42 coins."))) <= set(lipsync.SHAPES)


def test_mouth_closes_in_silence_and_moves_while_speaking():
    sr = audio_io.SR
    text = "Most people spend money the moment it arrives."
    voice = narration.synthetic_test_voice(text)
    quiet = np.zeros(int(sr * 1.0), dtype=voice.dtype)
    x = np.concatenate([quiet, voice, quiet])
    cues = lipsync.cues_for(x, sr, text)
    track = lipsync.MouthTrack(cues)
    # nobody talks in the first and last half second
    assert all(track(t) == "X" for t in np.arange(0.0, 0.9, 0.05))
    end = len(x) / sr
    assert all(track(t) == "X" for t in np.arange(end - 0.8, end, 0.05))
    # while the voice runs, the mouth goes through several different shapes, and closes for M and P
    during = {track(t) for t in np.arange(1.05, 1.0 + len(voice) / sr - 0.05, 0.02)}
    assert len(during - {"X"}) >= 4 and "A" in during


def test_episode_track_offsets_each_line_by_its_start(tmp_path):
    text = "Pay yourself first."
    p = tmp_path / "s1.wav"
    audio_io.write_wav(p, narration.synthetic_test_voice(text))
    track = lipsync.episode_track([{"path": str(p), "start": 10.0, "segment_id": "s1"}], {"s1": text})
    assert track(5.0) == "X"
    assert any(track(10.0 + k * 0.02) != "X" for k in range(100))
    # cached next to the audio and read back the same
    again = lipsync.episode_track([{"path": str(p), "start": 10.0, "segment_id": "s1"}], {"s1": text})
    assert again.times == track.times and again.shapes == track.shapes


def test_character_state_carries_a_mouth_shape_to_the_drawing():
    from backend.rendering import toon
    import inspect
    assert "mouth_shape" in CharacterState.__dataclass_fields__
    assert "mouth_shape" in inspect.signature(toon.draw_person).parameters
