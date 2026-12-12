from backend.providers.service import _small


def test_light_models_write_after_large_ones():
    assert _small("gemini-3.5-flash-lite") and _small("llama-3.1-8b-instant") and _small("openai/gpt-oss-20b")
    assert not _small("gemini-3.8-flash") and not _small("openai/gpt-oss-120b") and not _small("llama-3.3-70b-versatile")
