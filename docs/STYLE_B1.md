# Style B1: Minimal Line Art

> Superseded 2026-12-12: StickFrame has no built-in styles any more. One cartoon engine (`backend/styles/cartoon`)
> picks each scene's look from its time of day, mood and weather. See `AGENCY_PLAN.md`. Kept for history.

*Hand-drawn visual explanations on warm paper.* Version 1.0.0, in `backend/styles/b1/`.

B1 builds an idea step by step. A few expressive stick figures act it out, marker-coloured props carry the meaning, and large hand-lettered scene text names the point. It suits:

- what-if scenarios, explainers and visual metaphors;
- science, psychology and personal growth;
- workplace stories, everyday observations and funny hypotheticals.

## Visual identity

| Element | Rule |
|---|---|
| Background | Warm paper `#FDFDFC` with an extremely faint square grid (3.6% opacity). The caption band stays solid paper. No visible grain or parchment. |
| Line | Thin ink `#1f2330`, about 0.58% of figure height, with a gentle pressure taper. *Line boil*: the wobble is redrawn every 1/8 s, so lines feel alive without moving. |
| Characters | Slender, about 4.3 heads tall, with a paper-filled round head, a single-line torso and limbs, and small oval hands and feet. |
| Props | Recognisable hand-drawn objects with off-register marker fills. Marker colours are used sparingly: red, yellow, green, blue, pink, orange. |
| Composition | One dominant idea per shot and generous negative space. Text and faces stay out of the caption band. |
| Portrait (9:16) | Composed natively: headline in the upper third, action in the middle, captions in a reserved band at about 73% of the height, above the platform UI. |

## Cast

Five original characters, each with consistent proportions, hair and accent colour:

| Name | Id | Role |
|---|---|---|
| Pip | `b1_pip` | curious everyday hero |
| Juno | `b1_juno` | quick-thinking friend |
| Theo | `b1_theo` | sceptic / scientist |
| Ada | `b1_ada` | mentor / expert |
| Kit | `b1_kit` | child |

**Expressions:** neutral, happy, sad, angry, afraid, surprised, shocked, confused, curious, worried, determined, embarrassed, exhausted, relieved, smug.

**Poses:** 28, from `idle`, `talk` and `think` to `jump_prep`/`jump_air`/`land`, `push`/`pull`, `embrace` and `lying`.

**Backgrounds:** blank, room, bedroom, office, kitchen, classroom, hallway, street, city, forest, field, beach, space, lab, rooftop, store. All are light line drawings that never compete with the figures.

## Typography

- **Scene text:** Caveat (hand-lettered). Emphasis words get a marker colour and a hand-drawn underline. The text reveals by drawing on, then holds long enough to read.
- **Captions (portrait):** Caveat bold with a paper outline, quieter than scene text, highlighting the active word in marker red.
- **Captions (landscape):** Noto Sans.

## Motion

- The picture must progress **at least every 2.5 s**: draw-on reveals, expressions changing with the narration, a character handling a prop, purposeful movement.
- A still picture with a slow zoom never counts as motion. The quality system measures character and prop motion with the camera excluded.
- Hands really touch props, with IK placing the hand on the grip point.
- Settled frames between actions keep it readable. The camera is mostly static, with occasional gentle pushes.

## Sound

- Light, gentle music: about 14 dB under the voice between lines and about 22 dB under it while speaking.
- Clear, friendly narration.
- Restrained story cues (pencil scribbles, paper rustles, pops, soft dings and chimes), always below the voice.
- All sounds are generated procedurally; there is no third-party audio.

Narration direction for Gemini: *clear, friendly, conversational, engaging, natural pacing, warm explanatory delivery.*

## Human review criteria

Shown in Publishing → Review. Each is marked pass, fail or not applicable by a person watching the final.

| Criterion | What to check |
|---|---|
| Line quality | Thin, lively, consistent ink; no broken or jagged strokes |
| Paper texture | Warm near-white paper with an extremely faint grid; no grain or parchment |
| Character consistency | Same proportions, hair and accent in every shot |
| Meaningful local animation | Faces, hands and props act on the narration; not a still with a zoom |
| Handwritten type treatment | Large short scene text is the focal point; readable at phone size |
| Semantic reveals | Elements appear in the order the viewer needs them, then hold readably |
| Object interaction | Hands genuinely touch props; cause and effect are visible |
| Caption readability | Captions quieter than scene text, inside the safe band, in sync |
| Visual rhythm | Settled frames between actions; no constant camera motion; varied builds |
| Native portrait composition | 9:16 shots composed vertically, not cropped from landscape |

## Known weaknesses (from reviewing the sample render)

- **Rule-built storyboards** use the start of each narration line as the headline, which gives "Your brain keeps a little open…". The AI storyboard path, or editing in the Storyboard page, gives short, punchy headlines. Write them yourself for anything you publish.
- **Long figure-only stretches** can look static even though they pass the motion check. Add a prop interaction or an expression change in the Animation Studio.
