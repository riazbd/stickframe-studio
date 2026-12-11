"""Live provider checks. Skipped unless STICKFRAME_LIVE=1. They use the keys already saved in
Windows Credential Manager, make one tiny request each, and print nothing secret.

Run:  set STICKFRAME_LIVE=1 && set STICKFRAME_LIVE_TTS=1 && .venv\\Scripts\\python -m pytest tests/live -m live -s
"""
import os

import pytest

pytestmark = [pytest.mark.live, pytest.mark.skipif(os.environ.get("STICKFRAME_LIVE") != "1", reason="set STICKFRAME_LIVE=1 to run")]


@pytest.fixture(autouse=True, scope="module")
def real_keyring():
    """Live tests read the real Windows Credential Manager entries, then restore test isolation."""
    old = os.environ.pop("STICKFRAME_TEST_SECRETS", None)
    yield
    if old is not None:
        os.environ["STICKFRAME_TEST_SECRETS"] = old


@pytest.mark.parametrize("pid", ["nvidia", "openrouter", "cloudflare"])
def test_text_provider_connection(pid):
    from backend.providers import service
    res = service.test_provider(pid)
    if res.get("status") == "not_configured":
        pytest.skip(f"{pid}: no key saved")
    assert res["ok"], res.get("message")


def test_gemini_tts_tiny():
    from backend.providers import gemini_tts
    from backend.database.repo import set_setting
    # Tests run on a throwaway database, so the consent saved in the app is not visible here.
    # Setting STICKFRAME_LIVE_TTS=1 is the explicit consent to send this one test sentence to Gemini.
    if os.environ.get("STICKFRAME_LIVE_TTS") != "1":
        pytest.skip("set STICKFRAME_LIVE_TTS=1 to send one test sentence to Gemini (free-tier data notice applies)")
    set_setting("gemini_tts_consent", True)
    res = gemini_tts.GeminiTTS().synthesize("Testing one two.", "Kore")
    assert res["wav"][:4] == b"RIFF"
