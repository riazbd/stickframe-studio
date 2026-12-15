# Voice direction and TTS forensic audit

Phase A document 4 of 9. Labels as in AUTONOMOUS_FILM_PRODUCTION_ARCHITECTURE.md section 0. Every value below was read
from source on branch `redesign/illustrated-film` at `4392126`. No TTS was run for this audit.

## 1. The chain as coded

Order: Orpheus (Groq) first, Chatterbox (Kaggle T4) second. Kokoro only when `tts_kokoro_last_resort` is set or Kaggle
is not configured (`kokoro_allowed`); the owner's rule is never Kokoro. Gemini TTS is gated off (`gemini_voice_on`,
`tts_gemini` False). A video is voiced whole by one engine or fails.

## 2. Orpheus (spec 6.1)

| Item | Value | Label | Evidence `backend/providers/orpheus_tts.py` |
|---|---|---|---|
| Service | Groq `/audio/speech` | IMPLEMENTED | `synthesize` |
| Checkpoint | `canopylabs/orpheus-v1-english` (Groq hosted; the exact weights behind Groq's name are Groq's) | IMPLEMENTED / weights UNVERIFIED | line 34 |
| Request body | `{model, input, voice, response_format: "wav"}` | IMPLEMENTED | line 164 |
| Speakers | male daniel, troy, austin; female hannah, diana, autumn; defaults daniel and hannah | IMPLEMENTED | lines 43 to 44 |
| Speaker choice | by the gender of the Gemini voice name stored on the project (Puck counts as male), override in settings `orpheus_voice_male` / `_female` | IMPLEMENTED | `GEMINI_MALE`, settings keys |
| Prompt format | plain text only | IMPLEMENTED | `clean_text` strips `<...>` tags and turns Gemini style tags into punctuation (`kokoro_tts.clean_text` lines 118 to 124) |
| Emotion or vocal direction tags | none are sent | PLANNED | no tag reaches `input` |
| Sampling parameters | none sent; Groq defaults apply | UNVERIFIED (defaults unknown) | body has no temperature or similar |
| Chunking | at most 200 characters: split at sentence ends, then at `, ; :`, then at spaces; short sentences merged into one request when they fit | IMPLEMENTED | `MAX_CHUNK` line 35 |
| Stitching | 0.08 s of digital silence between pieces, no crossfade | IMPLEMENTED | `JOIN_PAUSE_S` line 42 |
| Output | 16-bit WAV decoded and averaged to mono | IMPLEMENTED | decode path in `synthesize` |
| Free limits | 95 requests and 3,400 tokens per day (Groq allows 100 and 3,600), 9 per minute, up to 240 s of rate waits | IMPLEMENTED | lines 36 to 41 |
| Fit check | a video starts only if all of it fits today's allowance | IMPLEMENTED | `fits` line 123 |
| Terms refusal | blocks Orpheus for one hour | IMPLEMENTED | refusal handling |
| Retries | only for rate limits; never for quality | PARTIAL | no quality retry exists |

Consequence: Groq counts about one token per character, so a day holds about 3,400 characters, which the code
comment puts at about four 150-word Shorts (lines 38 to 41). A long video (up to 1,100 words, `WORDS_FOR` in
`chatterbox_tts.py` line 109) never fits Orpheus and goes to Chatterbox.

## 3. Chatterbox (spec 6.1)

| Item | Value | Label | Evidence `backend/providers/chatterbox_tts.py` |
|---|---|---|---|
| Runs on | a Kaggle notebook `stickframe-voice`, T4 GPU, pushed by the server | IMPLEMENTED | SLUG, kernel template |
| Package | `pip install -q chatterbox-tts torchvision==0.21.0`; chatterbox-tts not pinned | IMPLEMENTED / version UNVERIFIED | line 52 |
| Model variant | `ChatterboxTTS.from_pretrained(device="cuda")`: the English base model, Hugging Face revision not pinned | IMPLEMENTED / revision UNVERIFIED | line 59 |
| Generation | `m.generate(s, audio_prompt_path=prompt, exaggeration=0.5, cfg_weight=0.5)` | IMPLEMENTED | line 70 |
| Temperature, top-p, repetition penalty | package defaults | UNVERIFIED | not set in code |
| Output | `ta.save(..., m.sr)` (24 kHz per the module's SR), then resampled to 48 kHz on load by FFmpeg | IMPLEMENTED | line 71; `audio_io.load_any` |
| Chunking | at most 280 characters using Orpheus's splitter; at most 400 pieces | IMPLEMENTED | lines 35 to 36 |
| Stitching | 0.12 s of digital silence between pieces, no crossfade | IMPLEMENTED | line 37 |
| Reference audio | the newest Orpheus segment of the same voice of at least 4 s; else a cached `voice_refs/orpheus_<voice>.wav`; else Orpheus reads a fixed line (REF_LINE) | IMPLEMENTED | lines 141, 174 to 192 |
| Reference processing | trim to first and last sample above 0.01, hard cut at 9 s (can cut inside a word), peak to 0.9, written at 16 kHz mono | IMPLEMENTED | lines 146 to 157 |
| Downsampling of the reference | `np.interp`, linear, no anti-alias filter | IMPLEMENTED, quality risk | line 192 |
| Male voice with no reference | refused (the default Chatterbox voice is female) | IMPLEMENTED | line 243 |
| Queue | waits up to 90 min for a free Kaggle slot, polls every 20 s, run limit 50 min, repush at most twice, one lock file | IMPLEMENTED | BUSY_WAIT_S line 86 and nearby |
| Run record | `result.json` with pip, load and per-piece seconds, errors, fatal | IMPLEMENTED | kernel template |
| Package versions in the run record | not recorded | PLANNED | `result.json` fields |
| Watermark | upstream Chatterbox adds an inaudible Perth watermark | UNVERIFIED on the installed version |

### 3.1 Risks found
1. Clone of a clone. Chatterbox copies an Orpheus voice, which is itself synthetic. Artefacts in the reference are
   copied too.
2. Reference sample rate. The reference is stored at 16 kHz. Upstream Chatterbox loads the prompt at 24 kHz for its
   decoder conditioning, so the top of the spectrum is missing from what it copies (inference from upstream source;
   must be confirmed on the installed version).
3. Hard 9 s cut. The reference can end mid-word.
4. No prosody carry-over. Each piece is generated alone, so pitch and pace reset every 280 characters, and the joins are
   plain silence.
5. Unpinned versions. A pip or Hugging Face update can change the voice between two videos with no record.

## 4. Post-processing (both engines)

`backend/audio/narration.process_segment` (lines 99 to 135): decode to mono 48 kHz, trim edges at -45 dB with 0.04 s
pad, level the active speech to -20 dB RMS, soft clip (tanh) only if the peak exceeds 1.3, else scale under 0.89.

Issues it raises: too_short, silent (errors); source_clipping, long_silence over 1.6 s, duration_mismatch only when
the real length is more than 2.2 times or less than 0.4 times the estimate (warnings).

| Spec 6.6 check | Present? | Label |
|---|---|---|
| Missing or repeated words | no word check of any kind | PLANNED |
| Pronunciation | no | PLANNED |
| Prosody, pauses, sentence boundaries | long silence only | PARTIAL |
| Clipping | yes | IMPLEMENTED |
| Consistency across segments | level only | PARTIAL |
| Truncation | only through the loose length ratio | PARTIAL |

Measured on the pilot: the 16 Chatterbox clips (`/work/pilot/narr`, 48 kHz mono 16-bit after processing) ran 15 to 35%
shorter than the estimates. A dropped sentence would shorten a clip by a similar amount and still pass the 0.4 ratio,
so the current gate cannot tell a fast read from a missing sentence.

## 5. Pilot narration provenance
Cut 8 used 16 Chatterbox clips made 2026-12-15 07:56, following the Orpheus voice chosen for the project (Gemini name
Puck, so Orpheus daniel). Source: file names `seg_NNN_chatterbox_20261215-0756xx.wav`, `/work/pilot/script.json`
`src` fields. Which reference clip was used is not recorded in the output (UNVERIFIED).

## 6. Controlled voice benchmark (spec 6.2, design)

Purpose: decide with ears, not scores, which engine and settings become the default.

- Scripts: four, each about 120 words: conversational, reflective, energetic hook, serious persuasive. Written once,
  reviewed by the owner, frozen in `bench/voice/scripts/`.
- Candidates: Orpheus daniel and hannah as coded; Chatterbox as coded; Chatterbox with a 24 kHz reference, a sentence-
  aligned reference cut, and exaggeration 0.35 and 0.7; Orpheus with emotion tags if Groq accepts them (checked on the
  free tier first). Only free engines.
- Control: same text, same post-processing, loudness matched to -20 dB active RMS, file names blinded (A to H).
- Machine measures beside each file (information, not a verdict): word error rate from a free CPU speech recogniser,
  speaking rate, pause lengths at sentence ends, pitch range, clipping.
- Human judgement: the owner listens blind and ranks naturalness, clarity, emotion fit and consistency per script. The
  key is revealed only after ranking.
- Budget: within one day's Orpheus allowance and one Kaggle voice run.

## 7. Voice identity (spec 6.3, design)
`voice_spec.json` holds the channel's voice: engine, speaker, reference clip id and checksum, package and model
versions, pitch and rate ranges measured from the benchmark winner. Any change of engine, speaker or version is a new
identity version and is logged on the film.

## 8. Per-segment performance (spec 6.4, design)
For each segment: intent (inform, tease, reassure, warn), energy 0 to 1, pace (slow, normal, quick), pause before and
after, emphasis words. Mapping per engine:
- Orpheus: punctuation and sentence shaping; emotion tags only if the benchmark shows Groq honours them.
- Chatterbox: `exaggeration` and `cfg_weight` per segment within tested bounds; pace through chunk boundaries.
Pauses are added in post with measured lengths, never by stuffing punctuation.

## 9. Semantic chunking (spec 6.5, design)
Chunks follow meaning: whole sentences, never more than the engine's limit, never splitting a name or a number, and
each chunk carries the previous sentence as context only where the engine supports it. Joins use a short crossfade on
the room tone instead of digital silence, with the pause length from the performance spec.

## 10. TTS quality gate (spec 6.6, design)
For every segment, after synthesis:
1. Transcribe with a free CPU recogniser (for example a small Whisper model run on the dev box; licence and size to be
   confirmed in Phase B).
2. Align transcript to script: missing, inserted or repeated words fail the segment.
3. Forced alignment gives real word times; these replace the estimates in `captions.engine.word_timings`.
4. Check: clipping, truncation (last word present and not cut), pause lengths, rate within the identity range, level.
5. Failed segments are regenerated alone, up to two times, then the film is held, not shipped with a bad line.
6. The Voice critic report lists every segment with its results (FILM_QUALITY_AND_ACCEPTANCE.md).

## 11. What only the owner can judge
Naturalness, emotional fit and whether the voice is the channel's voice. The benchmark gives the owner blinded files and
measured facts; it does not decide.
