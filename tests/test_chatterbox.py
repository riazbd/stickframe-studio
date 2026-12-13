"""Chatterbox on Kaggle's free GPU (owner, 2026-12-13: "no gemini tts. first orpheus, then chatterbox and then others")."""
import pytest

from backend.providers import chatterbox_tts, orpheus_tts
from tests.test_e2e import H, ok, wait
from tests.test_kokoro import _wav, client, fakes  # noqa: F401 - fixtures
from tests.test_orpheus import _project

LINES = ["An octopus has three hearts.", "Two pump blood through the gills.", "The third feeds the rest of the body.",
         "That one stops while the octopus swims.", "So it would rather crawl than swim.", "Follow for more ocean oddities."]
LINES2 = ["A snail can sleep for three years.", "It seals its shell with dried slime.", "Rain wakes it up again.",
          "It eats almost anything green.", "Its teeth are made of iron.", "Follow for more garden secrets."]


def test_a_video_orpheus_cannot_fit_today_goes_whole_to_chatterbox(client, fakes, monkeypatch):  # noqa: F811
    seen = {}

    def narrate(lines, gemini_voice):
        seen["lines"] = list(lines)
        return {"wavs": [_wav(t) for t in lines], "model": chatterbox_tts.MODEL_ID, "voice": "follows Puck",
                "wall_s": 300.0, "pip_s": 190.0, "load_s": 40.0}

    monkeypatch.setattr(chatterbox_tts, "enabled", lambda: True)
    monkeypatch.setattr(chatterbox_tts, "narrate", narrate)
    monkeypatch.setattr(orpheus_tts, "fits", lambda texts: False)
    pid = _project(client, "Octopus hearts", LINES)
    j = wait(client, ok(client.post(f"/api/projects/{pid}/segments/generate-all", json={}, headers=H))["id"])
    assert j["state"] == "COMPLETED" and "Chatterbox" in j["result"]["fallback"], j
    assert [s["source"] for s in ok(client.get(f"/api/projects/{pid}/segments"))] == ["chatterbox"] * 6
    assert len(seen["lines"]) == 6 and fakes["kokoro"] == 0  # one Kaggle run for the whole video


def test_orpheus_stopping_partway_hands_the_whole_video_to_chatterbox_then_kokoro(client, fakes, monkeypatch):  # noqa: F811
    from backend.providers.base import QuotaExhausted
    calls = {"orp": 0, "cbx": 0}

    def orp(self, text, gemini_voice=None, timeout=60.0):
        calls["orp"] += 1
        if calls["orp"] > 2:
            raise QuotaExhausted("Rate limit reached on requests per day (RPD)", provider="groq_tts")
        return {"wav": _wav(text), "model": orpheus_tts.MODEL_ID, "voice": "daniel", "mime": "audio/wav"}

    def narrate(lines, gemini_voice):
        calls["cbx"] += 1
        raise chatterbox_tts.ChatterboxUnavailable("Kaggle had no free GPU for 15 minutes")

    monkeypatch.setattr(orpheus_tts, "fits", lambda texts: True)
    monkeypatch.setattr(orpheus_tts.OrpheusTTS, "synthesize", orp)
    monkeypatch.setattr(chatterbox_tts, "enabled", lambda: True)
    monkeypatch.setattr(chatterbox_tts, "narrate", narrate)
    pid = _project(client, "Snail sleep", LINES2)
    j = wait(client, ok(client.post(f"/api/projects/{pid}/segments/generate-all", json={}, headers=H))["id"])
    assert j["state"] == "COMPLETED" and not j["result"]["failed"], j
    assert calls["cbx"] == 1 and "Kokoro" in j["result"]["fallback"]
    assert [s["source"] for s in ok(client.get(f"/api/projects/{pid}/segments"))] == ["kokoro"] * 6


def test_a_male_voice_is_not_read_in_chatterboxs_own_womans_voice(monkeypatch):
    monkeypatch.setattr(chatterbox_tts, "enabled", lambda: True)
    monkeypatch.setattr(chatterbox_tts, "reference_clip", lambda v: None)
    with pytest.raises(chatterbox_tts.ChatterboxUnavailable, match="Puck"):
        chatterbox_tts.narrate(["Hello there."], "Puck")


def test_the_kaggle_script_carries_the_lines_and_the_voice_to_follow():
    src = chatterbox_tts.build_source(["One.", "Two."], b"RIFFfake")
    assert "@@" not in src and "audio_prompt_path=prompt" in src and "torchvision==0.21.0" in src
    long = "A sentence that keeps going on. " * 20
    assert all(len(p) <= chatterbox_tts.MAX_CHUNK for p in chatterbox_tts.pieces(long))


def test_the_voice_to_follow_is_asked_of_orpheus_once_and_kept(client, monkeypatch):  # noqa: F811
    import numpy as np
    calls = {"n": 0}

    def orp(self, text, gemini_voice=None, timeout=60.0):
        calls["n"] += 1
        t = np.arange(int(6 * 24000)) / 24000
        x = (0.3 * np.sin(2 * np.pi * 180 * t) * 32767).astype("<i2")
        return {"wav": chatterbox_tts._wav(x.astype(np.float32) / 32767), "model": orpheus_tts.MODEL_ID, "voice": "daniel"}

    monkeypatch.setattr(orpheus_tts, "enabled", lambda: True)
    monkeypatch.setattr(orpheus_tts.OrpheusTTS, "synthesize", orp)
    a = chatterbox_tts.reference_clip("Fenrir")
    b = chatterbox_tts.reference_clip("Fenrir")
    assert a and a == b and calls["n"] == 1


def test_the_agency_accepts_every_voice_the_studio_narrates_with():
    """2026-12-13: the first Short narrated by Orpheus was failed as 'narration missing'."""
    from agency.factory import NARRATED
    assert {"orpheus", "chatterbox", "kokoro"} <= set(NARRATED) and "synthetic-test" not in NARRATED
