"""The automatically selected narration voice and its per-style settings (owner 2026-12-15: "Select the best overall
voice configuration automatically... while preserving voice identity")."""
import base64
import json
import re
import zlib
from pathlib import Path

import pytest

from backend.audio import narration_style, voice_selection
from backend.providers import chatterbox_tts
from tests.test_e2e import H, ok, wait
from tests.test_kokoro import _wav, client, fakes  # noqa: F401 - fixtures
from tests.test_orpheus import _project

LINES = ["A starfish has no brain at all.", "Its arms feel their way along the rocks.", "Each arm has a tiny eye.",
         "It eats by pushing its stomach out.", "A lost arm slowly grows back.", "Follow for more reef surprises."]
LINES2 = ["A sloth comes down from its tree once a week.", "It moves so slowly that algae grows on its fur.",
          "That green coat hides it from eagles.", "It can hold its breath for forty minutes.",
          "Its stomach takes a month to empty.", "Follow for more slow-motion animals."]
RESULT = Path(__file__).resolve().parents[1] / "bench" / "voice" / "results" / "selection_2026-12-15.json"


def test_the_selection_is_one_chatterbox_voice_with_a_setting_for_every_style():
    assert voice_selection.SELECTED in voice_selection.CONFIGS
    assert set(voice_selection.STYLE_CONFIG) == set(narration_style.STYLES)
    for style in narration_style.STYLES:
        gen = voice_selection.chatterbox_gen(style)
        assert set(gen) <= set(chatterbox_tts.GEN)          # only settings of the same voice change
    assert set(voice_selection.ENGINE_ORDER) == {"chatterbox", "orpheus"}   # never Gemini or Kokoro


def test_the_code_follows_the_recorded_automated_result():
    r = json.loads(RESULT.read_text())
    assert r["rule"]["version"] == voice_selection.RULE_VERSION
    assert r["selected"] == voice_selection.SELECTED
    script_style = {"s1": "conversational", "s2": "reflective", "s3": "energetic", "s4": "persuasive"}
    for pick in r["per_style"].values():
        style = script_style[pick["script"]]
        assert voice_selection.STYLE_CONFIG[style] == pick["pick"], style
        assert pick["candidates"][pick["pick"]]["identity_ok"]   # the setting still sounds like the same speaker
    assert all(g["pass"] for g in r["gates"].values())


def test_each_line_carries_its_style_setting_into_every_piece_it_is_split_into():
    split = [["Stop scrolling.", "Set a timer now."], ["This one is calm."]]
    styles = [{"style": "energetic", "gen": {}}, {"style": "reflective", "gen": {"exaggeration": 0.35}}]
    assert chatterbox_tts.styled_pieces(split, styles) == [
        "Stop scrolling.", "Set a timer now.", {"text": "This one is calm.", "gen": {"exaggeration": 0.35}}]
    assert chatterbox_tts.styled_pieces(split, None) == ["Stop scrolling.", "Set a timer now.", "This one is calm."]
    with pytest.raises(ValueError):
        chatterbox_tts.styled_pieces([["x"]], [{"gen": {"speaker": "someone else"}}])


def test_the_kaggle_job_keeps_one_voice_and_changes_only_the_style_setting():
    src = chatterbox_tts.build_source(["One.", {"text": "Two.", "gen": {"exaggeration": 0.35}}], b"RIFFfake")
    job = json.loads(zlib.decompress(base64.b64decode(re.search(r'b64decode\("([^"]+)"\)', src).group(1))))
    assert job["pieces"][1] == {"text": "Two.", "gen": {"exaggeration": 0.35}}
    assert job["configs"][0]["once"] is True                 # speaker conditionals prepared once for the run
    assert "isinstance(s, dict)" in src and "**gi)" in src
    compile(src, "kernel", "exec")


def test_narrate_refuses_a_style_list_of_the_wrong_length(monkeypatch):
    monkeypatch.setattr(chatterbox_tts, "enabled", lambda: True)
    monkeypatch.setattr(chatterbox_tts, "reference_clip", lambda v: b"RIFFfake")
    with pytest.raises(ValueError):
        chatterbox_tts.narrate(["One.", "Two."], "Puck", styles=[{"gen": {}}])


def test_a_persuasive_script_is_read_calm_and_its_energetic_hook_keeps_the_same_voice():
    lines = ["Stop scrolling for five seconds and try this tiny trick right now before you scroll.",
             "Deadlines matter because they protect the promise you made to yourself.",
             "That is the truth: you decide what you keep, and the reason is worth it."]
    plan = voice_selection.plan(lines)
    assert [p["style"] for p in plan] == narration_style.plan(lines)
    assert plan[1]["config"] == "chatterbox_24k_calm" and plan[1]["gen"] == {"exaggeration": 0.35}
    assert all(set(p["gen"]) <= set(chatterbox_tts.GEN) for p in plan)


def test_a_video_goes_first_to_the_selected_chatterbox_voice_with_its_styles(client, fakes, monkeypatch):  # noqa: F811
    from backend.providers import orpheus_tts
    seen = {}

    def narrate(lines, gemini_voice, styles=None, **kw):
        seen["lines"], seen["styles"] = list(lines), styles
        return {"wavs": [_wav(t) for t in lines], "model": chatterbox_tts.MODEL_ID, "voice": "follows Puck",
                "wall_s": 300.0, "pip_s": 190.0, "load_s": 40.0}

    monkeypatch.setattr(chatterbox_tts, "enabled", lambda: True)
    monkeypatch.setattr(chatterbox_tts, "narrate", narrate)
    monkeypatch.setattr(orpheus_tts, "fits", lambda texts: True)      # Orpheus has room, Chatterbox still goes first
    pid = _project(client, "Starfish arms", LINES)
    j = wait(client, ok(client.post(f"/api/projects/{pid}/segments/generate-all", json={}, headers=H))["id"])
    assert j["state"] == "COMPLETED" and "Chatterbox" in j["result"]["fallback"], j
    assert [s["source"] for s in ok(client.get(f"/api/projects/{pid}/segments"))] == ["chatterbox"] * 6
    assert seen["styles"] == voice_selection.plan(LINES)
    # voicing one line again reads it in the style the whole video has
    from backend.audio import segments_service
    ids = [s["id"] for s in ok(client.get(f"/api/projects/{pid}/segments"))]
    assert segments_service.style_plan(pid, [ids[3]]) == [voice_selection.plan(LINES)[3]]


def test_a_busy_kaggle_hands_the_whole_video_to_orpheus(client, fakes, monkeypatch):  # noqa: F811
    from backend.providers import orpheus_tts

    def narrate(lines, gemini_voice, **kw):
        raise chatterbox_tts.ChatterboxBusy("Kaggle stayed busy for 90 minutes")

    monkeypatch.setattr(chatterbox_tts, "enabled", lambda: True)
    monkeypatch.setattr(chatterbox_tts, "narrate", narrate)
    monkeypatch.setattr(orpheus_tts, "fits", lambda texts: True)
    monkeypatch.setattr(orpheus_tts.OrpheusTTS, "synthesize", lambda self, text, gemini_voice=None, timeout=60.0: {
        "wav": _wav(text), "model": orpheus_tts.MODEL_ID, "voice": "daniel", "mime": "audio/wav"})
    pid = _project(client, "Sloth week", LINES2)
    j = wait(client, ok(client.post(f"/api/projects/{pid}/segments/generate-all", json={}, headers=H))["id"])
    assert j["state"] == "COMPLETED" and not j["result"]["failed"], j
    assert [s["source"] for s in ok(client.get(f"/api/projects/{pid}/segments"))] == ["orpheus"] * 6
    assert fakes["kokoro"] == 0
