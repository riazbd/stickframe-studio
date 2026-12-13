"""Groq Orpheus voice between Gemini and Kokoro (owner, 2026-12-13: "Add it")."""
import io
import json
import wave

import httpx
import numpy as np
import pytest

from backend.providers import http, orpheus_tts
from backend.providers.base import BlockedByPolicy, QuotaExhausted
from tests.test_kokoro import _owl_doc, _wav, client, fakes  # noqa: F401 - fixtures
from tests.test_e2e import H, ok, wait


def test_lines_are_cut_under_groqs_200_characters_at_natural_breaks():
    line = ("You leave a slightly bigger tip tonight. The server nods, eyes the tip, and gives a quick, appreciative "
            "smile. Next Friday, the place is packed, the host spots you across the room, skips the long line that "
            "snakes out the door, and seats you in the corner booth by the window.")
    pieces = orpheus_tts.chunks(line)
    assert all(len(p) <= 200 for p in pieces) and len(pieces) == 2
    assert " ".join(pieces).replace("  ", " ") == line
    assert pieces[0].endswith("smile.")  # whole sentences share a request
    long = "word " * 120
    assert all(len(p) <= 200 for p in orpheus_tts.chunks(long))


def test_puck_is_read_by_a_male_orpheus_voice():
    assert orpheus_tts.voice_for("Puck") == "daniel" and orpheus_tts.voice_for("Kore") == "hannah"


def _riff(n=2400, sr=24000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.sin(np.arange(n) / 9.0) * 8000).astype("<i2").tobytes())
    return buf.getvalue()


def _project(c, title, lines):
    pid = ok(c.post("/api/projects", json={"name": title, "format": "short", "style_id": "B1"}, headers=H))["id"]
    sc = ok(c.post(f"/api/projects/{pid}/script", json={"doc": _owl_doc(title, lines)}, headers=H))
    ok(c.post(f"/api/projects/{pid}/script/{sc['id']}/approve", headers=H))
    return pid


@pytest.fixture
def groq_key(monkeypatch):
    monkeypatch.setattr(orpheus_tts.secrets, "get_secret", lambda name: "gsk_test_key_1234567890" if name == "GROQ_API_KEY" else None)


def test_pieces_are_joined_and_counted(client, groq_key):  # noqa: F811
    seen = []

    def handler(req: httpx.Request):
        body = json.loads(req.content)
        seen.append(body)
        assert req.url.path.endswith("/audio/speech") and req.headers["authorization"].startswith("Bearer ")
        return httpx.Response(200, content=_riff())

    http.set_transport(httpx.MockTransport(handler))
    try:
        res = orpheus_tts.OrpheusTTS().synthesize("One short line. " + "Another sentence that runs on, " * 8, "Puck")
    finally:
        http.set_transport(None)
    assert len(seen) >= 2 and all(b["model"] == orpheus_tts.MODEL_ID and b["voice"] == "daniel" for b in seen)
    with wave.open(io.BytesIO(res["wav"])) as w:
        assert w.getnframes() > 2400 * len(seen)  # every piece plus the breaths between them


def test_terms_refusal_stops_orpheus_for_the_day(client, groq_key):  # noqa: F811
    def handler(req):
        return httpx.Response(400, json={"error": {"message": "The model requires terms acceptance. Please accept the terms."}})

    http.set_transport(httpx.MockTransport(handler))
    try:
        with pytest.raises(BlockedByPolicy):
            orpheus_tts.OrpheusTTS().synthesize("Hello there.", "Puck")
    finally:
        http.set_transport(None)
    assert orpheus_tts.refused_today() and not orpheus_tts.fits(["Hello."])
    # an hour later it is tried again: the owner may have accepted the terms meanwhile
    from datetime import timedelta

    from backend.database.db import session_scope
    from backend.database.models import ProviderUsage
    with session_scope() as s:
        for row in s.query(ProviderUsage).filter(ProviderUsage.provider_id == orpheus_tts.PROVIDER):
            row.ts = row.ts - timedelta(seconds=orpheus_tts.TERMS_RETRY_S + 5)
    assert not orpheus_tts.refused_today()


def test_a_long_video_that_does_not_fit_the_day_is_not_started(groq_key, monkeypatch):
    monkeypatch.setattr(orpheus_tts, "refused_today", lambda: False)
    monkeypatch.setattr(orpheus_tts.quota, "usage_today", lambda p: {"requests": 60, "tokens_in": 1000, "last_minute": 0,
                                                                      "daily_quota_spent": False})
    assert orpheus_tts.fits(["A short line."] * 5)
    assert not orpheus_tts.fits(["A line of narration that goes on for a while, " * 4] * 40)


def test_gemini_quota_moves_the_whole_video_to_orpheus(client, fakes, monkeypatch):  # noqa: F811
    calls = {"n": 0}

    def orp(self, text, gemini_voice=None, timeout=60.0):
        calls["n"] += 1
        return {"wav": _wav(text), "model": orpheus_tts.MODEL_ID, "voice": orpheus_tts.voice_for(gemini_voice), "mime": "audio/wav"}

    monkeypatch.setattr(orpheus_tts, "fits", lambda texts: True)
    monkeypatch.setattr(orpheus_tts.OrpheusTTS, "synthesize", orp)
    c = client
    pid = _project(c, "Gecko feet", ["Geckos walk up glass without any glue.", "Their toes carry millions of tiny hairs.",
                                     "Each hair splits into even finer tips.", "The tips get so close that atoms pull them in.",
                                     "Peel the toe at an angle and it lets go.", "Follow for more animal engineering."])
    j = wait(c, ok(c.post(f"/api/projects/{pid}/segments/generate-all", json={}, headers=H))["id"])
    assert j["state"] == "COMPLETED" and "Orpheus" in j["result"]["fallback"], j
    assert [s["source"] for s in ok(c.get(f"/api/projects/{pid}/segments"))] == ["orpheus"] * 6
    assert calls["n"] == 6 and fakes["kokoro"] == 0


def test_orpheus_failing_partway_gives_the_whole_video_to_kokoro(client, fakes, monkeypatch):  # noqa: F811
    calls = {"n": 0}

    def orp(self, text, gemini_voice=None, timeout=60.0):
        calls["n"] += 1
        if calls["n"] > 3:
            raise QuotaExhausted("Rate limit reached on requests per day (RPD)", provider="groq_tts")
        return {"wav": _wav(text), "model": orpheus_tts.MODEL_ID, "voice": "daniel", "mime": "audio/wav"}

    monkeypatch.setattr(orpheus_tts, "fits", lambda texts: True)
    monkeypatch.setattr(orpheus_tts.OrpheusTTS, "synthesize", orp)
    c = client
    pid = _project(c, "Cat whiskers", ["A cat's whiskers are as wide as its body.", "They tell it whether a gap is wide enough.",
                                       "Each one sits in a nest of nerves.", "Even a breath of air moves them.",
                                       "In the dark they map the room by touch.", "Follow for more animal senses."])
    j = wait(c, ok(c.post(f"/api/projects/{pid}/segments/generate-all", json={}, headers=H))["id"])
    assert j["state"] == "COMPLETED" and not j["result"]["failed"], j
    assert [s["source"] for s in ok(c.get(f"/api/projects/{pid}/segments"))] == ["kokoro"] * 6


def test_a_day_of_orpheus_holds_about_four_shorts():
    """Groq counts about a token a character: about four 150-word Shorts fit a day, not twelve."""
    short = ["Five dollars a day feels like nothing at all to most people."] * 14  # about 150 words, 850 characters
    req, tok = orpheus_tts.cost(short)
    assert 800 <= tok <= 900
    assert 3 * tok <= orpheus_tts.TOKENS_PER_DAY < 5 * tok
