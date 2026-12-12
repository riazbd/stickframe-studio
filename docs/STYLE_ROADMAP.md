# Style roadmap: all 18 styles

> Superseded 2026-12-12 by phase 6 of `AGENCY_PLAN.md`: the remaining styles become looks on the shared cartoon
> engine (realistic cartoon people, sets, weather), built in the order the strategist's results ask for.

Goal (owner's request, 2026-12-09): every style of both reference engines (A1–A9 and B1–B9 from kaomei/stickman-video-director) is available in StickFrame Studio. Any video can use any style. The terms are:

- Everything is free and local, with no credits and no paid service.
- Quality must not drop below the B1/B4 standard.

## How the styles are made here (decided 2026-12-09, after research and a live test)

The reference engines use paid services: video models for A, an AI image model for B. StickFrame uses a hybrid of free AI painting and code animation, the same pattern as the reference B engine:

| Layer | Made by | Why |
|---|---|---|
| Scenery: backgrounds, locations, large set pieces | **FLUX.2 klein 4B** (Apache-2.0, commercial use allowed) on the owner's **Modal** account (L40S), paid from the $30/month free credit | Painterly quality the code renderer cannot match. A live test gave 1.3–2.5 s per 768×1344 image and about $0.06 for a whole batch with model load. Reference editing keeps a location consistent across shots. |
| Fallback painter | Cloudflare `flux-1-schnell` (free neurons, about 250 per 1024² image) | Used when the Modal budget is spent. 1024×1024 only, so portrait frames are cropped. |
| Last fallback | Procedural backgrounds (current B1/B4 code) | Always free and always available. |
| Characters, faces, lip sync, acting, props that are touched | **Code-drawn rigs per style** | Image and video models change a character from frame to frame. The owner's own trials of Wan, LTX, CogVideoX and SVD in the studio project showed faces and hands "melting". Rigs keep one character identical and fully animatable. |
| Motion | Layered compositing: parallax camera, per-layer environment motion, rig animation | Fluid and stable at no GPU cost. |
| Optional later | Image-to-video (Wan 2.2) on Modal for **character-free** ambient key shots only (sea, clouds, fire) | Off by default. Used only where morphing cannot hurt. |

Guards:

- **Modal monthly cap.** The default cap is $26 (raised 2026-12-11 when the studio project was retired), inside the free $30. Before every batch the app reads Modal's billing report and its own record, and refuses to start a batch that would pass the cap.
- **Spend limit.** The owner should also set the Modal spend limit to $0 under Usage & Billing, so nothing is ever charged to a card.
- **Kaggle (updated 2026-12-11).** The studio project is retired, so Kaggle's free 30 GPU hours a week belong to StickFrame. It is batch-only (minutes to start), which suits the unattended agency. See `docs/AGENCY_PLAN.md`; this roadmap is now a catalogue of looks, and the agency plan decides what is built next.
- **Caching and reuse.** Paintings are cached per project and location, and an approved painting is reused by every shot at that place.

Every style still has its own package (`backend/styles/<id>/`), with its own:

- character system, poses and expressions;
- painting prompt kit (style lock, negative terms, palette, reference image);
- procedural fallback backgrounds and props;
- typography and opening;
- motion, camera and sound rules;
- validator and review checklist.

A style never imports another style. Generic tools (canvas, strokes, text, painter client, compositing) live in `backend/rendering/`, `backend/painting/` and `backend/styles/kit/`.

- **Designs are original.** Several reference styles name the YouTube channels that inspired them. StickFrame follows the genre grammar, never a channel's characters, mascots or branding. A9 voxel worlds must not imitate any specific game.
- **A8 is renamed.** The reference calls it "Studio Ghibli", a real studio's name. Here it is **A8 Painted Breeze**.
- **Variants.** A1 (light / dark) and A2 (Studio Tech / Cinematic Story) have two variants each. A variant is a project setting inside one style, never a separate style.

## Definition of done (per style)

A style counts as done only when all of these hold:

1. The package implements the full `StyleDefinition` interface. The style is registered, and the UI lists it with its card, description and example topics.
2. **Original cast:**
   - at least 2 characters (5 for story-cast styles);
   - at least 12 poses;
   - at least 10 expressions.
3. **World:**
   - at least 6 background templates;
   - at least 12 props;
   - day/dusk/night where the style has lighting.
4. Opening template and caption style are defined for both landscape and portrait.
5. A sound profile is defined: bed, SFX map and music profile, all procedurally generated.
6. Validator rules and visual review criteria are written from the reference grammar.
7. A sample project is rendered to a final MP4 (portrait Short) and passes ffprobe.
8. **Visual review on real frames:** a contact sheet at 1 fps plus full-size frames are compared against the reference grammar. Problems are fixed before the style is called done.
9. Tests cover registration, a plan → render smoke test and the validator.
10. A `RENDERER_VERSION` bump if shared drawing code changed.

## Order

The work runs in phases. Each phase ends with a rendered, reviewed sample.

| Phase | Style | Core look (procedural) |
|---|---|---|
| 0a | Painter | `backend/painting/`: Modal FLUX.2 klein worker (one container per batch), Cloudflare fallback, procedural fallback, budget guard, cache, per-location reference consistency, Settings status (never shows tokens). **Done 2026-12-10.** |
| 0b | Platform | Remove every hard-coded "B1/B4" branch: schema, storyboard, scene runtime, previews, publishing, UI lists and badges, asset library, analytics, samples. Styles declare capabilities instead. Add variants and a shared `kit`. **Done 2026-12-10** (kit created with B9). |
| 1 | B9 Whiteboard Animation | Clean white board, fine black pen stroke-by-stroke drawing, grey handwritten single-line captions, select / drag / copy edits that build a diagram. **Done 2026-12-10** (sample narrated with the Kokoro fallback). |
| 2 | A1 Classic Black & White | Pure white or pure black flat canvas, hollow-head line figures, ≤3 saturated accents on props and effects only |
| 3 | B2 Colorful Hand-Drawn | Warm paper, fine ink, soft watercolour-like fills, ivory paper captions, illustrated metaphor cutaways |
| 4 | B3 Retro TV | Dark screen, luminous rounded white/grey figures, faint bloom, scanlines and analog texture, clean white text |
| 5 | B7 Pixel Theater | True pixel art (low-res grid, nearest-neighbour upscale, per-scene palettes), white pixel cast, game-like UI beats, typewriter ending |
| 6 | A9 Voxel Sandbox | Cube-head figure with square eyes, isometric-style block worlds, mechanisms with visible payoffs |
| 7 | B5 Avatar Explainer | Warm paper, original corner presenter with lip sync to narration, stickmen acting out visual metaphors, bold black/red type |
| 8 | A3 Prehistoric Cave | Rough hand-drawn lines, earthy cave and campfire worlds, white-head cartoon faces, comic pauses |
| 9 | A7 Rubber Hose | Fine-line figure with white circular face and two curved hair tufts, elastic limbs, vintage matte scenery, sage/ivory/faded red |
| 10 | B6 Meme Story Animation | Varying-weight ink, matte paint, exaggerated expressive faces (original), lateral tracking, reaction close-ups |
| 11 | A4 Cozy Storytelling | Colourful everyday locations (station, café, bedroom), gentle light, white-head slim figures, close-ups |
| 12 | A2 Modern Pop | Original capped hero; **Studio Tech**: white studio, perspective grid, cyan glass UI. **Cinematic Story**: rich lit environments |
| 13 | A5 Historical Cartoon | White heads, black mitten palms, bold outlines, era packs (Edo, Egypt, Rome …) with costumes and architecture |
| 14 | A6 Amber Noir | Orange-hooded silhouette figure, amber highlights, deep plum shadows, layered city depth, restrained camera |
| 15 | B8 Greek Mythology | Consistent 2D cartoon cast, painterly temples and palaces, warm golden light, transformation effects |
| 16 | A8 Painted Breeze | Gouache-textured skies and seas, sun-warmed stone, flat cel figures with dot eyes, wind-driven secondary motion |

Progress is recorded in `BUILD_STATUS.md` after each phase.

## Honest limits

- The reference A samples come from video models with fluid in-between motion. Here, scenery is painted by FLUX and characters move by rigs and layered animation, not model-generated frames.
- Painting needs the internet and the Modal or Cloudflare allowance. With neither, the procedural fallback renders a plainer picture, and the project records which painter made each shot.
