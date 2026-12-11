"""Gemini TTS with a fake client: consent gate, model allow-list, audio conversion, quota."""
import base64
import struct

import pytest

from backend.core import secrets
from backend.database.repo import set_setting
from backend.providers import gemini_tts
from backend.providers.base import BlockedByPolicy, QuotaExhausted


def pcm(seconds=0.5, rate=24000):
    import math
    n = int(seconds * rate)
    return b"".join(struct.pack("<h", int(8000 * math.sin(i / 8))) for i in range(n))


class FakeInteractions:
    def __init__(self):
        self.calls = []

    def create(self, timeout=None, **body):
        self.calls.append(body)
        return {"id": "int_1", "output_audio": {"data": base64.b64encode(pcm()).decode(), "mime_type": "audio/L16;codec=pcm;rate=24000"},
                "usage": {"total_input_tokens": 12, "total_output_tokens": 300}}


class FakeClient:
    def __init__(self):
        self.interactions = FakeInteractions()


@pytest.fixture
def fake():
    c = FakeClient()
    secrets.set_secret("GEMINI_API_KEY", "AIzaTEST-not-a-real-key")
    gemini_tts.set_client_factory(lambda key: c)
    set_setting("gemini_limits", {"requests_per_day": 80, "requests_per_minute": 8, "concurrency": 1})
    yield c
    gemini_tts.set_client_factory(None)
    secrets.delete_secret("GEMINI_API_KEY")
    set_setting("gemini_tts_consent", False)


def test_consent_required(fake):
    set_setting("gemini_tts_consent", False)
    with pytest.raises(BlockedByPolicy):
        gemini_tts.GeminiTTS().synthesize("Hello there.", "Kore")
    assert not fake.interactions.calls


def test_synthesize_returns_wav(fake):
    set_setting("gemini_tts_consent", True)
    res = gemini_tts.GeminiTTS().synthesize("Hello there.", "Kore", delivery="calm")
    assert res["wav"][:4] == b"RIFF"
    body = fake.interactions.calls[-1]
    assert body["model"] in gemini_tts.ALLOWED_MODELS
    assert body["generation_config"]["speech_config"][0]["voice"] == "Kore"
    assert body["input"][0]["content"][0]["annotations"][0]["style"] == "calm"


def test_unlisted_model_blocked(fake):
    set_setting("gemini_tts_consent", True)
    with pytest.raises(BlockedByPolicy):
        gemini_tts.GeminiTTS().synthesize("Hi.", "Kore", model="gemini-ultra-paid-tts")


def test_quota_enforced(fake):
    set_setting("gemini_tts_consent", True)
    set_setting("gemini_limits", {"requests_per_day": 0, "requests_per_minute": 8, "concurrency": 1})
    with pytest.raises(QuotaExhausted):
        gemini_tts.GeminiTTS().synthesize("Hi.", "Kore")


def test_hung_call_times_out(fake, monkeypatch):
    """A call that never returns must fail on a wall-clock deadline, not hang the render."""
    import threading
    import time
    from backend.providers.base import ProviderTimeout
    gate = threading.Event()
    monkeypatch.setattr(fake.interactions, "create", lambda timeout=None, **body: gate.wait(30))
    set_setting("gemini_tts_consent", True)
    t0 = time.perf_counter()
    try:
        with pytest.raises(ProviderTimeout):
            gemini_tts.GeminiTTS().synthesize("Hello again.", "Kore", timeout=0.2)
    finally:
        gate.set()
    assert time.perf_counter() - t0 < 10
