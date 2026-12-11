# Scene painter

The scene painter paints the scenery behind the characters. It paints one picture per **place**: a place is a location name, or the background template if there is no name, plus a time of day. Every shot at that place uses the same picture.

The characters, their faces and hands, and every prop someone handles are still drawn by StickFrame, so the cast stays on-model in every frame. If no painter is available, the style's hand-built background is used and the video still renders.

Styles without a painting kit are never painted. B1 is one of them, because its look is near-white paper.

## Painters, in order

| | Model | Cost | Notes |
|---|---|---|---|
| 1. Modal | FLUX.2 [klein] 4B (Apache-2.0), L40S GPU, app `stickframe-painter-v1` | Paid from the owner's Modal free monthly credit | Native 1152×2048 (Short) or 2048×1152 (long). Seeded. Uses another time of day of the same place as a reference image. |
| 2. Cloudflare | `@cf/black-forest-labs/flux-1-schnell` | About 250 of the free 10,000 daily neurons per picture | Square 1024×1024 only, cover-cropped to the frame. Accepts only `prompt` and `steps`: `seed`, `width` and `height` return HTTP 400 (checked live 2026-12-10). |
| 3. None | — | — | The style's procedural background. |

Change the order or turn a painter off in **Settings → Scene painter**.

## Money guard (Modal)

StickFrame reads Modal's own bill for the workspace before every batch. It refuses to paint when:

- the bill can't be read;
- StickFrame's spend this month plus the estimate would pass **StickFrame limit** (default $12);
- the whole workspace's metered cost plus the estimate would pass **Whole workspace ceiling** (default $28, which also covers the owner's other Modal apps).

Both limits are capped at $30, the Starter plan's monthly credit. Keep Modal's own spend limit at $0 on modal.com so credit can never turn into a bill.

Each batch is recorded in the `painter_ledger` setting. The cost is worked out from wall time plus 20 s of idle time at the GPU rate plus 15 %.

Measured on the sample:

| Container state | Wall time | Estimated cost |
|---|---|---|
| Cold (first deploy) | 203 s for 2 places | $0.13 |
| Warm | 34 s for 2 places | $0.03 |

## Credentials

If `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET` are in the keyring (Settings → API keys), StickFrame uses them. Otherwise it uses this PC's Modal login (`~/.modal.toml`). Neither is ever returned by the API.

Tests never use the PC login.

## How a painting fits the scene

All of this is in `backend/painting/scene_fit.py` and the compositor, and works for any style.

- **Set pieces.** A static door, lamp, window, bed, table, chair, tree, street light, phone booth, crates, car, mirror or TV is no longer drawn on a painted scene. A prop is static when no event touches it. The painter is told about these props instead ("It includes a floor lamp…"). A prop an event touches, such as a door that opens, stays drawn.
- **Painted lamps.** At night and dusk, bright compact light sources in the painting are found once. The scene's main light moves onto the strongest of them, so the light pool and the characters' shading agree with the picture.
- **Light events.** When the main light flickers or goes off, the frame blends toward a copy of the painting with its lamps and painted glow turned down. The painted lamps go out with the light.
- **Eye level.** Every prompt asks for a level camera at a standing adult's eye level, with the horizon slightly above the middle, an open floor in the lower third, and things at human scale. Characters' feet are at 70 % (Short) or 82 % (long) of the frame height.
- **B4 only.**
  - The painting is pushed slightly behind the cast: 5 % less contrast, a small shadow lift at night, and a slight softening.
  - The B4 light map uses a higher floor on paintings, 0.5 instead of 0.34, because a painting has its own light and shadow.
  - Each character gets a soft actor light, so thin black limbs stay readable against dark painted walls.

## Safety

- A scene can't point the renderer at an arbitrary file. Paintings are attached by the studio at render time.
  - `background.painting` coming from an AI storyboard is removed.
  - For a style without a kit, any painting reference is dropped.
  - The loader only opens `.png` files inside `projects/<id>/paintings/`.
- The AI's `background.location` is cleaned (letters, digits and a little punctuation, at most 60 characters) before it reaches a painting prompt.
- Every prompt forbids people, faces, hands, text, letters, logos and watermarks.

## Where to find things

- **UI.**
  - **Storyboard → Places**: each place with its painting, Paint / Repaint, and earlier versions to switch back to.
  - The scene editor's **Place name** and **Painted background** fields.
  - **Settings → Scene painter**.
- **API.**
  - `GET /api/painter/status[?live=true]`
  - `GET /api/projects/{pid}/paintings`
  - `POST /api/projects/{pid}/paintings/paint` with `{keys?, force?}`
  - `POST /api/projects/{pid}/paintings/{id}/activate`
  - `GET /api/projects/{pid}/paintings/{id}/image`
- **Storage.**
  - Files: `projects/<id>/paintings/<asset id>.png`.
  - Each painting is an `Asset` (kind `painting`) with a licence record.
  - Older versions are kept but inactive.
