# Creative Director and world building

Phase A document 2 of 9. Labels as in AUTONOMOUS_FILM_PRODUCTION_ARCHITECTURE.md section 0.

## 1. Current state (forensic)

| Finding | Label | Evidence |
|---|---|---|
| There is no concept or style decision step. The script goes straight to the shot planner. | PLANNED | `pipeline.make_film` steps 1 to 5 |
| The planner prompt teaches one world: examples are a bedroom desk, a laptop, a phone, a mug, a window, a lamp | BROKEN for the spec's goal | `planner.py` PROMPT, rules 3, 4, 13 (lines 24 to 90) |
| The rule planner's place is always "a small home office", at night | BROKEN for the spec's goal | `planner.py` line 115, line 307 |
| Code shots draw that same world: laptop screen document, phone on a desk, desk clock | PARTIAL | `graphics.py` `draw_screen_doc`, `draw_phone`, `draw_clock` |
| Painting prompts add "glow of a screen" at night for every subject | BROKEN for other worlds | `paint.py` LIGHT (line 34) |
| Only two looks exist, NIGHT and DAY | PARTIAL | `graphics.py` lines 23 to 42 |
| The character has fixed colours, one desk, laptop, lamp and phone | PARTIAL | `figure.py` lines 24 to 29, `_room` line 122 |
| No asset records: a painting is a cache file keyed by prompt and seed | PARTIAL | `paint._key`, `Painter._store` |
| People are banned from paintings by word filter, because painters drew broken people | IMPLEMENTED, keep | `shots.PEOPLE_WORDS`, `paint_subject` |
| No intellectual property recreations | IMPLEMENTED as a rule | DUET.md; no code check (UNVERIFIED in code) |

Cut 8 used no paintings at all: all 18 shots were code-drawn (`run8b/report.json`: 6 screen, 6 figure, 2 kinetic text,
2 phone, 1 compare, 1 clock). Its quality came from the code renderers, which is also why it cannot be a template:
every code renderer depicts the desk.

## 2. Creative Director (design)

### 2.1 Input
Script segments, title, topic tags from the strategist, the channel's standing rules (ADHD content rules, no IP
recreations, free-only), and a short memory of the last films' styles so consecutive films differ.

### 2.2 Work
1. Narrative analysis: the claim, the turn, the emotional arc per segment, what the viewer should feel at the end.
2. Concept discovery: three different concepts, each a one-line premise plus why it fits this script.
3. Style decision: pick one concept and a style family from a fixed, renderable catalogue (section 2.4). A style
   outside the catalogue is not allowed, because nothing could draw it.
4. Write `creative_brief.json`.

### 2.3 `creative_brief.json`
```json
{
  "version": 1,
  "film_id": "...",
  "premise": "one sentence",
  "arc": [{"segment": "seg_001", "beat": "hook", "feeling": "unease", "intensity": 0.6}],
  "concept_options": [{"premise": "...", "why": "..."}],
  "chosen": 0,
  "style_family": "paper_cutout",
  "palette": {"base": "#1B2A3A", "accent": "#E8A13A", "rule": "accent only on the subject"},
  "visual_motifs": ["..."],
  "sonic_family": "warm_acoustic",
  "pace": "calm",
  "differs_from_recent": ["night_desk (film 2026-12-15)"],
  "forbidden": ["people in paintings", "recognisable brands or characters", "diagnosis or treatment claims"]
}
```

### 2.4 Style catalogue (renderable today or with small Phase B work)
| Family | How it is made | Status |
|---|---|---|
| night_desk (cut 8) | code renderers plus figure | IMPLEMENTED, retired as default |
| flat_painted | SDXL Lightning or flux with palette words | IMPLEMENTED painters, prompts need the world bible |
| paper_cutout | SVG shapes with paper texture, parallax layers | PLANNED |
| diagram_motion | code-drawn diagrams, arrows, counters | PARTIAL (`compare`, `kinetic_text`) |
| ink_sketch | painters with a line-art prompt, plus code overlays | PLANNED, needs a painter test |
| archival_collage | licensed or public-domain images from free libraries | PLANNED, needs licence checks |

The Creative Director chooses; the Production Designer may veto a choice the free budget cannot make today, with the
reason recorded.

### 2.5 Guarding against sameness
A film's `style_family` and `palette` are compared with the last five films. Two films in a row in the same family need
a reason in the brief.

## 3. World building (design)

`world_bible.json` holds: locations (with time of day, light, key objects), characters (look, wardrobe, what they never
do), props, the palette, and the world's rules (for example "objects float; nothing is ever on fire"). Each later prompt
is built from the bible, not from free text, so every painting and every drawn shot belongs to the same world.

### 3.1 Asset inventory
One record per asset in `asset_inventory.json`:

| Field | Meaning |
|---|---|
| asset_id | stable id, e.g. `loc_kitchen_01`, `prop_kettle_01` |
| category | location, character, prop, graphic, texture, music, ambience, sfx, footage |
| description | what it is, in plain words |
| purpose | which beat or idea it serves |
| scene_refs | shot ids that use it |
| production_method | svg, procedural, character_renderer, painter_sdxl, painter_flux, image_to_video, library, motion_graphic, footage |
| tech_specs | size, aspect, duration, alpha, layers |
| source_metadata | model and version, prompt, seed, or library URL and item id |
| licence | own, CreativeML Open RAIL++-M, Apache-2.0, CC0, CC BY (with credit line), etc. |
| continuity | what must stay the same across shots (colour, side, state) |
| reuse | which other films may reuse it |
| fallback | what replaces it if it fails (another method, or a code card) |
| quality_status | planned, made, checked_ok, rejected (with reason), fallback_used |

The inventory is also the cost ledger: each record carries the quota it used.

### 3.2 Continuity checks
Each asset lists continuity facts ("the mug is on the left", "the kettle is red"). The Visual critic checks them on the
frames that use the asset (FILM_QUALITY_AND_ACCEPTANCE.md).

## 4. Risks
- A free text model can describe worlds the renderers cannot draw. The catalogue and the Production Designer veto
  exist for that.
- Painted people remain unreliable with free models; characters stay code-drawn until a test proves otherwise.
- Library assets need licence records before use; nothing without one is used.
