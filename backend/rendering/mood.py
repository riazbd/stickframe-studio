"""How a scene looks and sounds is decided by the story, not by a fixed style (owner, 2026-12-12: "We should not have any
built style"). One cartoon engine draws everything; each scene's mood, time of day and weather pick its palette, light,
place sounds and effects, and the whole story's tone picks the music.

look: "bright" (warm, saturated daytime colours) or "dark" (muted, cool colours with motivated lights).
"""
from __future__ import annotations

import re

DARK_MOODS = ("tense", "tension", "scary", "scared", "fear", "afraid", "eerie", "ominous", "dread", "suspense",
              "danger", "dangerous", "dark", "mystery", "mysterious", "horror", "sinister", "creepy", "panic", "grim",
              "spooky", "uneasy", "threat", "haunted", "menacing", "unsettling", "urgent", "alarm")
DARK_WEATHER = {"storm", "fog"}

_TENSE_WORDS = re.compile(r"\b(" + "|".join([
    "night", "midnight", "dark", "darkness", "shadow", "shadows", "scream", "screamed", "knock", "knocking", "footsteps",
    "alone", "never", "don't", "rule", "rules", "danger", "dead", "death", "blood", "monster", "ghost", "haunted",
    "creepy", "scary", "horror", "fear", "afraid", "terrified", "trapped", "escape", "survive", "survival", "stranger",
    "whisper", "whispered", "missing", "lost", "storm", "behind you", "basement", "silence", "run", "hide", "locked"]) + r")\b")
_LIGHT_WORDS = re.compile(r"\b(" + "|".join([
    "fun", "funny", "happy", "smile", "laugh", "easy", "simple", "tip", "tips", "learn", "brain", "money", "save",
    "saving", "habit", "habits", "why", "how", "fact", "facts", "science", "friend", "friends", "school", "work",
    "coffee", "morning", "sun", "sunny", "price", "budget", "trick", "secret", "idea", "ideas", "effect"]) + r")\b")


def scene_look(bg: dict | None) -> str:
    """'dark' at night, in storms and fog, and when the scene's mood is tense or frightening; otherwise 'bright'."""
    bg = bg or {}
    if str(bg.get("time_of_day") or "day") == "night":
        return "dark"
    if str(bg.get("weather") or "") in DARK_WEATHER:
        return "dark"
    mood = str(bg.get("mood") or "").lower()
    return "dark" if any(w in mood for w in DARK_MOODS) else "bright"


def story_tone(texts) -> str:
    """'tense' when the story's words lean toward suspense or fear, otherwise 'light'."""
    blob = " ".join(str(t) for t in (texts.values() if isinstance(texts, dict) else texts or [])).lower()
    tense, light = len(_TENSE_WORDS.findall(blob)), len(_LIGHT_WORDS.findall(blob))
    return "tense" if tense >= 2 and tense > light else "light"


def film_tone(scenes: list[dict]) -> str:
    """'tense' when at least 40% of the running time is dark scenes."""
    total = dark = 0.0
    for sc in scenes or []:
        d = float(sc.get("duration") or 1.0)
        total += d
        if scene_look(sc.get("background")) == "dark":
            dark += d
    return "tense" if total and dark / total >= 0.4 else "light"
