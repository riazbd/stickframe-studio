"""Seed catalog of text models with their free-tier status and the evidence behind it.

Status meanings:
  VERIFIED_FREE    - $0 per the provider's own published pricing/model data (source recorded)
  FREE_WITH_LIMITS - free inside a daily allowance (requests/neurons); usage capped locally
  PAID             - costs money; never used (FREE_ONLY_MODE)
  UNKNOWN          - not verified; blocked until the user verifies it on their account or a
                     model sync proves it is free
  DISABLED         - turned off by the user

Seeds marked UNKNOWN are *suggestions*, not claims of availability. "Sync models" on the
Settings page replaces this with live data from the provider where the provider publishes it.
"""
from __future__ import annotations

SEED_VERIFIED_ON = "2026-12-09"

NVIDIA_BASE = "https://integrate.api.nvidia.com/v1"
OPENROUTER_BASE = "https://openrouter.ai/api/v1"
CLOUDFLARE_BASE = "https://api.cloudflare.com/client/v4"
GROQ_BASE = "https://api.groq.com/openai/v1"

PROVIDERS = [
    {"id": "nvidia", "name": "NVIDIA NIM (build.nvidia.com)", "kind": "text", "priority": 1, "base_url": NVIDIA_BASE,
     "config": {"notes": "OpenAI-compatible chat completions. NVIDIA does not publish numeric free limits; "
                         "models start UNKNOWN until you confirm free access on your account."}},
    {"id": "openrouter", "name": "OpenRouter (free models)", "kind": "text", "priority": 2, "base_url": OPENROUTER_BASE,
     "config": {"notes": "Only $0 models (':free' variants / openrouter/free). Free limits: 20 req/min; 50 req/day with "
                         "<10 credits purchased, 1000/day otherwise. Local defaults stay below that."}},
    {"id": "cloudflare", "name": "Cloudflare Workers AI", "kind": "text", "priority": 3, "base_url": CLOUDFLARE_BASE,
     "config": {"notes": "Free allocation 10,000 Neurons/day (resets 00:00 UTC). On the Paid plan usage above that is "
                         "billed, so the app enforces a lower local ceiling (default 8,000)."}},
    {"id": "gemini_text", "name": "Gemini (Google AI Studio free tier)", "kind": "text", "priority": 0,
     "base_url": "https://generativelanguage.googleapis.com",
     "config": {"notes": "Same key as the narration voice. Only models the pricing page lists as free of charge. Each "
                         "model has its own daily cap; Google may use free-tier content to improve its products."}},
    {"id": "groq", "name": "Groq (free plan)", "kind": "text", "priority": 1, "base_url": GROQ_BASE,
     "config": {"notes": "Free plan, no card: about 30 requests a minute, 1,000 a day and 8,000 tokens a minute per "
                         "model. Without billing on the Groq account nothing can be charged."}},
    {"id": "gemini", "name": "Gemini TTS (Google AI Studio)", "kind": "tts", "priority": 1,
     "base_url": "https://generativelanguage.googleapis.com",
     "config": {"notes": "Exclusive narration provider. Free tier: no charge; Google may use free-tier content to improve "
                         "its products (consent required before first generation)."}},
]

# Cloudflare models that require Workers Paid billing even inside the free allocation (blocked).
CLOUDFLARE_PAID_ONLY = {
    "@cf/moonshotai/kimi-k2.6", "@cf/moonshotai/kimi-k2.7-code", "@cf/zai-org/glm-5.2", "@cf/zai-org/glm-5.3",
    "@cf/zai-org/glm-5.3-flash", "@cf/deepseek-ai/deepseek-v4-flash-0731", "@cf/deepseek-ai/deepseek-v4.1-flash-1017",
    "@cf/deepseek-ai/deepseek-v4-pro-0813", "@cf/inkling/inkling-2-small", "@cf/thinkingmachines/inkling-2-small",
}

MODELS = [
    # --- NVIDIA: suggestions only (UNKNOWN until verified on the user's account) ---------------
    {"provider_id": "nvidia", "model_id": "meta/llama-3.3-70b-instruct", "display_name": "Llama 3.3 70B Instruct",
     "status": "UNKNOWN", "pricing_note": "NVIDIA publishes no per-model free-tier terms; verify access on your account.",
     "pricing_source": None, "capabilities": {"json": True, "priority": 1, "context": 128000}},
    {"provider_id": "nvidia", "model_id": "meta/llama-3.1-8b-instruct", "display_name": "Llama 3.1 8B Instruct",
     "status": "UNKNOWN", "pricing_note": "Verify on your account before enabling.", "pricing_source": None,
     "capabilities": {"json": True, "priority": 2, "context": 128000}},
    {"provider_id": "nvidia", "model_id": "mistralai/mistral-small-24b-instruct", "display_name": "Mistral Small 24B Instruct",
     "status": "UNKNOWN", "pricing_note": "Verify on your account before enabling.", "pricing_source": None,
     "capabilities": {"json": True, "priority": 3, "context": 32000}},
    # --- OpenRouter ---------------------------------------------------------------------------------
    {"provider_id": "openrouter", "model_id": "openrouter/free", "display_name": "OpenRouter free router",
     "status": "FREE_WITH_LIMITS",
     "pricing_note": "Routes only to $0 models; subject to OpenRouter free limits (20/min; 50 or 1000/day).",
     "pricing_source": f"openrouter.ai/docs (free models router) checked {SEED_VERIFIED_ON}",
     "last_verified": SEED_VERIFIED_ON, "capabilities": {"json": False, "priority": 5}},
    # --- Cloudflare --------------------------------------------------------------------------------------
    {"provider_id": "cloudflare", "model_id": "@cf/google/gemma-4-26b-a4b-it", "display_name": "Gemma 4 26B A4B Instruct",
     "status": "FREE_WITH_LIMITS",
     "pricing_note": "Inside the 10,000 Neurons/day free allocation: 9,091 Neurons per M input tokens, 27,273 per M output "
                     "($0.10 / $0.30 per M at $0.011 per 1k Neurons; matches the Neurons Cloudflare reports per call).",
     "pricing_source": "Cloudflare ai/models/search price property + live test call, 2026-12-09",
     "last_verified": "2026-12-09", "neuron_cost": {"in_per_m": 9091, "out_per_m": 27273},
     "capabilities": {"json": True, "priority": 3, "context": 256000}},
    {"provider_id": "cloudflare", "model_id": "@cf/meta/llama-3.1-8b-instruct-fast", "display_name": "Llama 3.1 8B Instruct (fast)",
     "status": "UNKNOWN", "pricing_note": "Neuron rate not verified by this app; add the published rate to enable.",
     "pricing_source": None, "capabilities": {"json": False, "priority": 2}},
    {"provider_id": "cloudflare", "model_id": "@cf/meta/llama-3.3-70b-instruct-fp8-fast", "display_name": "Llama 3.3 70B (fp8, fast)",
     "status": "UNKNOWN", "pricing_note": "Neuron rate not verified by this app; large models consume the daily allocation quickly.",
     "pricing_source": None, "capabilities": {"json": False, "priority": 1}},
]

# Text models the AI Studio pricing page listed as "Free of charge" on the free tier (checked 2026-12-12). The voice
# uses its own TTS models, whose caps are separate.
_GEMINI_FREE_NOTE = "Free tier: free of charge, daily cap per model; content may be used to improve Google products."
GEMINI_TEXT_MODELS = [
    {"provider_id": "gemini_text", "model_id": mid, "display_name": name, "status": "VERIFIED_FREE",
     "pricing_note": _GEMINI_FREE_NOTE, "pricing_source": "aistudio.google.com/docs/pricing checked 2026-12-12",
     "last_verified": "2026-12-12", "capabilities": {"priority": k}}
    for k, (mid, name) in enumerate([("gemini-3.8-flash", "Gemini 3.8 Flash"), ("gemini-4-hydrogen", "Gemini 4 Hydrogen"),
                                     ("gemini-3.6-flash", "Gemini 3.6 Flash"), ("gemini-3.5-flash-lite", "Gemini 3.5 Flash Lite")])
]

# Groq free-plan chat models (console.groq.com/docs/models and /rate-limits, checked 2026-12-12).
GROQ_MODELS = [
    {"provider_id": "groq", "model_id": mid, "display_name": name, "status": "FREE_WITH_LIMITS",
     "pricing_note": "Free plan: about 30 req/min, 1K req/day, 8K tokens/min per model; no card on the account.",
     "pricing_source": "console.groq.com/docs/rate-limits checked 2026-12-12", "last_verified": "2026-12-12",
     "capabilities": {"priority": k}}
    for k, (mid, name) in enumerate([("openai/gpt-oss-120b", "GPT-OSS 120B"), ("qwen/qwen3.8-27b", "Qwen 3.8 27B"),
                                     ("llama-3.3-70b-versatile", "Llama 3.3 70B")])
]

GEMINI_TTS_MODELS = [
    {"provider_id": "gemini", "model_id": "gemini-3.8-flash-tts", "display_name": "Gemini 3.8 Flash TTS (preferred)",
     "status": "VERIFIED_FREE", "pricing_note": "Free tier: free of charge; content may be used to improve Google products.",
     "pricing_source": f"ai.google.dev/gemini-api/docs/pricing checked {SEED_VERIFIED_ON}", "last_verified": SEED_VERIFIED_ON,
     "capabilities": {"tts": True, "priority": 1}},
    {"provider_id": "gemini", "model_id": "gemini-3.8-flash-lite-tts", "display_name": "Gemini 3.8 Flash Lite TTS",
     "status": "VERIFIED_FREE", "pricing_note": "Free tier: free of charge; content may be used to improve Google products.",
     "pricing_source": f"ai.google.dev/gemini-api/docs/pricing checked {SEED_VERIFIED_ON}", "last_verified": SEED_VERIFIED_ON,
     "capabilities": {"tts": True, "priority": 2}},
]

GEMINI_VOICES = [
    ("Zephyr", "Bright"), ("Puck", "Upbeat"), ("Charon", "Informative"), ("Kore", "Firm"), ("Fenrir", "Excitable"),
    ("Leda", "Youthful"), ("Orus", "Firm"), ("Aoede", "Breezy"), ("Callirrhoe", "Easy-going"), ("Autonoe", "Bright"),
    ("Enceladus", "Breathy"), ("Iapetus", "Clear"), ("Umbriel", "Easy-going"), ("Algieba", "Smooth"), ("Despina", "Smooth"),
    ("Erinome", "Clear"), ("Algenib", "Gravelly"), ("Rasalgethi", "Informative"), ("Laomedeia", "Upbeat"),
    ("Achernar", "Soft"), ("Alnilam", "Firm"), ("Schedar", "Even"), ("Gacrux", "Mature"), ("Pulcherrima", "Forward"),
    ("Achird", "Friendly"), ("Zubenelgenubi", "Casual"), ("Vindemiatrix", "Gentle"), ("Sadachbia", "Lively"),
    ("Sadaltager", "Knowledgeable"), ("Sulafat", "Warm"),
]

GEMINI_AUDIO_TAGS = ["<short pause>", "<long pause>", "<laugh>", "<gasp>", "<sigh>", "<cough>", "<breath>"]


# Workers AI bills $0.011 per 1,000 Neurons, so a USD-per-million-token price converts to Neurons per million tokens.
USD_PER_NEURON = 0.011 / 1000
RETIRED_MODELS = {("cloudflare", "@cf/meta/llama-3.2-1b-instruct"): "Deprecated by Cloudflare on 2026-11-20 (HTTP 410)."}


def neuron_cost_from_price(price) -> dict | None:
    """[{unit: 'per M input tokens', price: 0.1}, ...] -> {'in_per_m': 9091, 'out_per_m': 27273}; None unless both are given."""
    if not isinstance(price, list):
        return None
    out = {}
    for p in price:
        unit = str((p or {}).get("unit", "")).lower()
        try:
            usd = float(p.get("price"))
        except (TypeError, ValueError):
            continue
        if (p.get("currency") or "USD") != "USD" or "cached" in unit:
            continue
        if "input" in unit:
            out["in_per_m"] = int(round(usd / USD_PER_NEURON))
        elif "output" in unit:
            out["out_per_m"] = int(round(usd / USD_PER_NEURON))
    return out if "in_per_m" in out and "out_per_m" in out else None


def cloudflare_neurons(model: dict, tokens_in: int, tokens_out: int) -> float | None:
    nc = model.get("neuron_cost") or {}
    if not nc.get("in_per_m") or not nc.get("out_per_m"):
        return None
    return tokens_in / 1e6 * float(nc["in_per_m"]) + tokens_out / 1e6 * float(nc["out_per_m"])
