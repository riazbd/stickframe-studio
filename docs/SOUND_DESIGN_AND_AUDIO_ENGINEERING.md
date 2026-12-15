# Sound design and audio engineering

Phase A document 5 of 9. Labels as in AUTONOMOUS_FILM_PRODUCTION_ARCHITECTURE.md section 0.

## 1. Current state (forensic)

### 1.1 Sources
| Finding | Label | Evidence |
|---|---|---|
| All music, ambience and effects are synthesized with NumPy from named seeds; no samples, no third-party recordings | IMPLEMENTED | `backend/audio/synth.py` docstring |
| `assets/music` and `assets/sfx` are empty | IMPLEMENTED (empty by design) | `ls assets/music assets/sfx` |
| Music profiles: three (light, tiptoe, tension) | PARTIAL | `synth.music` lines 690 to 753 |
| Ambiences: 18 named beds (room, city, wind, forest, rain, storm, office, lab and others), seamless crossfaded 8 s chunks | IMPLEMENTED | `synth.AMBIENCES`, `ambience` |
| Effects: about 30 named (click, chime, phone buzz, clock tick, whoosh, thud, door creak, footsteps on 8 surfaces, thunder...) | IMPLEMENTED | `synth.SFX`, `SFX_INFO`, `step_sound` |
| Licence | own work, safe for commercial use | IMPLEMENTED |

### 1.2 What a film uses today
`editor.sound_plan` (line 222):
- music: always `tiptoe` at -19 dB, ducked 9 dB under speech, fade in 1.5 s, fade out 2.5 s;
- ambience: `amb_room_night` (or `amb_room_soft` by day) at -33 dB for the whole film;
- effects: only those a code shot shows (keys on screen_doc, buzz on phone_notify, ticks on clock, thud on lid close),
  plus a -30 dB whoosh on a cut from a code shot into a painted shot.

So every film has the same music and the same room. Painted shots of other places have no sound of their own.

### 1.3 Mixer (`backend/audio/mixer.py`)
| Stage | What it does | Label |
|---|---|---|
| Narration bus | clips placed at their times, mono, centred | IMPLEMENTED |
| Ducking | voice envelope (20 ms windows, -38 dB threshold), 0.12 s pre-roll, gaps under 0.6 s held, attack 0.08 s, release 0.45 s | IMPLEMENTED (`duck_curve`) |
| Ambience ducking | half the music's duck depth | IMPLEMENTED |
| Bed balance | moves music and ambience together so the voice sits 15 to 22 dB above them while speaking (owner's rule of 2026-12-11), at most 12 dB either way | IMPLEMENTED (`balance_bed`, `VOICE_OVER_BED`) |
| Stereo | music and ambience get a short-delay pseudo stereo (11 ms and 17 ms); voice and effects are centred | PARTIAL |
| EQ | none on any bus | PLANNED |
| Compression | none (the narration is levelled, not compressed) | PLANNED |
| Reverb or room | none | PLANNED |
| De-essing | none | PLANNED |
| Loudness | measure with FFmpeg (EBU R128), gain to -14 LUFS (within plus or minus 20 dB), look-ahead block limiter 1.2 dB under the -1 dBTP ceiling, re-measure and trim if the true peak is still high | IMPLEMENTED |
| Stems | narration, music, ambience, effects written when asked | IMPLEMENTED |
| Report | integrated LUFS, true peak, LRA, gain, limiter reduction, clipping ratio, voice-to-bed | IMPLEMENTED |

Cut 8 measured -14.7 LUFS, -2.1 dBTP, voice 22.0 dB over the bed (`run8b/report.json`). The QC window is
-14 plus or minus 1 LUFS and at most -1 dBTP, so it passed; the voice-to-bed number sits at the top of the owner's window.

## 2. Sound Designer (design)

### 2.1 Audio Bible (`audio_bible.json`)
Written once per film from the creative brief: sonic family, music direction (tempo range, key or mode, instruments as
synth voices, where it rises and where it stops), ambience per location in the world bible, Foley palette per prop
(material, size), signature sounds, and where silence is used.

### 2.2 Music direction
- Music follows the arc: intro, under-speech bed, lift at the turn, stop or strip back before the final line.
- New synth profiles are added as code (deterministic, own licence). Library music only from sources whose licence is
  recorded per track (CC0 or a free licence that allows commercial use), checked by the Production Designer.
- Silence as a tool: the bible can mark beats with no music; the critic checks that the stop is deliberate, not a gap.

### 2.3 Ambience, Foley and effects
Each location in the world bible names its bed. Each visible action in the shot list (pick up, put down, door, steps)
gets a Foley cue from the matching material. Effects remain tied to what is on screen, as today's temporal check
already enforces for keys, buzzes and ticks.

### 2.4 Sound cue sheet (`cue_sheet.json`)
| Field | Meaning |
|---|---|
| cue_id | stable id |
| scene | shot id or range |
| start, end | seconds on the unified timeline |
| category | music, ambience, foley, sfx, sting, silence |
| purpose | why it is there |
| asset | asset id in the inventory |
| gain_db | level before the mix |
| fade_in, fade_out | seconds |
| spatial | pan (-1 to 1) and width |
| processing | eq, reverb send, filter |
| ducking | ducked by voice: yes or no, depth |
| transition | cut, crossfade, sting, stop |
| source | synth profile and seed, or library item |
| licence | from the asset record |

## 3. Audio engineering (design)
| Stage | Target |
|---|---|
| Voice EQ | high-pass near 80 Hz, gentle presence lift, de-ess; settings from the benchmark winner |
| Voice compression | light, about 3:1, a few dB of reduction, so the voice stays even without pumping |
| Room | one short, quiet room reverb per location from the bible, sent from voice and Foley only when the world calls for it |
| Music EQ | a dip around the voice's presence range under speech, in addition to ducking |
| Stereo | effects panned to where the object is in frame; voice stays centred |
| Loudness | -14 LUFS integrated, at most -1 dBTP after AAC encoding (measured on the final MP4, not only the WAV) |
| Voice over bed | stay inside 15 to 22 dB while speaking |

All of these can be done with NumPy and FFmpeg filters already on the box (no new paid dependency).

## 4. Risks
- Synth music can sound similar across films if only three profiles exist; the bible needs at least eight distinct
  profiles before the four-topic test.
- Library audio brings licence work; nothing goes in without a licence record.
- True peak is measured on the WAV today; AAC can add overshoot. The final check must read the encoded file.
