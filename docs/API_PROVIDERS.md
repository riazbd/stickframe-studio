# AI providers

StickFrame uses AI for three optional jobs:

- **text** (topic ideas, scripts, one-segment rewrites, storyboards);
- **voice** (Gemini TTS narration);
- nothing else. There is no image generation; all artwork is procedural.

Everything works without keys if you write scripts yourself and import your own narration.

## The free-only rule

`FREE_ONLY_MODE = True` is a backend constant. The UI shows it as locked, and the settings API refuses to change it.

Every model has a status:

| Status | Meaning | Used? |
|---|---|---|
| `VERIFIED_FREE` | Free with no metered allowance, verified from a cited source | yes |
| `FREE_WITH_LIMITS` | Free inside a daily allowance (requests or neurons); StickFrame caps usage locally | yes |
| `UNKNOWN` | Free status not established | **no** |
| `PAID` | Costs money (or needs a paid plan) | **never** |
| `DISABLED` | Turned off by you | no |

Before every request, `eligibility.check` refuses the model when:

- its provider is disabled;
- its status is PAID, DISABLED or UNKNOWN;
- it is a Cloudflare model that needs Workers Paid, or a Cloudflare model without a known neuron rate;
- its free status was last verified more than **30 days** ago. Re-verify it in Settings → Providers.

**402 replies.** If a provider answers *402 Payment Required* or an equivalent, the model is demoted to `UNKNOWN` at once and the router moves on. It never retries with a paid option.

**Errors.** If no eligible model succeeds, you get a clear error, and **nothing is generated or invented**.

## Router

- **Provider order:** set in Settings → AI providers. The built-in default is NVIDIA → OpenRouter → Cloudflare. On the Create Episode page you can name a provider to try first for one project.
- **Model order inside a provider:** the **Order** column in Settings → AI providers (0–99, lower is tried first; new models get 9). Syncing models keeps your order and keeps disabled models disabled.
- **Reasoning models:** some free models think before they answer, and the thinking uses completion tokens. Without a limit, some free models spent the whole budget thinking and returned nothing. StickFrame sends OpenRouter a thinking allowance of half the answer budget (256–1024 tokens) on top of the answer budget. If a model still returns nothing, the error says so and the router moves on. A few models ignore the allowance; disable those.
- **Fallback:** the router moves to the next eligible model on rate limits (429), timeouts, 5xx errors, 402 and quota exhaustion.
- **Caching:** identical requests are cached (`ProviderCache`). A repeated request costs no quota.
- **Usage tracking:** every call records provider, model, tokens, neurons, latency and outcome. Settings → Providers shows today's requests and neurons against each cap; the full record is available from `GET /api/usage`.
- **Untrusted replies:** the reply is treated as untrusted data. JSON is extracted and repaired, then validated against schemas and clamped to the style vocabulary. It is never executed.

## Local limits

Defaults are deliberately below the providers' published limits. You can raise them in Settings → Providers, up to a hard cap.

| Provider | Default per day | Per minute | Cap (per day) |
|---|---|---|---|
| OpenRouter | 40 requests | 15 | 1000 |
| NVIDIA | 200 requests | 20 | 5000 |
| Cloudflare | 8,000 neurons, 100 requests | 10 | 10,000 neurons |
| Gemini TTS | 80 requests | 8 | 1000 |

## Setting up each provider

Save keys in **Settings → Keys**. They are stored in Windows Credential Manager, then shown only as "saved". Then press **Test** next to the provider: that sends a real authenticated request and records the result as the provider's health.

### OpenRouter (`OPENROUTER_API_KEY`)

1. Create a key at openrouter.ai → Keys.
2. The seeded model `openrouter/free` routes only to free models (FREE_WITH_LIMITS).
3. **Sync models** imports only models whose prompt and completion prices are both 0 **and** whose id ends in `:free`. Paid models are never imported.

Published limits: 20 requests/min and 50/day for accounts that bought fewer than 10 credits, 1000/day otherwise. With 10 or more credits, raise the local daily cap (for example to 900). Free models still cost nothing, and StickFrame never calls a priced model. A negative balance can make even free models return 402. StickFrame then demotes the model, as described above.

### Cloudflare Workers AI (`CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`)

1. Create a **scoped API token** with *Workers AI* permissions. Do not use the global API key.
2. Copy your account id from the dashboard.
3. The free allowance is 10,000 neurons per day, reset at 00:00 UTC. StickFrame defaults to an 8,000-neuron ceiling and converts each request's tokens to neurons using the model's published rate.

Seeded models:

- `@cf/google/gemma-4-26b-a4b-it` is FREE_WITH_LIMITS: 9,091 neurons per million input tokens, 27,273 per million output. (`@cf/meta/llama-3.2-1b-instruct` was retired by Cloudflare on 2026-11-20 and is switched off.)
- **Sync models** reads each model's USD price from Cloudflare's catalog and converts it at $0.011 per 1,000 neurons. Models with both an input and an output price become FREE_WITH_LIMITS with that rate; models without a price stay UNKNOWN; models past their deprecation date are marked unavailable.
- When Cloudflare reports the neurons a call used, that number is counted instead of the estimate.
- Models that need Workers Paid are marked PAID and blocked.
- A model the provider reports as gone (HTTP 404/410) is marked unavailable and skipped.

On the Free plan, Cloudflare *fails* requests past the allowance. On Workers Paid it would bill, which is why the local neuron ceiling matters.

### NVIDIA API Catalog (`NVIDIA_API_KEY`)

1. Create a key at build.nvidia.com.
2. NVIDIA advertises free prototyping access but publishes no per-model free-tier terms. Its models are therefore seeded **UNKNOWN** and are not used until you check your own account and mark a model verified, with a note of where you checked.

### Gemini TTS (`GEMINI_API_KEY`)

1. Create a key in Google AI Studio.
2. In **Settings → Voice**, read the notice and turn on consent. On the free tier, Google may use submitted content to improve its products. Without consent, no text is sent.
3. Models: `gemini-3.8-flash-tts` (default) and `gemini-3.8-flash-lite-tts`. Any other model name is refused.
4. **Audition** voices in Audio Studio before choosing one. Each segment is sent separately (up to 1,800 characters). The returned 24 kHz PCM is converted, trimmed and loudness-processed locally.

Gemini is the only voice provider. If it is unavailable, import your own recordings instead. The synthetic *placeholder* voice exists only for timing work, and a render that uses it can never be approved for publishing.

## Verifying a model yourself

Settings → Providers → **Verify**:

1. Choose VERIFIED_FREE or FREE_WITH_LIMITS.
2. Enter the source, for example the pricing page URL and the date you read it.
3. For Cloudflare, enter the neuron rate.

The verification date is stored. After 30 days the model needs verifying again before it is used.

## Live tests

```bat
set STICKFRAME_LIVE=1
set STICKFRAME_LIVE_TTS=1
.venv\Scripts\python -m pytest tests\live -m live -s
```

These make one tiny request per configured provider with your saved keys, and skip providers without keys. `STICKFRAME_LIVE_TTS=1` is your consent to send one test sentence to Gemini; without it the voice test is skipped. Nothing secret is printed.
