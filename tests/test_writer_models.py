"""2026-12-12: scripts came from a weak free model; Gemini (free tier) and the other strong free writers go first."""
import types

from backend.providers import service, text_providers
from backend.providers.base import ChatRequest, RateLimited


def test_writing_purposes_are_recognised():
    assert service.is_writing("script:chapter") and service.is_writing("agency") and service.is_writing("topics")
    assert service.is_writing("storyboard") and not service.is_writing("vision") and not service.is_writing("tts")
    assert service.WRITER_ORDER[0] == "gemini_text"


def test_gemini_text_maps_a_spent_model_to_rate_limited_and_reads_text(monkeypatch):
    p = text_providers.GeminiTextProvider()

    class Err(Exception):
        code = 429

    class Models:
        def __init__(self, fail):
            self.fail = fail

        def generate_content(self, model, contents, config):
            if self.fail:
                raise Err("429 RESOURCE_EXHAUSTED GenerateRequestsPerDayPerProjectPerModel-FreeTier")
            assert config.response_mime_type == "application/json" and config.system_instruction == "be json"
            assert config.max_output_tokens == 50 + text_providers.THINK_ROOM and config.thinking_config.thinking_level
            return types.SimpleNamespace(text='{"ok": 1}', usage_metadata=types.SimpleNamespace(prompt_token_count=5,
                                                                                               candidates_token_count=3))

    from google.genai import types as gtypes
    req = ChatRequest(messages=[{"role": "system", "content": "be json"}, {"role": "user", "content": "hi"}],
                      max_tokens=50, temperature=0.2, json_mode=True, purpose="script")
    monkeypatch.setattr(p, "_genai", lambda: (types.SimpleNamespace(models=Models(False)), gtypes))
    r = p.chat({"model_id": "gemini-3.8-flash"}, req)
    assert r.text == '{"ok": 1}' and r.tokens_in == 5 and r.provider == "gemini_text"
    monkeypatch.setattr(p, "_genai", lambda: (types.SimpleNamespace(models=Models(True)), gtypes))
    try:
        p.chat({"model_id": "gemini-3.8-flash"}, req)
        raise AssertionError("should raise")
    except RateLimited:
        pass


def test_only_free_gemini_text_models_are_seeded():
    from backend.providers.model_catalog import GEMINI_TEXT_MODELS
    ids = [m["model_id"] for m in GEMINI_TEXT_MODELS]
    assert ids[0] == "gemini-3.8-flash" and not any("pro" in i for i in ids)
    assert all(m["status"] == "VERIFIED_FREE" and m["last_verified"] for m in GEMINI_TEXT_MODELS)


def test_groq_keeps_each_request_under_its_free_token_minute_and_quiets_reasoning():
    p = text_providers.GroqProvider()
    req = ChatRequest(messages=[{"role": "user", "content": "x" * 6000}], max_tokens=14000, temperature=0.7,
                      json_mode=True, purpose="script")
    b = p.body("openai/gpt-oss-120b", req)
    assert b["max_tokens"] + 6000 // 3 <= p.TPM and b["reasoning_effort"] == "low"
    assert "reasoning_effort" not in p.body("qwen/qwen3.8-27b", req)
    assert service.WRITER_ORDER.index("groq") == 1


def test_groq_models_are_seeded_as_free_with_limits():
    from backend.providers.model_catalog import GROQ_MODELS
    assert [m["model_id"] for m in GROQ_MODELS][0] == "openai/gpt-oss-120b"
    assert all(m["status"] == "FREE_WITH_LIMITS" for m in GROQ_MODELS)


def test_a_broken_answer_gets_one_fresh_try_from_another_model(monkeypatch):
    from backend.content import engine
    from backend.providers.base import ChatResult
    calls = []

    def fake(req, prefer=None, timeout=None, avoid=None):
        calls.append(avoid)
        if len(calls) < 3:
            return ChatResult('{"a": ', "gemini_text", "m1")
        return ChatResult('{"a": 1}', "groq", "m2")
    monkeypatch.setattr(engine, "complete", fake)
    data, res = engine._ask_json("p", "script", 500)
    assert data == {"a": 1} and res.provider == "groq" and ("gemini_text", "m1") in calls[2]
