"""Phase B: captions and cuts use the word times measured in each clip, and a clip that says the wrong words is
made again at most once, keeping the better take."""
from __future__ import annotations

import wave
from types import SimpleNamespace

import numpy as np

from backend.audio import segments_service, speech_check
from backend.captions import engine
from backend.film import beats

TEXT = "Your brain is not broken today."


def _wav(path, seconds=2.0, sr=24000, freq=220.0):
    t = np.arange(int(seconds * sr)) / sr
    x = (0.3 * np.sin(2 * np.pi * freq * t) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(x.tobytes())
    return path


def _measured(path, text=TEXT):
    tokens = speech_check.textnorm.normalize(text)[0]
    words = [{"t": t, "s": round(0.1 + 0.25 * i, 3), "e": round(0.3 + 0.25 * i, 3), "p": 0.9} for i, t in enumerate(tokens)]
    speech_check.write_sidecar(path, text, {"verdict": "pass", "reasons": [], "words": words})
    return words


def test_captions_use_the_measured_word_times_and_say_so(tmp_path):
    wav = _wav(tmp_path / "seg.wav")
    _measured(wav)
    got = engine.measured_timings(TEXT, wav, 2.0, offset=5.0)
    assert [w.text for w in got] == TEXT.split()
    assert got[0].start == 5.1 and got[1].start == 5.35          # measured times, moved to where the clip is placed
    cues = engine.build_captions([SimpleNamespace(segment_id="s1", start=5.0, duration=2.0)],
                                 {"s1": {"text": TEXT, "path": str(wav)}}, "short")
    assert cues and all(c.timing == "measured" for c in cues)
    assert cues[0].words[0].start == 5.1


def test_captions_fall_back_to_the_labelled_estimate_when_the_clip_changed_or_has_no_measurement(tmp_path):
    wav = _wav(tmp_path / "seg.wav")
    assert engine.measured_timings(TEXT, wav, 2.0) is None        # never measured
    _measured(wav)
    assert engine.measured_timings("Your brain is broken today.", wav, 2.0) is None   # other words
    _wav(wav, freq=330.0)                                         # a new take replaced the clip
    assert engine.measured_timings(TEXT, wav, 2.0) is None
    cues = engine.build_captions([SimpleNamespace(segment_id="s1", start=0.0, duration=2.0)],
                                 {"s1": {"text": TEXT, "path": str(wav)}}, "short")
    assert cues and all(c.timing in ("audio", "estimate") for c in cues)


def test_measured_times_never_run_past_the_placed_clip(tmp_path):
    wav = _wav(tmp_path / "seg.wav")
    _measured(wav)
    got = engine.measured_timings(TEXT, wav, 1.0, offset=0.0)
    assert max(w.end for w in got) <= 1.0


def test_scene_cuts_use_the_measured_word_times(tmp_path):
    wav = _wav(tmp_path / "seg.wav")
    _measured(wav)
    ws = beats.words_for([{"text": TEXT, "path": str(wav), "duration": 2.0, "start": 1.0, "segment_id": "s1"}])
    assert ws[0].start == 1.1 and ws[-1].start == 2.35
    assert all(getattr(w, "segment_id") == "s1" for w in ws)


# ---------------------------------------------------------------------------------------------- bounded retries
def _fake_db(monkeypatch, takes):
    """takes: seg id -> current take dict. Snapshots and restores work on it like the database would."""
    monkeypatch.setattr(segments_service, "_snapshot", lambda sid: dict(takes[sid]))
    monkeypatch.setattr(segments_service, "_restore", lambda sid, snap: takes.__setitem__(sid, dict(snap)))
    dropped = []
    monkeypatch.setattr(segments_service, "_drop_take", lambda pid, rej, kept: dropped.append(rej["path"]))
    monkeypatch.setattr(segments_service, "log_activity", lambda *a, **k: None)
    return dropped


def _rep(verdict, errors):
    return {"verdict": verdict, "reasons": [f"{errors} wrong"], "whisper": {"errors": errors}}


def test_a_failed_clip_is_made_again_only_once_and_the_better_take_is_kept(monkeypatch):
    takes = {"a": {"path": "a1"}, "b": {"path": "b1"}}
    _fake_db(monkeypatch, takes)
    asked = []

    def regenerate(ids):
        asked.append(list(ids))
        for sid in ids:
            takes[sid] = {"path": takes[sid]["path"][0] + "2"}
    monkeypatch.setattr(segments_service, "verify", lambda pid, ids: {sid: _rep("fail", 1) for sid in ids})
    out = segments_service.retry_failed("p", {"a": _rep("fail", 3), "b": _rep("pass", 0)}, regenerate)
    assert asked == [["a"]]                                       # only the failed clip, and only once
    assert takes["a"]["path"] == "a2" and out["a"]["whisper"]["errors"] == 1   # fewer errors: the new take stays
    assert out["b"]["verdict"] == "pass"


def test_a_worse_retake_is_thrown_away_and_the_first_take_restored(monkeypatch):
    takes = {"a": {"path": "a1"}}
    dropped = _fake_db(monkeypatch, takes)
    monkeypatch.setattr(segments_service, "verify", lambda pid, ids: {sid: _rep("fail", 5) for sid in ids})

    def regenerate(ids):
        takes["a"] = {"path": "a2"}
    out = segments_service.retry_failed("p", {"a": _rep("fail", 2)}, regenerate)
    assert takes["a"]["path"] == "a1" and out["a"]["whisper"]["errors"] == 2
    assert dropped == ["a2"]                                      # the rejected take's files are removed


def test_a_retake_that_cannot_be_made_leaves_the_first_take(monkeypatch):
    takes = {"a": {"path": "a1"}}
    _fake_db(monkeypatch, takes)

    def regenerate(ids):
        takes["a"] = {"path": "half"}
        raise RuntimeError("quota")
    out = segments_service.retry_failed("p", {"a": _rep("fail", 2)}, regenerate)
    assert takes["a"]["path"] == "a1" and out["a"]["verdict"] == "fail"


def test_no_retry_when_every_clip_passed(monkeypatch):
    _fake_db(monkeypatch, {})
    called = []
    out = segments_service.retry_failed("p", {"a": _rep("pass", 0)}, lambda ids: called.append(ids))
    assert not called and out["a"]["verdict"] == "pass"
    assert segments_service.MAX_VOICE_RETRIES == 1


# ---------------------------------------------------------------------------------------------- the narration job
from tests.test_kokoro import _wav as _tts_wav, client, fakes  # noqa: E402,F401 - fixtures
from tests.test_e2e import H, ok, wait  # noqa: E402
from tests.test_orpheus import _project  # noqa: E402


def test_the_narration_job_checks_every_clip_and_retries_a_wrong_one_once(client, fakes, monkeypatch):  # noqa: F811
    from backend.providers import orpheus_tts
    made = []

    def orp(self, text, gemini_voice=None, timeout=60.0):
        made.append(text)
        return {"wav": _tts_wav(text), "model": orpheus_tts.MODEL_ID, "voice": orpheus_tts.voice_for(gemini_voice),
                "mime": "audio/wav"}
    rounds = []

    def check(items, use_whisper=True, purpose="speech_check"):
        rounds.append([it["text"] for it in items])
        bad = "Bats hear the echo." if len(rounds) == 1 else None
        return [{"verdict": "fail" if it["text"] == bad else "pass", "reasons": ["missing 'echo'"] if it["text"] == bad else [],
                 "whisper": {"errors": 1 if it["text"] == bad else 0, "wer": 0.0, "issues": []},
                 "words": [], "aligner": {"mean_score": 0.9}} for it in items]
    monkeypatch.setattr(orpheus_tts, "fits", lambda texts: True)
    monkeypatch.setattr(orpheus_tts.OrpheusTTS, "synthesize", orp)
    monkeypatch.setattr(speech_check, "check_clips", check)
    lines = ["Bats call into the dark.", "Bats hear the echo.", "The echo maps the room.", "Moths can jam it.",
             "Some moths click back.", "Follow for more animal engineering."]
    pid = _project(client, "Bat sonar", lines)
    j = wait(client, ok(client.post(f"/api/projects/{pid}/segments/generate-all", json={}, headers=H))["id"])
    assert j["state"] == "COMPLETED", j
    sc = j["result"]["speech_check"]
    assert sc["checked"] == 6 and sc["verdicts"] == {"pass": 6} and not sc["failed"]
    assert len(rounds) == 2 and rounds[1] == ["Bats hear the echo."]      # one batched check, one retry of one clip
    assert made.count("Bats hear the echo.") == 2 and len(made) == 7
    segs = ok(client.get(f"/api/projects/{pid}/segments"))
    assert all(s["status"] == "generated" for s in segs)
    assert all((s.get("validation") or {}).get("speech", {}).get("verdict") == "pass" for s in segs)
