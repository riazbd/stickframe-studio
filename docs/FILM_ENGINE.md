# Film engine (backend/film)

The replacement for the puppet renderer, built from strategy D in
docs/VIDEO_PRODUCTION_STRATEGY_REDESIGN.md and judged by docs/VIDEO_QUALITY_STANDARD.md.
It lives on branch `redesign/illustrated-film`. Nothing here is on `main` yet.

## What it does

1. **Beats** (`beats.py`): the narration's word timings are split into beats of 1.2 to 4 s. Each cut lands
   0.12 s before the first word of its shot, so pictures change with the words, never after them.
2. **Plan** (`planner.py`): a free text model picks one shot per beat from a fixed menu (`shots.MENU`). Its reply is
   untrusted: `shots.sanitize` clamps every field, kinetic text may only use the narrator's own words, and
   `repair_variety` breaks up repeats. With no model, a rule planner makes a plain but valid plan.
3. **Shots**: two kinds.
   - Code-drawn, exact and free: `screen_doc` (typing, backspace, highlight, lid close), `phone_notify`, `clock`,
     `kinetic_text`, `compare`, all in `graphics.py`.
   - Painted: `place_wide`, `detail_insert`, `pov`, `metaphor`. No people are ever painted.
4. **Paintings** (`paint.py`), free providers only, in this order: checked cache, Kaggle SDXL-Lightning
   (2 candidates per shot, up to 2 rounds), Cloudflare FLUX schnell while its free daily quota lasts, a crop of a
   passing painting of the same room (the object found by a vision model), and last a text card with the spoken words.
   Every picture is judged by free vision models before use (`vision.judge_painting`): a person, writing or an abstract
   pattern fails it on any model's word.
5. **Edit** (`editor.py`): camera moves inside each picture, captions from the word timings, sound effects tied to
   what is on screen (keys, buzz, chime, tick, lid thud), music ducked under the voice, room tone, -14 LUFS.
6. **Checks** (`qc.py`), all blocking:
   - hard: shot lengths, variety, coverage, every word captioned, safe area, fallbacks, encoding, loudness, black and
     frozen picture;
   - timing: cuts against words, captions against words, sounds against the shot that shows them;
   - meaning: up to two free vision models look at a frame of every shot with the words spoken over it. Any model's
     flag fails the shot, and a shot no model could read is "unchecked", which is not a pass.
   A score is never used as proof. The report lists each check with its evidence (`report.json`), and
   `contact_sheet.jpg` shows one frame per shot with its words.

## Switches

| Setting | Default | Meaning |
| --- | --- | --- |
| `video_engine` | `film` | `film` renders with this engine; `puppet` is the old renderer, kept only as evidence. |
| `film_publishing_approved` | `False` | While False every film is marked `not_for_publishing`, and the agency refuses to upload it. |

Neither switch is in `SETTING_KEYS`, so the web API cannot change them. Changing them is a code change.

## Deploying (only after the owner approves a pilot)

1. Merge `redesign/illustrated-film` into `main`. The push deploys to the VPS. The production `paused` flag stays on.
2. Watch one film made on the VPS by the agency, end to end, with publishing still off.
3. Set `film_publishing_approved` to `True` in `backend/config/settings.py`, push, and only then turn the pause off.

## Running the pilot by hand

On the dev box: `python /work/pilot/run_pilot.py <run name> [--no-paint] [--no-vision] [--rules]`.
It reads `/work/pilot/script.json`, copies the narration from `/prod` (read only), and writes everything to
`/work/pilot/<run name>/`.

## Known limits

See the pilot report in the task for the honest state of each cut. In short: the code-drawn shots are exact and
readable, the timing and sound checks pass, and the painted shots are the weak part, because free SDXL often misses
close-ups of small objects, and vision models disagree with each other on some frames.
