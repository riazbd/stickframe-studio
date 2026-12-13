"""The music sits under the voice, never over it and never gone (owner 2026-12-11: "not too loud and not too low")."""
import math

import numpy as np

from backend.audio import audio_io
from backend.audio.mixer import VOICE_OVER_BED, balance_bed, duck_curve

SR = audio_io.SR


def _tone(db, n, f=220.0):
    t = np.arange(n) / SR
    return (np.sin(2 * np.pi * f * t) * (10 ** (db / 20) * math.sqrt(2))).astype(np.float32)


def _scene():
    n = SR * 4
    voice = np.zeros(n, np.float32)
    voice[SR:3 * SR] = _tone(-20, 2 * SR)
    return n, voice, duck_curve(voice, n, -9.0)


def _gap(voice, bed, duck):
    sp = duck < 0.97
    return audio_io.rms_db(voice[sp]) - audio_io.rms_db(bed[sp])


def test_loud_music_comes_down_and_quiet_music_comes_up():
    n, voice, duck = _scene()
    lo, hi = VOICE_OVER_BED
    for music_db, sign in ((-28.0, -1), (-45.0, 1)):
        mus = _tone(music_db, n, 110.0)
        m2, a2, moved = balance_bed(voice, mus, np.zeros(n, np.float32), duck)
        assert moved * sign > 0
        assert lo - 0.3 <= _gap(voice, m2 + a2, duck) <= hi + 0.3


def test_a_balanced_bed_is_left_alone():
    n, voice, duck = _scene()
    m1, a1, _ = balance_bed(voice, _tone(-28.0, n, 110.0), np.zeros(n, np.float32), duck)
    m2, _a2, moved = balance_bed(voice, m1, a1, duck)
    assert moved == 0.0 and m2 is m1


def test_no_music_and_no_voice_change_nothing():
    n, voice, duck = _scene()
    z = np.zeros(n, np.float32)
    assert balance_bed(voice, z, z, duck)[2] == 0.0
    assert balance_bed(z, _tone(-30, n), z, duck_curve(z, n, -9.0))[2] == 0.0
