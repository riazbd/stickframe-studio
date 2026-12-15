# Phase B: voice reliability (2026-12-15)

Branch `redesign/illustrated-film` only. Production stays paused; nothing here is merged, deployed or published.
The owner reviews the voice samples before the next phase. Cut 8 (`/work/pilot/run8b` and its narration) was
read, never changed, and is still the experimental baseline.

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
all through the same 16 kHz Opus copy. These numbers do not measure naturalness; the owner's listening does.

## Limitations

- Claude cannot hear. Every quality statement here is a measurement or a transcription, not a listening judgment.
- Whisper has a language model and can "hear" the script's word when the audio says something close, or mishear a
  short word; the local aligner is a second opinion, not a referee.
- Chatterbox's speaker encoder still reads only the first 6 s of the reference at 16 kHz inside the model.
- Every Chatterbox take carries the Perth watermark the package always applies.
- Orpheus is hosted by Groq: its weights cannot be pinned, only the model name and request ids.
- transformers, huggingface-hub and librosa versions on Kaggle are recorded per run but not yet forced.
- Free quotas: Groq Orpheus and Whisper allow about 100 requests a day each.
- The aligner runs at about 1.2x real time on the development box CPU (486 MB peak).
