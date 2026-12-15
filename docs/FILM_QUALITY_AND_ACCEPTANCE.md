# Film quality and acceptance

Phase A document 7 of 9. Labels as in AUTONOMOUS_FILM_PRODUCTION_ARCHITECTURE.md section 0.

## 1. Current state (forensic)

### 1.1 Film engine checks (`backend/film/qc.py`)
Three kinds; any failure or any unchecked item blocks (`qc.summary`: passed only with no fail and no unchecked).

| Kind | Checks | Label |
|---|---|---|
| hard | shot lengths 1.0 to 6.0 s; no long still painting (warning); no three same shots in a row; at least four shot types; neighbouring shots look different (dHash distance at least 24); a painting shown once per framing; every beat in one shot; no gaps; every word captioned; captions in the safe area; at most a third of paintings fall back; every painting checked; encoding; -14 plus or minus 1 LUFS and at most -1 dBTP; voice at least 10 dB over the bed; no unplanned black; no freeze over 3.2 s | IMPLEMENTED |
| temporal | cuts 0 to 0.6 s before their first word; words end before the next cut; narration clips never overlap; key, buzz and tick sounds over the shot that shows them; captions start within 0.15 s of their first word | IMPLEMENTED, but measured against estimated word times |
| semantic | two free vision models look at one frame per shot and answer matches, readable, defect, and read back on-screen words | IMPLEMENTED |

Cut 8: 40 checks, 39 pass. The one failure: qwen judged shot_01 (opening kinetic text) "not readable" and "defect".

### 1.2 Agency judge (`agency/judge.py`)
A frame grid of the finished Short goes to free vision models (Gemini free tier, then OpenRouter models priced at
exactly 0), two readings averaged. Pass needs an overall score of at least 6.5 and every part at least 6.0 (lines 31,
32, 162). If no model can judge, the video is held (`unjudged`). It was not run on the film pilots.

### 1.3 Gaps against the specification
| Spec item | State | Label |
|---|---|---|
| No single AI score approves a film | the agency path still publishes on the judge's score once QC passes | PARTIAL; film output is separately blocked by `film_publishing_approved` |
| Visual critic | per-frame semantic check exists; no continuity, composition or style consistency checks | PARTIAL |
| Voice critic | level, silence, clipping only; no word check | PARTIAL (see document 4) |
| Sound critic | loudness, voice-to-bed and effect placement only | PARTIAL |
| Film critic (story, pacing, arc) | none | PLANNED |
| Human review | the owner watches pilots; no structured form | PARTIAL |

## 2. Design: four independent critics plus hard checks

Each critic writes named findings with evidence (frame, time, word, measurement). No critic outputs a single number
that decides. A film is accepted only when:

1. every hard check passes (today's list, plus the new timeline validation);
2. each critic has no blocking finding;
3. the owner approves, until the acceptance record shows the system can be trusted for that kind of film.

### 2.1 Visual critic
- Per shot: the subject named by the words is visible; no broken anatomy, no unreadable or stray text; the style
  matches the brief (palette distance, line style).
- Across shots: continuity facts from the asset inventory hold; composition (subject inside the safe frame, no key
  element under captions or the Shorts interface).
- Opening title: readable at phone size (rendered text height and contrast measured in code, not only by a model).
- Models: at least two free vision models must agree; disagreement is a finding for the owner, not a pass.

### 2.2 Voice critic
From the TTS quality gate (document 4 section 10): word accuracy against the script, truncation, pauses, rate, level,
consistency with the voice identity. Blocking: any missing, repeated or wrong word; any clipped segment.

### 2.3 Sound critic
Loudness and true peak on the encoded MP4; voice-to-bed window while speaking; every cue on the cue sheet present at
its time; no effect without an anchor; silence only where the bible marks it; no music under the final line if the
bible says it stops.

### 2.4 Film critic
Reads the script, the creative brief, the shot list and the contact sheet, and answers fixed questions with evidence:
does the opening state the hook within 2 s; does the picture change when the idea changes; is the turn visible; does
the ending land the ask; does anything contradict the channel's content rules. Findings, not a score.

### 2.5 Acceptance record
Every film keeps `critics_report.json` and the owner's decision with a reason. Phase G (roadmap) uses this record to
decide where owner review can be relaxed; it is never relaxed for publishing without the owner's word.

## 3. Four-topic test (spec section 12)
Before the system is called ready, it makes four films on four kinds of topic: psychology, business, science, history.
Pass needs: four visibly different worlds and sound beds (judged by the owner side by side), all hard checks passing,
no blocking critic finding, and the owner's approval of each. Made on the dev box, never published.
