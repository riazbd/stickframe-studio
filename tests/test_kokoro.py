"""Kokoro local narration fallback: a whole project switches when Gemini's daily quota is spent."""
import threading

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.audio import narration
from backend.database.repo import set_setting
from backend.providers import gemini_tts, kokoro_tts
from backend.providers.base import QuotaExhausted
from tests.scripts import SCRIPTS
from tests.test_e2e import H, ok, wait


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(start_workers=True)) as c:
        yield c


def _wav(text):
    return kokoro_tts._wav_bytes(narration.synthetic_test_voice(text, "k").astype(np.float32), 48000)


@pytest.fixture
def fakes(monkeypatch):
    calls = {"gemini": 0, "kokoro": 0}
    lock = threading.Lock()

    def gem(self, text, voice, model=None, delivery=None, **kw):
        with lock:
            calls["gemini"] += 1
            n = calls["gemini"]
        if n > 2:
            raise QuotaExhausted("Gemini free-tier daily quota exhausted: limit 10 requests per day", provider="gemini")
        return {"wav": _wav(text), "model": "gemini-3.8-flash-tts", "voice": voice, "latency_ms": 1, "mime": "audio/wav"}

    def kok(self, text, voice=None, speed=1.0):
        with lock:
            calls["kokoro"] += 1
        return {"wav": _wav(text), "model": kokoro_tts.MODEL_ID, "voice": kokoro_tts.voice_for(voice), "latency_ms": 1,
                "mime": "audio/wav"}

    monkeypatch.setattr(gemini_tts.GeminiTTS, "synthesize", gem)
    monkeypatch.setattr(kokoro_tts.KokoroTTS, "synthesize", kok)
    monkeypatch.setattr(kokoro_tts, "status", lambda: {"ready": True, "detail": "test"})
    yield calls
    set_setting("tts_fallback_kokoro", True)


def _project(c, topic):
    doc = SCRIPTS[topic]
    pid = ok(c.post("/api/projects", json={"name": f"Kokoro {topic}", "format": "short", "style_id": "B1"}, headers=H))["id"]
    sc = ok(c.post(f"/api/projects/{pid}/script", json={"doc": doc}, headers=H))
    ok(c.post(f"/api/projects/{pid}/script/{sc['id']}/approve", headers=H))
    return pid


def test_quota_switches_whole_video_to_kokoro(client, fakes):
    c = client
    pid = _project(c, "tea")
    j = wait(c, ok(c.post(f"/api/projects/{pid}/segments/generate-all", json={}, headers=H))["id"])
    assert j["state"] == "COMPLETED", j
    assert j["result"]["fallback"] and not j["result"]["stopped"] and not j["result"]["failed"]
    segs = ok(c.get(f"/api/projects/{pid}/segments"))
    # the two segments Gemini voiced before the quota ran out were re-voiced: one voice per video
    assert [s["source"] for s in segs] == ["kokoro"] * 6
    assert fakes["kokoro"] == 6
    # later single-segment generation stays on Kokoro and never calls Gemini
    before = fakes["gemini"]
    ok(c.post(f"/api/projects/{pid}/segments/{segs[0]['id']}/generate", json={}, headers=H))
    assert fakes["gemini"] == before and fakes["kokoro"] == 7


def test_fallback_off_stops(client, fakes):
    c = client
    set_setting("tts_fallback_kokoro", False)
    pid = _project(c, "kite")
    j = wait(c, ok(c.post(f"/api/projects/{pid}/segments/generate-all", json={}, headers=H))["id"])
    assert j["result"]["stopped"] and not j["result"]["fallback"] and fakes["kokoro"] == 0


def test_text_and_voice_mapping():
    assert kokoro_tts.clean_text("Wait <short pause> what? <laugh> Yes <long pause> done.") == "Wait, what? Yes. done."
    assert kokoro_tts.voice_for("Zephyr") == "af_heart" and kokoro_tts.voice_for("Charon") == "am_michael"
    # namesakes keep the same voice when Gemini runs out (owner: Puck on both)
    assert kokoro_tts.voice_for("Puck") == "am_puck" and kokoro_tts.voice_for("Kore") == "af_kore"
    assert kokoro_tts.voice_for(None) == "af_heart"


@pytest.mark.skipif(not kokoro_tts.status()["ready"], reason="Kokoro model files not installed")
def test_real_kokoro_speaks():
    res = kokoro_tts.KokoroTTS().synthesize("Hello there.", "Kore")
    assert res["wav"][:4] == b"RIFF" and len(res["wav"]) > 24000


def test_gemini_quota_day_follows_googles_reset(monkeypatch):
    # Google's 429 at 04:27 UTC said "retry in 3h32m": the free quota resets at midnight Pacific, 2 PM Dhaka
    from datetime import datetime, timezone
    from backend.providers import quota
    fixed = datetime(2026, 12, 12, 4, 30, tzinfo=timezone.utc)
    real = quota._now
    monkeypatch.setattr(quota, "_now", lambda p: real(p).fromtimestamp(fixed.timestamp(), real(p).tzinfo))
    assert quota.day_start("gemini") == datetime(2026, 12, 11, 8, 0)
    assert quota.next_reset("gemini") == datetime(2026, 12, 12, 8, 0)
    assert quota.reset_note("gemini") == "Resets 08:00 UTC (2 PM Dhaka)."
    assert quota.day_start("openrouter") == datetime(2026, 12, 12, 0, 0)  # others keep the UTC day


def test_gemini_not_asked_again_after_its_daily_quota(client):
    from datetime import timedelta
    from sqlalchemy import delete, update
    from backend.database.db import session_scope
    from backend.database.models import ProviderUsage
    from backend.providers import quota
    try:
        quota.check_allowed("gemini")
        quota.record("gemini", "gemini-3.8-flash-tts", False, 429, error="Gemini free-tier daily quota exhausted: 10 per day")
        with pytest.raises(QuotaExhausted, match="not asking again"):
            quota.check_allowed("gemini")  # straight to Kokoro: no wasted request
        quota.check_allowed("openrouter")  # only Gemini stops
        with session_scope() as s:  # yesterday's (Pacific) refusal no longer counts after the reset
            s.execute(update(ProviderUsage).where(ProviderUsage.provider_id == "gemini", ProviderUsage.ok.is_(False))
                      .values(ts=quota.day_start("gemini") - timedelta(minutes=1)))
        quota.check_allowed("gemini")
    finally:
        with session_scope() as s:
            s.execute(delete(ProviderUsage).where(ProviderUsage.provider_id == "gemini", ProviderUsage.status_code == 429))


def test_per_minute_limit_waits_and_keeps_gemini(client, monkeypatch):
    """Gemini's free tier allows 3 requests a minute: a long video failed every line after the sixth. The batch waits
    the minute out and asks again, and the video keeps one Gemini voice."""
    from backend.jobs import handlers
    from backend.providers.base import RateLimited
    state = {"n": 0, "slept": []}

    def gem(self, text, voice, model=None, delivery=None, **kw):
        state["n"] += 1
        if state["n"] % 2 == 0:
            raise RateLimited("Gemini rate limit: 429 limit: 3 requests per minute. Please retry in 18s.", provider="gemini")
        return {"wav": _wav(text), "model": "gemini-3.8-flash-tts", "voice": voice, "latency_ms": 1, "mime": "audio/wav"}

    monkeypatch.setattr(gemini_tts.GeminiTTS, "synthesize", gem)
    monkeypatch.setattr(handlers, "_sleep_checked", lambda ctx, s: state["slept"].append(s))
    c = client
    import copy
    doc = copy.deepcopy(SCRIPTS["tea"])  # a script of its own: the originality check refuses a second copy of "tea"
    lines = ["Owls turn their heads almost all the way round.", "Their eyes are fixed tubes, so the neck does the looking.",
             "Extra blood pools in the neck to keep the brain fed.", "Special bones let the arteries bend without pinching.",
             "So a full twist costs an owl nothing at all.", "Follow for more animal engineering."]
    for seg, line in zip(doc["segments"], lines):
        seg["text"] = line
    doc["title"], doc["hook"] = "Owl necks", lines[0]
    pid = ok(c.post("/api/projects", json={"name": "Rate limit owls", "format": "short", "style_id": "B1"}, headers=H))["id"]
    sc = ok(c.post(f"/api/projects/{pid}/script", json={"doc": doc}, headers=H))
    ok(c.post(f"/api/projects/{pid}/script/{sc['id']}/approve", headers=H))
    j = wait(c, ok(c.post(f"/api/projects/{pid}/segments/generate-all", json={}, headers=H))["id"])
    assert j["state"] == "COMPLETED", j
    assert not j["result"]["failed"] and not j["result"]["fallback"], j["result"]
    assert [s["source"] for s in ok(c.get(f"/api/projects/{pid}/segments"))] == ["gemini"] * 6
    assert state["slept"] and all(s == 20.0 for s in state["slept"])


def test_rate_limit_pause_reads_the_providers_hint():
    from backend.jobs.handlers import rate_limit_pause
    from backend.providers.base import RateLimited
    assert rate_limit_pause(RateLimited("Please retry in 18s or upgrade")) == 20.0
    assert rate_limit_pause(RateLimited("Local per-minute limit reached (8/min)", retry_after=20)) == 22.0
    assert rate_limit_pause(RateLimited("no hint")) == 23.0
