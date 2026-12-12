# Style B4: Survival Thriller

> Superseded 2026-12-12: StickFrame has no built-in styles any more. One cartoon engine (`backend/styles/cartoon`)
> picks each scene's look from its time of day, mood and weather. See `AGENCY_PLAN.md`. Kept for history.

*Cinematic suspense with stark light and shadow.* Version 1.0.0, in `backend/styles/b4/`.

Ordinary places become dangerous. Original round-headed characters move through painted, outlined 2D environments lit by practical lights, while threats emerge from the dark. It suits:

- survival stories, survival rules and disaster escapes;
- urban legends, strange encounters and night-time encounters;
- psychological suspense, mystery, countdowns, and twists or dangerous choices.

## Visual identity

| Element | Rule |
|---|---|
| Drawing | Confident dark contours (`#15161d`), broad painted colour fields and restrained cel-shade patches. No photoreal or 3D look, no bloom, no crushed blacks. |
| Characters | Plain round white heads (`#f3f0e7`), tiny dark eyes, a short minimal mouth, a single black stick torso and limbs, and compact white gloves with thumbs attached at the wrist. |
| Lighting | Practical, motivated lights: lamps, flashlights, screens, street lights. A light-map floor of 34% keeps every shadow readable. Lights can flicker, fail, move or reveal. |
| Accents | Cream-white and coral typography. Coral (`#ee695b`) is reserved for danger and emphasis. |
| Composition | Half-shadowed openings, unsettling close-ups, threats emerging from darkness, strong silhouettes. |
| Portrait (9:16) | A poster title in the upper area (cream setup line, coral payoff in Anton) over the story picture, with a soft tonal transition. |

## Cast

| Name | Id | Role |
|---|---|---|
| Rowan | `b4_rowan` | protagonist |
| Mara | `b4_mara` | companion |
| Eli | `b4_eli` | younger sibling / friend |
| Officer Hale | `b4_officer` | authority figure |
| The Stranger | `b4_stranger` | threat / unknown figure |
| Pell | `b4_kid` | child |

**Poses:** the B1 set plus `cautious`, `hide` and `aim`.

**Backgrounds:** street, alley, hallway, room, bedroom, kitchen, office, forest, road, rooftop, basement, elevator, stairwell, parking, store, plus blank. Each has night, dusk and day lighting.

**Threat props** include a shadow figure (reach, eye glow), footprints, a watching eye and a mirror.

## Opening

Every B4 episode opens with a two-line hook: a **setup** ("If the light flickers three times") and a **payoff** ("stay in your room").

- Portrait: a poster treatment over a half-shadowed story picture, with a scrim that lifts as the story starts.
- Landscape: cream and coral lines.
- The payoff settles from 1.035× to 1× in 0.2 s, appearing whole rather than word by word.

Narration and story sound start on the first frame.

## Camera and the 3-second rule

- No shot lasts over **3 s**, and no unchanged principal picture lasts over 3 s.
- Longer scenes are cut into wide → medium → close → insert framings that follow the action (see [ANIMATION_ENGINE.md](ANIMATION_ENGINE.md#b4-shot-planning-backendstylesb4camera_rulespy)).
- Cuts never count as motion. Every shot needs story-relevant local action: a head turns to a noise, a door creeps open, a light fails, a shadow approaches.
- The planner keeps the lead's face above the caption band. On a Short its centre stays at no more than 62% of the frame height.

## Typography

| Use | Treatment |
|---|---|
| Hook | Nunito, cream setup and coral payoff |
| Poster payoff (portrait) | Anton |
| Captions | Rounded warm-white Nunito with a dark outline, no box, quieter than titles |

## Sound

- A continuous low ambient bed matched to the location: room tone, night city, wind, forest, electrical hum, basement, low drone. It sits about 20 dB under the voice, with clean crossfades between scenes.
- Sparse story effects, each with a visible cause: a door creak, footsteps, an electric buzz, a lock click, a clock tick, TV static.
- Tension that builds, and deliberate silence. No hit on every cut.
- All sound is generated procedurally.

Narration direction for Gemini: *suspenseful, controlled, intimate, serious, natural urgency, emotionally restrained, clear articulation.*

## Human review criteria

| Criterion | What to check |
|---|---|
| Opening suspense | Danger or mystery is visible immediately; a clear suspense question; no channel intro |
| Early narration | Narration starts with the opening, no silent pad |
| Early sound | Perceptible story-led sound from the first frame |
| First-three-second escalation | A readable principal-picture change happens inside 3 s besides the text |
| Meaningful local motion | Every shot has story-relevant local action; camera/crop/subtitle changes alone fail |
| Three-second visual-state rule | No shot and no unchanged principal picture lasts over 3 s |
| Character continuity | White round heads, white gloves attached at the wrist, coherent limbs between shots |
| Lighting quality | Stark but legible light; no crushed blacks; practical lights motivate the mood |
| Shadow treatment | Restrained cel shadows; threats emerge from darkness legibly |
| Main typography | Cream setup, whole coral payoff with the 1.035→1 settle; no word-by-word stagger |
| Caption hierarchy | Rounded warm-white captions with dark outline, no box, quieter than titles |
| Continuous ambient bed | A subtle bed about 20 dB under the voice; clean crossfades |
| Story-synchronised SFX | Each effect has a visible cause; no hit on every cut; silence used deliberately |
| Native portrait opening | Poster title upper area, story picture lower; readable at about 360×640 |
| Full video at phone size | Watched start to end at normal speed at phone size |

## Known weaknesses (from reviewing the sample render)

- **Rule-built storyboards** choose props and threats by keyword. A threat is only shown on screen when the script names one ("someone", "figure", "shadow"). Add a shadow figure or footprints in the Storyboard page when the danger is only implied.
- **The protagonist is often alone in frame**, because the rule builder uses one character per scene. Add the Stranger or a companion where the story needs them.
