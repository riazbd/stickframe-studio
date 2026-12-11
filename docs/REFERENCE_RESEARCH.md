# Reference Research — kaomei/stickman-video-director

Inspected: 2026-12-09
Repository: https://github.com/kaomei/stickman-video-director (MIT, "Copyright (c) 2026 Stickman Video Director contributors")
Commit inspected: `f7604b4a6e2af305b14cdd5c22dd1c9082f10d94` (2026-12-09 12:52 +0800, "docs(readme): link sister project explainer-video across all 9 languages")
Latest CHANGELOG entry: 2026-12-06 — "Cross-platform B1–B9 reference locks, Spanish README & Windows B8 fix". Versions are date-based (e.g. v2026.12.03).

The repository is a *Claude Code / Codex skill* (`skills/directing-stickman-videos/SKILL.md`, ~20 KB) plus Node/Python helper scripts.
It is a production-direction reference for an AI agent, not a callable library. StickFrame Studio uses it **only as design
documentation**. No code from it is imported or executed at runtime, and none of its scripts were copied.

## What was adopted (as independent re-implementation)

### B1 — Minimal Line Art (`references/b1-minimal-handdrawn.md`, `b1-production-qa.md`, `assets/b1/*.json`)
- Paper: near-white warm `#FDFDFC` with an *extremely faint* broad square grid (64 px at 1280×720, `rgba(76,90,105,.036)`, 0.8 px lines). No visible grain by default. Bottom caption band stays solid paper.
- Characters: slender, modest round head, long single-line torso and limbs, small oval hands/feet, ~4–4.5 heads tall. No chibi heads, no mitten hands, no filled torsos.
- Expressions must be *exaggerated and varied* (brows raised/pinched/asymmetric, clearly changing mouth). Sweat/tears marks allowed for strong beats.
- Whole-body acting: gaze, head tilt, lean, arm reach and stance change together. Hands genuinely touch props; feet planted.
- Hand-drawn colored props, marker accents, curved arrows; limited warm yellow/red/green + ink/navy.
- Large short in-scene hand-lettered text is the focal point; captions are the quieter access layer.
- Captions: landscape Noto Sans 600 at 34 design units on a 1280-wide plane (baseline y=660); portrait 64 design units in the hand font (Caveat fallback).
- Rhythm: principal picture progress within **2.5 s**; ordered semantic reveals (elements appear in the order the viewer needs them) followed by a readable hold. Whole-image zoom/pan/fade alone does not count as micro-animation.
- Sound: quiet continuous bed, restrained action-specific taps/paper/reveal SFX always below voice; voice at native 1× speed.

### B4 — Survival Thriller (`references/b4-*.md`, `assets/b4/style-lock.txt`, `approved-style.json`, `portrait-opening-approved.json`)
- Drawing grammar: clear slightly organic black contours, broad painted color fields, restrained cel shadow patches, detailed but readable 2D environments (foreground/midground/background).
- Characters: plain circular **white heads**, tiny black dot/oval eyes, optional short mouth, single black-line torso and stick limbs, small feet, **compact rounded white gloves** outlined black with readable thumb attached at the wrist. Roles distinguished by pose, expression and modest hairstyle/accessory.
- Avoid: photoreal/3D, volumetric light, heavy bloom, **crushed-black backgrounds** (night must stay legible: broad cool color fields with modest warm practical accents).
- **Hard rule:** every shot ≤ 3 s and no unchanged principal-picture state > 3 s across cuts. Camera push/zoom, crop, subtitle change, decorative flicker, grain and glow do **not** count. Kinds of valid motion: `local_action`, `state_reveal`, `environment`, `motivated_hold` (≤3 s, adjacent to a real action).
- Opening (landscape `b4-hook-v1`): left half-shadow scrim, two-group question; setup group first, then the *entire* payoff group together (never word-by-word); Nunito 900, warm-white setup `#fff3df`, larger coral payoff `#ee695b`, outline `#21212c`, shadow `#11121c`; uniform **1.035→1 scale-settle over 0.2 s**.
- Portrait opening (`b4-portrait-poster-v1`): poster headline in the upper area (Nunito setup, Anton payoff, cream `#f9edd3` / coral `#ea6f5b`, shadow `#04090e`), story picture in the lower area, soft tonal transition, short hand-drawn accent line that resolves with the emphasis.
- First 3 s: at least one readable principal-picture change (default: 0.3 s local reveal + ≥0.5 s hold) besides the text.
- Captions: one semantic line, rounded bold, warm-white fill, dark-gray outline, restrained shadow, **no box** (reference: 56 px @1080p with 4 px outline).
- Sound: perceptible story-led sound from the first frame; narration as early as possible; one subtle continuous scene-matched bed ~20 dB below narration; sparse causal SFX; deliberate silence allowed; no hit/whoosh on every cut.

### Shared quality philosophy (`autopilot-production-qa.md`, acceptance docs)
- Technical checks never imply aesthetic approval. Automated approval and human visual approval are recorded separately.
- Review the actual encoded MP4 at normal speed and at phone size (~320–480 logical px wide for portrait).
- Bounded repair loops; never silently regenerate accepted media.

## What was deliberately NOT adopted
- The skill's Node "autopilot" runtime, image-generation adapters (APIMart / Gemini image / Codex built-in image generation) and its AI-generated reference illustrations. StickFrame has no image-generation provider; all artwork is procedural vector geometry authored in this repository.
- The reference character design specifics (e.g. B1's signature hair tufts, B4's named dispatcher with headset). StickFrame's casts are original designs that follow the *grammar* (proportions, line treatment, glove construction), not the identities.
- The bundled audio library (`assets/b-audio-library`, CC0/CC-BY with per-file evidence). Not redistributed. StickFrame generates original procedural SFX/music instead, and records a license entry for every generated or imported file.
- ElevenLabs/ai33 voices referenced for B4. StickFrame uses Gemini TTS exclusively (user-selected voice), per the product brief.

## Redistributed third-party files (license verified)
| File | Source | License | SHA-256 |
|---|---|---|---|
| assets/fonts/Nunito.ttf (static 900) | Google Fonts via reference repo | SIL OFL 1.1 (`OFL-Nunito.txt`) | e67d3588…95ec82 (matches reference README) |
| assets/fonts/Anton.ttf | Google Fonts via reference repo | SIL OFL 1.1 (`OFL-Anton.txt`) | fd9301f2…637a53 (matches reference README) |
| assets/fonts/Caveat.ttf (variable 400–700) | Google Fonts via reference repo | SIL OFL 1.1 (`OFL-Caveat.txt`) | 0bdb6b66…157988 |
| assets/fonts/NotoSans.ttf (variable) | Google Fonts via reference repo | SIL OFL 1.1 (`OFL-NotoSans.txt`) | bfb7bb69…ed86b3d |

No other file from the reference repository is included in StickFrame Studio.

## Local narration fallback: Kokoro (added 2026-12-10, owner's decision)
These are downloaded by `scripts/get_kokoro.py`, not bundled. The loader checks the pinned hashes before use.

| Component | Source | License | Note |
|---|---|---|---|
| models/kokoro/kokoro-v1.0.onnx | kokoro-onnx release `model-files-v1.0` (Kokoro-82M by hexgrad) | Apache-2.0 | SHA-256 7d5df8ec…6a6c5 |
| models/kokoro/voices-v1.0.bin | same release | Apache-2.0 | SHA-256 bca610b8…1fbf7d |
| kokoro-onnx 0.6.1 (pip) | thewh1teagle/kokoro-onnx | MIT | |
| onnxruntime 1.32.0 (pip) | Microsoft | MIT | |
| phonemizer 3.6.0, espeakng-loader 0.2.4 with espeak-ng.dll (pip) | bootphon / espeak-ng | GPL-3.0 | Fine for local use. If the app is ever redistributed, GPL-3.0 terms apply to these components. |

Publishing credits name Kokoro-82M whenever a video uses it.

## Provider documentation verified (2026-12-09)
- **Gemini TTS** (ai.google.dev → aistudio.google.com/docs/speech-generation): models `gemini-3.8-flash-tts`, `gemini-3.8-flash-lite-tts` (free tier: input and output "Free of charge"; free-tier content *is used to improve Google products*). Python: `google-genai >= 2.25.0`, `client.interactions.create(model=…, input=[…], response_format={"type":"audio"}, generation_config={"speech_config":[{"voice": …}]})`; multi-speaker uses `{"speakers":[{"speaker":…, "voice":…}]}`. Unary output: WAV, 24 kHz mono 16-bit PCM, base64 in `interaction.output_audio.data`. 30 prebuilt voices. Inline tags include `<short pause>`, `<long pause>`, `<laugh>`, `<sigh>`, `<breath>`, `<gasp>`, `<cough>`. Installed SDK: google-genai 3.8.0.
- **OpenRouter**: free-model limits 20 req/min and 50 req/day (accounts that bought <10 credits); 1000/day otherwise. `GET /api/v1/key` returns `free_model_daily_requests`. `openrouter/free` router exists and bills at the routed model's price (free models only). A negative balance can return 402 even for free models.
- **Cloudflare Workers AI**: 10,000 neurons/day free, reset 00:00 UTC; on the Free plan further operations *fail* rather than bill; on Workers Paid overage is billed at $0.011/1k neurons. Some models require a paid billing method (e.g. kimi-k2.6, glm-5.x, deepseek-v4 family) — blocked in StickFrame.
- **NVIDIA API Catalog**: `https://integrate.api.nvidia.com/v1/chat/completions` (OpenAI-compatible). build.nvidia.com advertises free inference for prototyping, but **no published numeric limits or permanent pricing guarantee** were found. StickFrame therefore seeds NVIDIA models as `UNKNOWN` until the user verifies them on their own account.
