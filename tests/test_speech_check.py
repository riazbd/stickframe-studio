"""Phase B voice reliability: script normalization, speech-vs-script diff, CTC alignment, measured word sidecars."""
from __future__ import annotations

import json

import numpy as np
import pytest

from backend.audio import aligner, speech_check, textnorm


# ------------------------------------------------------------------------------------------- normalization
@pytest.mark.parametrize("word,expected", [
    ("3:15", ["three", "fifteen"]),
    ("3:00", ["three", "o'clock"]),
    ("7:05pm", ["seven", "oh", "five", "p", "m"]),
    ("2026", ["twenty", "twenty", "six"]),
    ("2005", ["two", "thousand", "five"]),
    ("1990s", ["nineteen", "nineties"]),
    ("40%", ["forty", "percent"]),
    ("1,250", ["one", "thousand", "two", "hundred", "fifty"]),
    ("3.5", ["three", "point", "five"]),
    ("21st", ["twenty", "first"]),
    ("well-being", ["well", "being"]),
    ("don’t", ["don't"]),
    ("—", []),
    ("you&me", ["you", "and", "me"]),
    ("\"Hello,", ["hello"]),
])
def test_spoken_tokens(word, expected):
    assert textnorm.spoken_tokens(word) == expected


def test_normalize_keeps_display_owner():
    toks, owner = textnorm.normalize("It's 3:15 — again.")
    assert toks == ["it's", "three", "fifteen", "again"]
    assert owner == [0, 1, 1, 3]


# ------------------------------------------------------------------------------------------- diff
def _ops(script, heard):
    return [o["op"] for o in speech_check.diff(script.split(), heard.split())]


def test_diff_clean_match():
    ops = speech_check.diff("you open the laptop".split(), "you open the laptop".split())
    assert all(o["op"] == "ok" for o in ops)
    assert speech_check.counts(ops, 4)["wer"] == 0


def test_diff_missing_wrong_repeated_inserted():
    script = "the tab you opened to pay the bill".split()
    ops = speech_check.diff(script, "the tab you opened to to pay the the bill".split())
    c = speech_check.counts(ops, len(script))
    assert c["repeated"] == 2 and c["missing"] == 0 and c["wrong"] == 0
    ops = speech_check.diff(script, "the tab opened to pay the bill".split())
    assert [o["script"] for o in ops if o["op"] == "missing"] == ["you"]
    ops = speech_check.diff(script, "the cab you opened to pay the bill".split())
    assert [(o["script"], o["heard"]) for o in ops if o["op"] == "wrong"] == [("tab", "cab")]
    ops = speech_check.diff(script, "the tab you opened just to pay the bill".split())
    assert [o["heard"] for o in ops if o["op"] == "inserted"] == ["just"]


def test_diff_repeated_phrase():
    script = "pay the bill now".split()
    ops = speech_check.diff(script, "pay the bill pay the bill now".split())
    assert sum(o["op"] == "repeated" for o in ops) == 3


def test_diff_tolerates_spelling_compounds_and_fillers():
    assert "wrong" not in _ops("everyone is okay", "every one is ok")
    assert "missing" not in _ops("all right then", "alright then")
    ops = speech_check.diff("then you wait".split(), "then um you wait".split())
    assert speech_check.counts(ops, 3)["errors"] == 0 and any(o["op"] == "filler" for o in ops)
    assert _ops("the colour", "the color") == ["ok", "near"]


# ------------------------------------------------------------------------------------------- CTC alignment
def _emissions(frames: list[str], voc: dict[str, int], hit: float = 0.9) -> np.ndarray:
    V = max(voc.values()) + 1
    em = np.full((len(frames), V), (1 - hit) / (V - 1))
    for t, ch in enumerate(frames):
        em[t, :] = (1 - hit) / (V - 1)
        em[t, voc[ch] if ch != "_" else aligner.BLANK] = hit
    return np.log(em)


VOC = {"<pad>": 0, "|": 4, "A": 7, "B": 24, "D": 14, "E": 5, "G": 21, "L": 15, "O": 8, "T": 6, "C": 19}


def test_viterbi_places_words_on_their_frames(monkeypatch):
    monkeypatch.setattr(aligner, "vocab", lambda: VOC)
    # "_" = blank. CAT at frames 3-6, DOG at 10-13; the delimiter is heard at frame 8
    frames = list("___C_AT_|_D_OG______")
    em = _emissions(frames, VOC)
    out = aligner.align_tokens(em, 0.02, ["cat", "dog"], offset=1.0)
    assert [w.token for w in out] == ["cat", "dog"]
    assert out[0].start == pytest.approx(1.0 + 3 * 0.02) and out[0].end == pytest.approx(1.0 + 7 * 0.02)
    assert out[1].start == pytest.approx(1.0 + 10 * 0.02) and out[1].end == pytest.approx(1.0 + 14 * 0.02)
    assert min(w.score for w in out) > 0.8


def test_viterbi_repeated_letters_need_a_blank(monkeypatch):
    monkeypatch.setattr(aligner, "vocab", lambda: VOC)
    labels = [VOC["L"], VOC["L"]]
    em = _emissions(list("L_L"), VOC)
    path = aligner.viterbi(em, labels)
    assert list(path) == [0, -1, 1]
    assert aligner.viterbi(_emissions(list("L"), VOC), labels) is None   # too short to say "ll"


def test_viterbi_low_score_when_word_is_absent(monkeypatch):
    monkeypatch.setattr(aligner, "vocab", lambda: VOC)
    frames = list("___C_AT_____________")          # only "cat" is spoken
    out = aligner.align_tokens(_emissions(frames, VOC), 0.02, ["cat", "dog"])
    assert out[0].score > 0.8 and out[1].score < 0.2


def test_resample_downsamples_without_aliasing():
    sr = 48000
    t = np.arange(sr) / sr
    low = np.sin(2 * np.pi * 440 * t).astype(np.float32)
    high = np.sin(2 * np.pi * 15000 * t).astype(np.float32)   # above 8 kHz: must not fold into the 16 kHz output
    y_low = aligner.resample(low, sr, 16000)
    y_high = aligner.resample(high, sr, 16000)
    assert len(y_low) == 16000
    assert np.sqrt(np.mean(y_low[500:-500] ** 2)) == pytest.approx(np.sqrt(0.5), rel=0.05)
    assert np.sqrt(np.mean(y_high[500:-500] ** 2)) < 0.01
    y24 = aligner.resample(low[:24000 * 2:2], 24000, 16000)
    assert len(y24) == 16000


# ------------------------------------------------------------------------------------------- verdicts
def _fake_words(tokens, score=0.9):
    return [aligner.Aligned(t, round(0.3 * k, 3), round(0.3 * k + 0.25, 3), score) for k, t in enumerate(tokens)], " ".join(tokens)


def test_check_clip_verdicts(monkeypatch):
    monkeypatch.setattr(aligner, "available", lambda: True)
    monkeypatch.setattr(aligner, "align_audio", lambda x, sr, toks: _fake_words(toks))
    x = np.zeros(16000, dtype=np.float32)
    text = "You open the laptop to pay the bill."
    assert speech_check.check_clip(text, x, 16000, "you open the laptop to pay the bill".split())["verdict"] == "pass"
    r = speech_check.check_clip(text, x, 16000, "you open the the laptop to pay the bill".split())
    assert r["verdict"] == "fail" and r["whisper"]["repeated"] == 1
    r = speech_check.check_clip(text, x, 16000, "you open the laptop to play the bill".split())
    assert r["verdict"] == "fail" and r["whisper"]["wrong"] == 1
    # Whisper dropped a word the aligner clearly finds: listen, don't regenerate
    r = speech_check.check_clip(text, x, 16000, "you open laptop to pay the bill".split())
    assert r["verdict"] == "warn" and r["whisper"]["uncertain"] == 1 and r["whisper"]["missing"] == 0
    # without Whisper nothing is called a pass
    assert speech_check.check_clip(text, x, 16000, None)["verdict"] == "unchecked"


def test_check_clip_missing_when_aligner_agrees(monkeypatch):
    monkeypatch.setattr(aligner, "available", lambda: True)

    def weak(x, sr, toks):
        ws, h = _fake_words(toks)
        ws[2] = aligner.Aligned(ws[2].token, ws[2].start, ws[2].start, 0.02)
        return ws, h
    monkeypatch.setattr(aligner, "align_audio", weak)
    r = speech_check.check_clip("you open the laptop", np.zeros(8000, np.float32), 16000, "you open laptop".split())
    assert r["verdict"] == "fail" and r["whisper"]["missing"] == 1


# ------------------------------------------------------------------------------------------- sidecar
def test_measured_words_sidecar_roundtrip(tmp_path, monkeypatch):
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"RIFF....fake")
    text = "It's 3:15 — again."
    toks, _ = textnorm.normalize(text)
    report = {"words": [{"t": t, "s": 0.1 + 0.4 * k, "e": 0.4 + 0.4 * k, "p": 0.9} for k, t in enumerate(toks)]}
    speech_check.write_sidecar(wav, text, report)
    got = speech_check.measured_words(text, wav, offset=2.0)
    assert [w for w, _, _ in got] == ["It's", "3:15", "—", "again."]
    assert got[1][1] == pytest.approx(2.5) and got[1][2] == pytest.approx(3.2)   # spans "three fifteen"
    assert got[2][1] >= got[1][2] - 1e-9                                          # the dash sits between words
    # captions may show plain punctuation: the same spoken words still match
    assert speech_check.measured_words("It's 3:15, again.", wav) is not None
    # a different line, or a changed clip, is not measured any more
    assert speech_check.measured_words("It's 3:16 again.", wav) is None
    wav.write_bytes(b"RIFF....other")
    assert speech_check.measured_words(text, wav) is None


def test_sidecar_records_pinned_aligner(tmp_path):
    wav = tmp_path / "b.wav"
    wav.write_bytes(b"x")
    p = speech_check.write_sidecar(wav, "hi", {"words": [{"t": "hi", "s": 0, "e": 0.2, "p": 1}]})
    d = json.loads(p.read_text())
    assert d["aligner"]["revision"] == aligner.REVISION and len(d["audio_sha256"]) == 64


def test_viterbi_handles_long_lines(monkeypatch):
    """2026-12-15: a 100-letter line overflowed the 8-bit back-pointer index while tracing the path back."""
    monkeypatch.setattr(aligner, "vocab", lambda: VOC)
    words = ["cat", "dog", "bed", "goat"] * 12
    frames = []
    for w in words:
        frames += ["_"] + [c for c in w.upper()] + ["|"]
    out = aligner.align_tokens(_emissions(frames, VOC), 0.02, words)
    assert out is not None and len(out) == len(words) and all(w.score > 0.8 for w in out)
    assert all(b.start >= a.end for a, b in zip(out, out[1:]))


def test_refine_edges_moves_to_the_sound_but_not_past_a_neighbour():
    sr = 16000
    x = np.zeros(sr * 2, dtype=np.float32)
    x[int(0.40 * sr):int(0.90 * sr)] = 0.1          # word one sounds 0.40-0.90
    x[int(0.90 * sr):int(1.30 * sr)] = 0.1          # word two follows with no gap, 0.90-1.30
    ws = [aligner.Aligned("one", 0.46, 0.70, 0.9), aligner.Aligned("two", 0.96, 1.12, 0.9)]
    out = aligner.refine_edges(ws, x, sr)
    assert out[0].start == pytest.approx(0.40, abs=0.011)     # back to where the sound starts
    assert out[0].end == pytest.approx(0.92, abs=0.011)       # continuous speech: they meet just before word two
    assert out[1].start == out[0].end
    assert out[1].end == pytest.approx(1.30, abs=0.011)       # forward to the silence
    x[int(0.80 * sr):int(1.0 * sr)] = 0.0                    # now a pause 0.80-1.00 between them
    out = aligner.refine_edges([aligner.Aligned("one", 0.46, 0.70, 0.9), aligner.Aligned("two", 1.04, 1.12, 0.9)], x, sr)
    assert out[0].end == pytest.approx(0.80, abs=0.011) and out[1].start == pytest.approx(1.00, abs=0.011)
