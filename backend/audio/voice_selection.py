"""The narration voice the studio uses, and the performance setting for each narration style.

Owner 2026-12-15: "StickFrame Studio must make these decisions autonomously... Select the best overall voice
configuration automatically. Select context-appropriate performance settings for conversational, reflective,
energetic and persuasive narration while preserving voice identity."

The choice comes from bench/voice/voice_eval.py (rule RULE_VERSION, written down before the evaluators ran) over the
five blind audition configurations and four scripts. The evidence, the alternatives and the limits are in
docs/PHASE_B_VOICE_RELIABILITY.md. No person listened to the clips: the pick is the best supported by automated
evaluators, which mostly measure signal quality, not how natural a read sounds.

Every style is a setting of the SAME Chatterbox voice (the same reference clip and speaker conditionals); only the
expressiveness changes. Orpheus has no performance controls, so a video narrated by Orpheus reads every style the
same way.
"""
from __future__ import annotations

from . import narration_style

RULE_VERSION = "2026-12-15.1"
EVALUATED_ON = "2026-12-15"

# configuration name -> engine and the generation settings that differ from chatterbox_tts.GEN
CONFIGS: dict[str, dict] = {
    "orpheus_daniel": {"engine": "orpheus", "gen": None},
    "chatterbox_24k": {"engine": "chatterbox", "gen": {}},
    "chatterbox_24k_calm": {"engine": "chatterbox", "gen": {"exaggeration": 0.35}},
    "chatterbox_24k_expressive": {"engine": "chatterbox", "gen": {"exaggeration": 0.7, "cfg_weight": 0.3}},
}
# chatterbox_legacy_16k (the old 16 kHz reference) is not offered: it ranked last and its reference is retired.

SELECTED = "chatterbox_24k_calm"
# the next best overall; also what a video gets when the selected engine cannot voice it
ALTERNATIVES = ("chatterbox_24k", "orpheus_daniel")

# per-style winner among the Chatterbox settings (one benchmark script per style, so these are weak picks)
STYLE_CONFIG: dict[str, str] = {
    "conversational": "chatterbox_24k_calm",
    "reflective": "chatterbox_24k_calm",
    "energetic": "chatterbox_24k",
    "persuasive": "chatterbox_24k_calm",
}

# the engine a video is narrated with first, then the next one when it cannot (whole-video fallback, never mixed)
ENGINE_ORDER: tuple[str, ...] = ("chatterbox", "orpheus")


def first_engine() -> str:
    return ENGINE_ORDER[0]


def style_config(style: str) -> str:
    return STYLE_CONFIG.get(style, SELECTED)


def chatterbox_gen(style: str) -> dict:
    """Generation settings for one narration style, as overrides of chatterbox_tts.GEN."""
    cfg = CONFIGS[style_config(style)]
    if cfg["engine"] != "chatterbox":
        raise ValueError(f"style {style} maps to a non-Chatterbox configuration")
    return dict(cfg["gen"])


def plan(lines: list[str]) -> list[dict]:
    """Style and Chatterbox settings for each line of a video's script, in order."""
    return [{"style": s, "config": style_config(s), "gen": chatterbox_gen(s)} for s in narration_style.plan(lines)]


def summary() -> dict:
    return {"rule": RULE_VERSION, "evaluated_on": EVALUATED_ON, "selected": SELECTED, "alternatives": list(ALTERNATIVES),
            "style_config": dict(STYLE_CONFIG), "engine_order": list(ENGINE_ORDER)}
