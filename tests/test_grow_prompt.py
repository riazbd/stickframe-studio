from backend.content import engine


def test_short_grows_by_story_not_by_facts():
    short = engine._grow_ideas("YouTube Short")
    assert "surprising detail" not in short and "numbers" not in short
    assert "react" in short
    assert "worked example" in engine._grow_ideas("long-form explainer video")


def test_grow_prompt_forbids_invented_facts(monkeypatch):
    seen = {}

    def fake_ask(prompt, *a, **k):
        seen["p"] = prompt
        raise engine.GenerationFailed("stop", [])
    monkeypatch.setattr(engine, "_ask_json", fake_ask)
    doc = engine.ScriptDoc.model_validate({"title": "The fridge test", "hook": "She opens the fridge.", "language": "en", "segments": [
        {"id": "seg_001", "text": "She opens the fridge.", "beat": "hook"}]})
    try:
        engine.expand_script(doc, 100, 140, "warm", "YouTube Short")
    except engine.GenerationFailed:
        pass
    assert "Never invent a study" in seen["p"] and "Worked example:" in seen["p"]
