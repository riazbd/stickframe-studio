# Video quality standard

Date: 2026-12-15. Applies to the redesigned pipeline (`VIDEO_PRODUCTION_STRATEGY_REDESIGN.md`). Status: proposal.

## Principles

1. **A defect is a defect.** A clear visual defect fails the video whatever any score says. No AI score can overrule a failed hard check (audit F19: a video passed at 7.52 while its own judge listed floating characters).
2. **Check what the viewer sees and hears**, at full size and in motion, not a 270-pixel still sheet (audit F18).
3. **Every check must be calibrated** against the owner's own judgement before it is trusted to publish.
4. **Nothing publishes without the owner** until the calibration in section 5 says the checks agree with them.

## 1. Hard checks (deterministic; any failure blocks)

| Check | Rule | Tool |
|---|---|---|
| Technical | No black or frozen frames over 0.5 s, resolution and fps per format, AAC 48 kHz, file plays | existing `quality/technical.py` |
| Loudness | Integrated −14 LUFS ±1, true peak ≤ −1 dBTP, no clipping | existing mixer report |
| Narration coverage | Every script segment is placed in the timeline and audible | existing factory check |
| Captions | Every word shown within ±0.15 s of its narration time; inside the safe area; never over the shot's subject box | caption engine plus shot spec |
| Shot length | Every shot 1.2 to 4.0 s; none longer than 6 s even with a reason | shot list |
| Repetition | No picture used twice (perceptual hash distance above a set threshold), except a named callback | new, hash compare |
| Variety | At least 4 shot types in any 30 s; never 3 of one type in a row | shot list |
| Place continuity | Every shot's place equals the story's place unless the script moves | storyboard |
| Exact text | Code-drawn text equals the script's text (times, numbers, words) | renderer, by construction |
| Faults left | Any fault the frame or layout checks leave is a failure, not a log line (audit F17) | factory |
| Free only | No call to a paid or unknown-cost model during the run | existing eligibility log |

## 2. Per-shot vision checks (free vision models; any "no" fails the shot)

Each shot is checked once, as a full-size still from the middle of the shot, with yes/no questions:

- Does the picture show the shot's subject (from the shot spec, for example "a laptop with a dark screen on a desk")?
- Is the picture free of human faces? (for shot types that must not have them)
- Is the picture free of painted writing, letters or logos?
- Are hands, if any, whole and natural (five fingers, attached to an arm)?
- Is the picture free of obvious errors (melted objects, doubled objects, objects cut in half by the frame edge)?

Rules: two different free models answer; a shot passes only if neither says "no" to a defect question. A failed shot is repainted once; if it fails again the video fails, and the shot and the answers are kept for review.

## 3. Whole-video review (advisory)

The existing judge keeps running and records scores for each key. It **cannot pass** a video that failed sections 1 or 2. It can fail one: any problem it lists that matches the defect list in section 4 is treated as a defect to be checked by the owner during calibration.

The judge is extended to see more than stills: a sheet of one frame per shot (not 12 frames per video) at at least 480 pixels wide, plus the narration text under each frame, so it can say whether picture and words agree.

## 4. Defect list (what the owner and every check look for)

| Defect | Example from the audit |
|---|---|
| Something floats or sits on nothing | Figure on air above a laptop (v1797320093) |
| Picture does not match the words | Night bridge for "the bridge of your nose" |
| Text that means nothing | "50" over a head (v1797266532) |
| The same picture again and again | Judge "repetitive" 50 times |
| A shot held too long with nothing happening | 14.9 s scene (v1797314526) |
| A shot too short for its words | 1.7 s for a long line (v1797314526) |
| Broken hands, faces or objects | painter rejects already logged |
| Captions cover the subject or fall out of sync | judge "text" 47 times |
| Sound too loud, too quiet, or music over the voice | mixer report |

## 5. Calibration

1. The owner marks 20 earlier videos (from the 152 kept as evidence) as "would publish" or "would not". No new viewing tool is needed; contact sheets and links are enough.
2. Every check in sections 1 to 3 is run on those videos.
3. A check is trusted when it rejects every video the owner rejected. A check that lets an owner-rejected video through is tightened or replaced.
4. The same is repeated on the pilot and on the first 10 videos of the new pipeline, which the owner watches at normal speed before any upload.
5. Automatic publishing comes back only after the owner says so, in their own words.

## 6. Success measures after relaunch

| Measure | Target | Source |
|---|---|---|
| Owner approval of reviewed videos | 8 of 10 or better before automatic publishing returns | owner |
| Hard-check pass rate | above 80% of finished renders | factory log |
| Judge keys (advisory) | people/grounded no longer applicable; match and variety above 6.5 | judge record |
| Viewer retention | above the channel's current Shorts average, measured after 20 uploads | YouTube Analytics (existing code) |
| Cost | $0 | budget guards |
