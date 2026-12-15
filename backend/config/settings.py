"""Application configuration.

Static defaults live here; user-changeable values are persisted in the `settings` table
and read through `get_setting` / `set_setting` (backend.database.repo).
"""
from __future__ import annotations

import os

from dataclasses import dataclass, field

APP_NAME = "StickFrame Studio"
APP_VERSION = "1.0.0"
# 127.0.0.1 on a PC. In the server container: 0.0.0.0 on a private Docker network, behind Caddy with a login.
HOST = os.environ.get("STICKFRAME_HOST", "127.0.0.1")
PORT = 8765

# --- Budget policy -------------------------------------------------------------
# FREE_ONLY_MODE is enforced in backend/providers/eligibility.py. It cannot be
# disabled through the API: the settings endpoint rejects any attempt.
FREE_ONLY_MODE = True

# Days after which a model's free-tier verification must be refreshed.
VERIFICATION_MAX_AGE_DAYS = 30

DEFAULT_SETTINGS: dict = {
    "provider_order": ["nvidia", "openrouter", "cloudflare"],
    "openrouter_limits": {"requests_per_day": 40, "requests_per_minute": 15, "concurrency": 1},
    "nvidia_limits": {"requests_per_day": 200, "requests_per_minute": 20, "concurrency": 1},
    "cloudflare_limits": {"neurons_per_day": 8000, "requests_per_day": 100, "requests_per_minute": 10,
                           "concurrency": 1, "account_plan": "unknown"},
    "gemini_limits": {"requests_per_day": 80, "requests_per_minute": 8, "concurrency": 1},
    "gemini_tts_model": "gemini-3.8-flash-tts",
    "gemini_tts_consent": False,
    "default_voice": None,
    "tts_gemini": False,  # owner 2026-12-13: no Gemini voice; Orpheus, then Chatterbox, then Kokoro
    "tts_fallback_chatterbox": True,  # Chatterbox on Kaggle's free GPU (whole video), after Orpheus (2026-12-13)
    "tts_fallback_orpheus": True,  # Groq's free Orpheus voice (whole video) before Kokoro, when it fits the day's allowance
    "orpheus_voice_female": "hannah",
    "orpheus_voice_male": "daniel",
    "tts_fallback_kokoro": True,  # use local Kokoro (whole video) when the Gemini free daily quota is spent
    "kokoro_voice_female": "af_heart",
    "kokoro_voice_male": "am_michael",
    "render": {"workers": 1, "crf": 20, "preset": "veryfast", "audio_bitrate": "192k",
               "preview_scale": 0.4444, "preview_crf": 28, "preview_preset": "ultrafast",
               "min_free_disk_gb": 2.0, "auto_resume_interrupted": False},
    "request_timeout_s": 120,
    # Scene painter (backend/painting). Modal is paid from the owner's free monthly credit and capped below it.
    "painter": {"enabled": True, "order": ["kaggle", "cloudflare", "modal"], "modal_cap_usd_month": 12.0,
                "workspace_ceiling_usd": 28.0, "cloudflare_images_per_day": 36, "rev": 2},
    # Video engine (2026-12-15 redesign, docs/VIDEO_PRODUCTION_STRATEGY_REDESIGN.md): "film" = backend/film (illustrated
    # and code-drawn shots cut to the narration); "puppet" = the retired stick-figure renderer, kept only as evidence.
    # Neither switch can be changed through the API: the agency must not flip them.
    "video_engine": "film",
    # False until the owner has reviewed and approved a pilot; while False every film is flagged not_for_publishing.
    "film_publishing_approved": False,
}


@dataclass(frozen=True)
class FormatSpec:
    key: str
    width: int
    height: int
    fps: int = 30
    aspect: str = "9:16"
    default_min_s: float = 35
    default_max_s: float = 55


FORMATS: dict[str, FormatSpec] = {
    "short": FormatSpec("short", 1080, 1920, 30, "9:16", 35, 55),
    "long": FormatSpec("long", 1920, 1080, 30, "16:9", 240, 420),
}


@dataclass
class EncoderSettings:
    crf: int = 20
    preset: str = "veryfast"
    audio_bitrate: str = "192k"
    sample_rate: int = 48000
    pix_fmt: str = "yuv420p"
    extra: list[str] = field(default_factory=list)
