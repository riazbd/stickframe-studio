"""Narration style is read from the script itself (owner 2026-12-15: no per-video narration decisions)."""
import json
from pathlib import Path

from backend.audio import narration_style as ns

SCRIPTS = json.loads((Path(__file__).resolve().parents[1] / "bench" / "voice" / "scripts.json").read_text())["scripts"]
WANT = {"conversational": "conversational", "reflective": "reflective", "energetic hook": "energetic",
        "serious persuasive": "persuasive"}


def test_benchmark_scripts_read_as_written():
    for s in SCRIPTS:
        assert ns.classify(s["text"]) == WANT[s["style"]], s["id"]


def test_empty_and_plain_text_fall_back_to_conversational():
    assert ns.classify("") == "conversational"
    assert ns.classify("The kettle is on the table.") == "conversational"
    assert ns.plan([]) == []


def test_one_style_per_video_except_a_clear_hook():
    lines = ["Stop. Before you scroll, try this. Set a timer for five minutes. Not twenty-five. Five.",
             "Some evenings the house goes quiet and the list in your head gets louder, and it is okay to rest.",
             "Tomorrow can carry some of it, slowly and gently."]
    assert ns.plan(lines) == ["energetic", "reflective", "reflective"]
    # a short line never switches on its own
    assert ns.plan(["Some evenings the house goes quiet and the list in your head gets louder.", "Stop.", "Rest now."]) \
        == ["reflective"] * 3


def test_every_style_is_known():
    for s in SCRIPTS:
        assert set(ns.plan(s["text"].split(". "))) <= set(ns.STYLES)
