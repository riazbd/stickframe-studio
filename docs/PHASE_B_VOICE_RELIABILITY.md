# Phase B: voice reliability (2026-12-15)

Branch `redesign/illustrated-film` only. Production stays paused; nothing here is merged, deployed or published.
Owner 2026-12-15: the studio picks the voice itself from automated evaluators; nobody listens or ranks. Cut 8
(`/work/pilot/run8b` and its narration) was read, never changed, and is still the experimental baseline.

**Selected:** Chatterbox following the Orpheus `daniel` voice, 24 kHz reference, calm setting (`exaggeration` 0.35),
Orpheus as the whole-video fallback. Confidence: the ranking is stable (high by the pre-set rule), but whether
listeners would prefer it over Orpheus is only weakly supported (see "Automated voice selection").

## What changed

| Area | Change | Where |
|---|---|---|
| Pinning | chatterbox-tts 0.1.7, torch/torchaudio 2.6.0, torchvision 0.21.0; HF `ResembleAI/chatterbox` at `5bb1f6ee58e50c3b8d408bc82a6d3740c2db6e18`, every file hash-checked on the GPU before use; generation settings and seed fixed; Orpheus model, voice and every Groq request id recorded per take | `backend/providers/chatterbox_tts.py`, `orpheus_tts.py`, `segments_service.py` |
| Voice reference | The Orpheus clip is kept at its own 24 kHz (was squeezed to 16 kHz by linear interpolation), trimmed to speech, ended at a pause, levelled to -20 dB, and conditions the voice once per run (was once per line). No upsampling anywhere. | `chatterbox_tts.prepare_reference`, `reference_clip` |
| Script check | Each new clip is compared with its script: one free Whisper request per batch (word diff: missing, wrong, repeated, inserted, filler, joined, near) plus a pinned local CTC aligner. A clip with a missing, wrong or repeated word fails. | `backend/audio/speech_check.py`, `textnorm.py`, `aligner.py`, `providers/groq_stt.py` |
| Bounded retry | A failed clip is made again at most once (`MAX_VOICE_RETRIES = 1`) with the same voice; the take with fewer errors is kept and the other's files are deleted. A check that cannot run never stops narration. | `segments_service.verify/retry_failed`, `jobs/handlers._speech_check` |
| Word times | Measured word times (aligner + silence edges) are stored next to each clip, tied to its SHA-256, and used by captions (labelled `measured`) and scene cuts; a changed or unmeasured clip falls back to the labelled estimate. | `captions/engine.measured_timings`, `film/beats.words_for` |
| Aligner model | `onnx-community/wav2vec2-base-960h-ONNX` at `729c1a6730fb549c20a1c73a3d3f96f11020225e` (Apache-2.0), int8, sha256 checked | `scripts/get_aligner.py` |
| Blind audition | Same text for every voice, same seed, native 24 kHz, one gain per take to the same loudness per script, letters shuffled per script from the OS random source, key sealed by hash before the pages were built | `bench/voice/` |

## Word-time accuracy (cut 8 narration, 16 clips)

Splices (two clips joined with no gap: an exact boundary inside continuous speech, the fair test):

| Method | Word start median / p90 / worst | Word end median / p90 / worst |
|---|---|---|
| Measured (final, with edge refinement) | 29 / 56 / 60 ms | 32 / 118 / 130 ms |
| Old syllable estimate | 205 / 478 / 592 ms | 205 / 478 / 592 ms |

At pause edges the refined times are within 100 ms for every start and 87% of ends; the estimate snaps to the same
silences there, so that test favours it. Across all 141 words the old estimate differs from the measured start by
a median of 87 ms and up to 763 ms.

## Script check on cut 8

All 16 clips: Whisper word error rate 0. Two clips warned for a short word the aligner was unsure of.

## Blind benchmark (4 scripts x 5 voices, Kaggle T4, free)

| Setting | Wrong words (Whisper) | Voice match to reference (ECAPA cosine) | Energy above 8 kHz | Words/min |
|---|---|---|---|---|
| Orpheus daniel | 0 | 0.847 | -17.8 dB | 184 |
| Chatterbox, old 16 kHz reference | 1 | 0.827 | -28.6 dB | 204 |
| Chatterbox, new 24 kHz reference | 0 | 0.876 | -22.5 dB | 208 |
| Chatterbox, 24 kHz, calmer | 1 | 0.858 | -22.2 dB | 211 |
| Chatterbox, 24 kHz, more expressive | 0 | 0.863 | -21.7 dB | 199 |

The two flagged swaps ("in" heard as "and", "then" heard as "and") need confirming by ear. Voice match uses
`speechbrain/spkrec-ecapa-voxceleb` at `0f99f2d0ebe89ac095bcc5903c4dd8f72b367286` on the first 12 s of every clip,
all through the same 16 kHz Opus copy (the selection below re-measures it on the lossless files). These numbers do
not measure naturalness.

## Automated voice selection (no human listening)

`bench/voice/voice_eval.py` scores the 20 blind WAVs themselves (the Chatterbox clips rebuilt byte for byte from the
benchmark run and checked by SHA-256; the Orpheus clips carried losslessly). Everything runs free on Kaggle (T4 GPU
and CPU) and the dev box. Results: `bench/voice/results/` (no audio in the repository).

| Evaluator (pinned) | Measures | Caught the known-worse copies |
|---|---|---|
| DNSMOS (speechmos 0.0.1.1, ONNX) OVRL / SIG / P.808 | predicted listener quality | 15 / 14 / 13 of 16 (P.808 misses flattened pitch) |
| Distill-MOS 0.9.1 | predicted listener quality | 16 of 16 |
| Audiobox Aesthetics @9b1dd8e5 (PQ, CE) | production quality, enjoyment | 16 of 16 each |
| TorchAudio SQUIM (STOI, PESQ, SI-SDR) | intelligibility, distortion | 15 / 16 / 15 of 16 |
| Qwen2-Audio-7B-Instruct @0a095220 | ratings 1-9 for naturalness, prosody, pacing, clarity, artifacts, style; pairwise preference; a short critique | 5 to 12 of 16; pairwise 0.47-0.52 for every copy |
| Praat (parselmouth 0.4.7) | pitch variation and range, jitter, shimmer, HNR, loudness variation | reported, not scored |
| Local aligner word times | pause placement, speaking rate, pronunciation confidence | scored |
| Whisper and ECAPA @0f99f2d0 | wrong words, speaker identity | gates |

The known-worse copies are four clips each made worse four ways (3.4 kHz low-pass, noise at 15 dB, 8 kHz mu-law,
pitch flattened to a monotone), level-matched to their source. They test whether an evaluator can tell a clearly worse
clip at all. The audio-language judge could not: it rated a telephone-band or monotone copy the same as the original
and preferred the second clip of a pair about 80% of the time, whichever it was. Its scores stay in the rule (it was
fixed before the run) but carry no weight in the reading below.

**Rule** (version 2026-12-15.1, written before any evaluator ran): each measure z-scored within a script, averaged
within its family, families weighted naturalness 0.40, prosody 0.20, pronunciation 0.15, artifacts 0.10, style 0.10,
identity 0.05. Gates: word error rate at most 1%, no clipping, ECAPA at least 0.70 to the reference and at least 0.85
between a style setting and the chosen setting on the same text. Confidence from 4,000 bootstrap resamples of scripts
and evaluators, plus leaving out each evaluator in turn.

| Configuration | Score | Chance of ranking first | Distill-MOS | Audiobox PQ | SQUIM PESQ | DNSMOS OVRL | HNR dB |
|---|---|---|---|---|---|---|---|
| Chatterbox 24 kHz calm | **0.42** | 0.83 | 4.75 | 8.07 | 4.01 | 3.34 | 10.3 |
| Chatterbox 24 kHz standard | 0.27 | 0.15 | 4.75 | 8.04 | 3.94 | 3.32 | 10.5 |
| Chatterbox 24 kHz expressive | -0.20 | <0.01 | 4.72 | 8.03 | 3.91 | 3.29 | 10.4 |
| Orpheus daniel | -0.21 | <0.01 | 4.64 | 7.97 | 3.84 | 3.41 | 12.5 |
| Chatterbox old 16 kHz reference | -0.28 | <0.01 | 4.68 | 7.90 | 3.89 | 3.43 | 10.1 |

All five pass the gates. The calm setting wins with every evaluator left out in turn, and also when only the
evaluators that caught at least 12 of the 16 worse copies are kept (0.49 against 0.25 for the standard setting).

**Per style** (one script each, chosen among the three Chatterbox settings, same speaker checked by ECAPA 0.94-0.97):

| Style | Setting | Margin over the next |
|---|---|---|
| Conversational | calm | 0.35 |
| Reflective | calm | 0.28 |
| Energetic | standard (`exaggeration` 0.5) | 0.38 |
| Persuasive | calm | 0.55 |

`backend/audio/narration_style.py` reads the style from a video's script with plain word and sentence rules (one
style per video; an opening line that is clearly a hook is read with the energetic setting), and
`backend/audio/voice_selection.py` maps it to the setting. Orpheus has no such controls.

**How much to trust it.** The gaps are small next to the known-worse copies: calm beats Orpheus by 0.11 on
Distill-MOS where flattening the pitch costs 0.29, and by 0.09 on Audiobox PQ where flattening costs 0.51. DNSMOS
OVRL and SIG rank Orpheus and the old reference first by a similar small amount, and the naturalness predictors
agree only weakly (Kendall W 0.27). Orpheus has the cleanest voice by HNR, jitter and shimmer and the longest pauses
between sentences (0.52 s against 0.45 s for calm), which these predictors do not reward. So: the pick is the best
supported by the evidence and the ranking is stable, but no automated evaluator here establishes that a listener would
find it more natural than Orpheus.

**Order in production (decided after seeing these results, not part of the pre-set rule):** Chatterbox calm first;
Orpheus for the whole video when Kaggle cannot voice it (busy, quota spent or a failed run); Kokoro only where the
owner's setting allows it. Chatterbox costs about 8 to 14 minutes of free Kaggle GPU time per video and depends on the
Orpheus reference clip already kept on the box.

## Limitations

- Nobody listened. Every quality statement here is a measurement, a model's prediction or a transcription; no human
  listening result exists or is implied.
- MOS predictors measure signal quality and catch damage; they are not proof of a natural read. The one evaluator that
  was asked about delivery (Qwen2-Audio) failed the known-worse check.
- One script per style, four scripts in all: the per-style picks are weak.
- The style reader is rule-based and English-only; a wrong style changes only expressiveness, never the voice.
- Whisper has a language model and can "hear" the script's word when the audio says something close, or mishear a
  short word; the local aligner is a second opinion, not a referee.
- Chatterbox's speaker encoder still reads only the first 6 s of the reference at 16 kHz inside the model.
- Every Chatterbox take carries the Perth watermark the package always applies.
- Orpheus is hosted by Groq: its weights cannot be pinned, only the model name and request ids.
- transformers, huggingface-hub and librosa versions on Kaggle are recorded per run but not yet forced.
- Free quotas: Groq Orpheus and Whisper allow about 100 requests a day each.
- The aligner runs at about 1.2x real time on the development box CPU (486 MB peak).
- The Kaggle carrier and evaluation notebooks (private) are left in place; nothing in them holds a key.
