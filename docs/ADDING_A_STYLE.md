# Adding a style

> Superseded 2026-12-12: StickFrame has no built-in styles any more. One cartoon engine (`backend/styles/cartoon`)
> picks each scene's look from its time of day, mood and weather. See `AGENCY_PLAN.md`. Kept for history.

A style is one package, `backend/styles/<id>/`, plus one line in `backend/styles/registry.py`. Nothing else in the platform branches on a style id. `tests/test_platform.py` fails if a quoted id such as `"B4"` appears outside `backend/styles/` or in the UI.

## The package

Copy the module layout of `b4/` (or `b1/` for a flat daylight style). Each module owns one concern:

| Module | Holds |
|---|---|
| `visual_identity.py` | `INFO` (name, tagline, description, narration and sound direction), `TRAITS`, `VISUAL_RULES`, `VERSION` |
| `style.py` | The `StyleDefinition` subclass that wires the modules together |
| `character_system.py` | Cast, proportions, poses, gait, drawing |
| `expression_library.py` | Faces |
| `backgrounds.py` | Hand-built backgrounds (always needed: they are the fallback when no painting exists) |
| `props.py`, `lighting.py`, `typography.py`, `color_palette.py` | Drawing details |
| `motion_rules.py`, `camera_rules.py`, `opening_templates.py` | Motion density, shot planning, the hook |
| `sound_design.py` | Music profile, ambience, action sounds |
| `quality_validator.py` | Scene checks and visual review criteria |
| `thumbnail.py` | The publishing thumbnail title |
| `paint_kit.py` | Optional: the scene painter prompt kit. Leave it out and the style is never painted. |

A style never imports another style's package. Shared drawing tools live in `backend/rendering/`, `backend/painting/` and `backend/styles/kit/`.

The kit holds the pen tools that B9 introduced. Use them in any style where a pen draws on screen:

- `pen.py`: strokes, organic paths, loops, arrows, inking.
- `pen_schedule.py`: one serial pen per canvas, beat-by-beat pacing, the stroke ledger.
- `lettering.py`: single-stroke handwriting, built from the Hershey-derived pen alphabet. Exports must ship `kit/data/HERSHEY_NOTICE.txt`; return it from `license_files()`.

## Traits

`StyleTraits` (`backend/styles/base_style.py`) is everything the platform needs to know:

| Trait | Used by |
|---|---|
| `engine` | UI grouping: `"code"` for the B engine, `"model"` for the A engine |
| `look` | Badge and style-card colours (`paper`, `ink`, `accent`) |
| `char_height` | Scene runtime: character height in design units for (Short, long) |
| `lit` | Whether the ambient level and light map darken night scenes |
| `default_time_of_day` | Previews, the rule builder, the asset library |
| `preview_background`, `preview_lights` | Character and prop previews, the style-card thumbnail |
| `prop_reveal` | `"pop"` (scale overshoot; `draw_on` draws the line) or `"fade"` |
| `opening_scrim` | Darken behind the opening title until it ends |
| `rule_profile` | Offline storyboard builder: `"explainer"`, `"thriller"` or `"whiteboard"`. A style's own draft rules go in `rule_draft()` |
| `content_keywords` | Idea scoring (style fit) |
| `publish_category` | YouTube category suggestion |
| `variants` | `(id, label)` pairs. The first is the default. |
| `extra_actions` | Style-only storyboard actions (`schema.STYLE_ONLY_ACTIONS`, e.g. `"drag"`). They are offered to the AI, and kept by the sanitiser, only for styles that list them |

## Optional hooks

Override these on the `StyleDefinition` when the defaults do not fit:

| Hook | Default | Example |
|---|---|---|
| `draw_caption(img, text, t, ctx)` | `False`: the TTF caption style is used | B9 writes captions with the pen alphabet in gray |
| `motion_profile(runtime, step)` | Joint, prop and light motion | B9 adds pen activity, because the drawing is the motion |
| `storyboard_notes()` | `info.animation_summary` | Direction text for the AI storyboard prompt |
| `rule_draft(scenes, script, fmt)` | Unchanged | B9 pairs scenes into canvases: figure and object, then relation and result |
| `link_scenes(scenes, fmt)` / `finish_film(scenes, fmt)` | Nothing | B9 carries finished ink across `continue_canvas` scenes as `predrawn` elements, and ensures one editor drag per film |
| `license_files()` | `[]` | Third-party notices copied into every export, plus a credit line |

## Variants

A variant, such as A1 light and dark, is a project setting (`settings.style_variant`) inside one style, never a separate style.

- `get_style(id, variant)` and `style_for(project)` return a copy with `.variant` set. Draw code reads `self.variant`.
- The variant is part of every scene's render hash, so changing it re-renders.
- Unknown values fall back to the first variant.

## Definition of done

The full list is in `docs/STYLE_ROADMAP.md`. In short:

- The style is registered and has its own sample in `scripts/make_samples.py`.
- Tests cover its vocabulary, a storyboard, and a rendered scene.
- A rendered sample was reviewed frame by frame.
- If drawing code that other styles use changed, `RENDERER_VERSION` was raised.
- `BUILD_STATUS.md` is updated.
