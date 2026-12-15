# Character action capability matrix

Date: 2026-12-15. Code: `main` at 54cdfdc, `RENDERER_VERSION` 1.0.125.

## How it was tested

Each action in the storyboard schema was rendered alone, with the deployed renderer, in one plain scene:

- template `room` (sofa, coffee table, bookcase, plant), format long, width 1280;
- lead character `rowan`; a second character `mara` for actions that need a partner (`give`, `look`, `point`, `talk`, `embrace`);
- a cup or a box placed where the action needs one (`hold`, `pick_up`, `drop`, `push`, `pull`, `give`);
- six frames at t = 0, 0.5, 0.9, 1.3, 1.8 and 2.6 s, cropped around the character.

Sheets: `docs/audit/actions/actions_0.jpg` (idle, walk_to, run_to, turn), `actions_1` (jump, fall, sit, stand), `actions_2` (reach, hold, pick_up, drop), `actions_3` (push, pull, give, look), `actions_4` (point, wave, talk, think), `actions_5` (react, nod, shake_head, cower), `actions_6` (slump, tremble, embrace, celebrate), `actions_7` (shrug, lean_in, step_back).

Limits of this test: one room, one camera distance, one action at a time, still frames only. An action marked LIMITED here can still fail in production, where the AI storyboard stacks several actions and the room is a painting.

## Classes

- **VERIFIED**: works reliably and reads correctly in production.
- **LIMITED**: reads in this isolated test, with a stated limit; not proven in production.
- **BROKEN**: the frames show a wrong or unreadable result.
- **UNVERIFIED**: no visible result in still frames; needs a moving-picture check.

## Matrix (the 25 actions in the brief)

| Action | Schema name | Class | What the frames show |
|---|---|---|---|
| walk | `walk_to` | LIMITED | The stride reads. The figure ends behind the plant: no occlusion or space planning. |
| run | `run_to` | LIMITED | Frame 3 is an extreme lunge that reads as a lunge, not a run. Ends overlapping the plant. |
| turn | `turn` | LIMITED | Rotates from profile to front and reads. Only two facings exist (profile, front). |
| jump | `jump` | LIMITED | Crouch, arms up, airborne, land. Usable. The legs splay at take-off. |
| fall | `fall` | **BROKEN** | Pitches forward face-down; the body passes through the coffee table with no contact. |
| sit | `sit` | **BROKEN** | Sits in mid-air to the left of the chair. The chair is not the target. This is the "sits on air" fault the judge names. |
| stand | `stand` | LIMITED | Starts seated on air (inherits the `sit` fault), then stands. |
| reach | `reach` | LIMITED | Both arms go straight forward, stiff ("zombie arms"); no target unless a prop is named. |
| hold | `hold` | LIMITED | The cup is in an outstretched hand with both arms stiff. |
| pick up | `pick_up` | LIMITED | Walks to the cup, kneels, picks it up, stands holding it with both arms out. Reads, but the end pose is stiff. |
| drop | `drop` | LIMITED | The cup falls to the floor and tips over. Arm motion is minimal. |
| push | `push` | **BROKEN** | Walks to the box with arms forward; the box does not move; the hands pass over the top of the box. |
| pull | `pull` | **BROKEN** | A lunge away from the box; the box stays where it was. |
| give | `give` | LIMITED | Arm out with the cup; the receiver reaches; the cup moves to the receiver. Works only at arm's length. |
| look | `look` | UNVERIFIED | No visible change in the frames (the head turn is a few pixels). |
| point | `point` | LIMITED | Straight arm, reads as pointing. No target; the other character does not react. |
| wave | `wave` | LIMITED | Arm raised high and held; no side-to-side wave is visible in the stills. |
| talk | `talk` | **BROKEN** | Body: one arm half out. Mouth: lip sync to the **narrator's** voice (see below), so a silent listener appears to speak the voice-over. |
| think | `think` | LIMITED | The hand crosses the face rather than resting on the chin; reads as covering the face. |
| react | `react` | LIMITED | Knees bent with fists up; reads as a boxing stance more than surprise. |
| nod | `nod` | UNVERIFIED | Not visible in still frames (12-degree head motion). |
| shake head | `shake_head` | LIMITED | Swings between profile and front; reads only in motion. |
| cower | `cower` | LIMITED | Crouch with hands over the face. Reads. |
| slump | `slump` | LIMITED | Bends forward from the hips, head down. Reads as tired or defeated. |
| tremble | `tremble` | UNVERIFIED | Sub-pixel shake; nothing visible in stills. |

**Count:** VERIFIED 0, LIMITED 17, BROKEN 5, UNVERIFIED 3.

## Other actions in the schema

| Action | Class | What the frames show |
|---|---|---|
| `idle` | LIMITED | A static standing pose; fine as a still. |
| `embrace` | **BROKEN** | The lead raises fists in place and never moves to the partner. |
| `celebrate` | LIMITED | One or both arms up; reads. |
| `shrug` | **BROKEN** | Both arms forward with palms out; reads as offering, not a shrug. |
| `lean_in` | LIMITED | A slight forward lean; subtle. |
| `step_back` | LIMITED | Steps back and walks into the coffee table. |
| `enter`, `exit`, `freeze`, `expression` | not tested alone | Used in production; not separately rendered here. |

## Lip sync

Classified as **amplitude-timed, spelling-based shapes on the wrong speaker**:

- `backend/audio/lipsync.py` turns each word into mouth shapes with spelling rules (no phonemes, no model).
- It finds the narrator's voiced stretches by loudness and spreads the shapes over them in proportion.
- `scene_runtime.py` shows these shapes on any character with a `talk` event or the `talking` flag.
- The narration is a voice-over, mostly in the second person. In the four sampled storyboards no character is ever the speaker (0 `talking` flags) but there are 15 `talk` events. A character's mouth therefore follows the narrator.

This is neither viseme lip sync from phonemes nor real dialogue. It should not be described as lip sync in any document.

## What the matrix means

- The rig is good enough for a small set of **static or near-static poses** in a medium shot: stand, slump, cower, celebrate, point, turn.
- It cannot perform **contact actions** (sit on a chair, push, pull, fall onto something, embrace), **screen or hand-level actions** (typing, scrolling, holding a phone to the face), or **subtle actions** (look, nod, tremble) at the size the figure is drawn.
- The ADHD scripts are built almost entirely from the second and third groups: someone at a desk, a phone, a cursor, a clock, a glance, a sigh.
- Fixing each broken action is possible, but each fix proves one action in one room. The scripts would keep asking for actions outside the set, as F5 and F6 in the audit show.
