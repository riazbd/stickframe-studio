# Agency master plan (replaces the fixed style-phase order)

## Final plan (2026-12-12)

The owner's goal: a real code-drawn animated cartoon, realistic in bodies, faces, lip sync, movement, physics, places,
weather, sound and music, with lots of variety and full-length videos, made every day for free. Eight phases, worked in
order; a phase is done only after looking at rendered frames.

| # | Phase | What | State |
|---|-------|------|-------|
| 1 | Movement and physics | Planted feet in walk and run (no sliding), body dip per step; weather and light in the air (`rendering/weather.py`: sun glare and lens flare, moonlight, rain with splashes, storms with lightning and thunder, snow, fog, wind-blown leaves); weight shifts, falling and bouncing objects, hair and clothes secondary motion | feet + weather done |
| 2 | Faces and acting | Expressions that change smoothly with the words, blinks, eye darts, gestures matched to speech | next |
| 3 | Sound | A bed for every place and weather (`synth` amb_rain, amb_storm, amb_day_out, thunder after each flash), music level and ducking | started |
| 4 | Camera and editing | Shot sizes, close-ups, pushes, cuts on action, shot variety rules | |
| 5 | Pictures | Kaggle as a free batch painter before Modal; library reuse when painters are out | done: Kaggle SDXL-Lightning paints first (2026-12-12) |
| 6 | Looks | The reference styles (A1-A9, B2-B8) rebuilt as looks on the shared cartoon engine, not separate engines: palette, line, light, era places and costumes. First candidates: Amber Noir (A6), Cozy Storytelling (A4), Historical (A5), Greek Myth (B8), Painted Breeze (A8), Retro TV (B3), Pixel (B7). Built in the order the strategist's results ask for | |
| 7 | Stories and series | Recurring cast and arcs, five-second hooks, payoffs, 10-minute episodes, then 20-30 minutes once render time allows | lengths raised |
| 8 | Growth | Thumbnail and title tests, up to 6 uploads a day (YouTube free quota), Shorts cut from long episodes, other platforms once the owner connects them | uploads raised |

Styles (owner's decision 2026-12-12, replaces the Bright/Thriller split): **there are no built-in styles.** There is
one cartoon engine, `backend/styles/cartoon` (id `CARTOON`): one cast, 22 places, one rig, `weather.py`, lip sync. Each
scene's own time of day, mood and weather choose its look (`backend/rendering/mood.py`): night, storm, fog or a tense mood
gives the dark palette and tension sounds; anything else gives the bright palette. The story's words choose the music and
whether the storyboard builds suspense (`story_tone`, `film_tone`). Channels choose topics only. Old ids B1, B4 and B9
open in the engine through `registry.canonical()`, so older projects still render. A1-A9 and B2-B8 never return as
separate engines; their best ideas become scene options (palette, era places, costume) inside the same engine.

Decided 2026-12-11. The agency is the product; the studio is its factory. Every piece of work is chosen by one question:
**does it raise the channel's income?** `docs/STYLE_ROADMAP.md` is now a catalogue of looks the factory *can* build, not
an order to follow. A new style is built only when research or our own analytics say that format wins.

## Goal and the road to money

- Audience: English, mainly US (then UK, worldwide).
- Step 1, eligibility: YouTube Partner Program (1,000 subscribers plus 10 M Shorts views in 90 days, or 4,000 long-form
  watch hours). Shorts are the growth engine.
- Step 2, revenue: Shorts RPM is low (cents per 1,000 views). Long-form videos in the same niches earn many times more per
  view, so once Shorts show which topics work, the best topics also become long videos.
- Step 3, reach: the same videos also go to TikTok, Instagram Reels and Facebook Reels.

## Architecture

```
            research (US trends)      own analytics (views, retention, subs)
                       \                 /
                        strategist  ── picks niche x look x format x hook, learns every day
                             |
   factory:  idea -> script (stage repair) -> storyboard -> PAINT places -> narration -> render -> QC -> judge
                             |                    |
                             |          GPU workers: Kaggle (free 30 h/week, batch)
                             |                       -> Modal (free $30 credit, capped $28)
                             |                       -> Cloudflare (free neurons) -> hand-built background
                             |
   publisher: YouTube Shorts (+ long form) -> later TikTok / Instagram / Facebook
   ops: VPS (studio.riaznur.com), self-healing ticks, media swept after upload, Telegram = results only
```

## Tracks, in priority order

| # | Track | What | Why it is first or later |
|---|-------|------|--------------------------|
| 1 | Picture quality | Best open image model, chosen by a bake-off on our own prompts (Qwen-Image-2.1, FLUX.3 image klein, FLUX.2 klein baseline). Kaggle GPU worker (free) + Modal (cap $28). The agency paints every place in every paintable style. | Agency videos currently go out with hand-built backgrounds only. Picture quality drives retention, which drives reach. |
| 2 | Motion quality | Image-to-video model for character-free shots (sky, sea, fire, city), same bake-off method. Sound effects from Freesound/Pixabay. | The judge's most common complaint is "static". |
| 3 | Data-led looks | Strategist tests looks the way it tests niches. New looks are built when research shows they win (for example painted storytime, 3D-ish explainer). | Replaces the fixed A1 to B8 order. |
| 4 | Long form | Expand the best Shorts topics into 6 to 10 minute videos, about 2 a week. | Higher income per view. Needs topics proven by Shorts first. |
| 5 | More platforms | TikTok, Instagram Reels, Facebook Reels, same video re-captioned. | Needs the owner to connect each account once; everything else is automatic. |
| 6 | Reliability | Ticks heal themselves, no error lists in Telegram, a weekly strategy report. | Continuous. |

## Rules that stay

- Free only: never a paid model; GPU spend only from free credit with hard caps.
- Nothing large on the VPS disk or Drive: media is deleted after upload.
- Never claim quality without looking at frames.

## Decisions log

- 2026-12-11, image bake-off (same 6 prompts, seed 7; frames compared by eye):
  - **MiniMax-H3-Image** follows each style's look best (flat 2D cartoon with contours, true pixel art, clean voxels).
    204 GB on the volume, H200, 37 s load, about 4 s a picture at 768x1344. **First choice**, inside its own monthly
    share (`painter.h3_cap_usd_month`, default $18) because a video costs about 5x Qwen.
  - **Qwen-Image-2.1 + Lightning v2-RL (4 steps)**: richest light and detail but pulls every style toward one painted
    film look; L40S, 26 s load, 6.6 s a 1152x2048 picture, about $0.04 a video. **Second choice.**
  - FLUX.3 image klein: good, painterly, a few mistakes (doubled monitor, empty half frame). Not used.
  - FLUX.2 klein (old default): clearly weakest (grey slab on the coast street, flat light). Retired.
- 2026-12-11: prompts never name people (no-negative-prompt models draw what is named, even after "no"); every painting
  is checked by a free Gemini vision model and repainted once if it shows a person or writing.
- 2026-12-11: each place gets up to 3 viewpoints (main, reverse angle, corner), painted from the main view as the
  reference, alternating over the scenes: the judge rejected B4 videos for one background in every frame.
- 2026-12-12: Kaggle paints first with SDXL base 1.0 + the full SDXL-Lightning 8-step UNet on 2x T4 (model load ~130 s, ~5 s a 1 MP picture per GPU, up to 24 pictures a batch). Qwen on a T4 is too slow and needs bf16; the LoRA route fails on Kaggle's peft/torchao. Order: Kaggle -> Cloudflare -> Modal -> library -> hand-built. Earlier note: Kaggle Qwen (GGUF Q8 + 4-bit text encoder on T4) was considered;
  video bake-off (LTX-2.5 distilled, MiniMax-H3 video INT4, SANA-Video 2.5) for character-free shots.
