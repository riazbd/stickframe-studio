"""B1 — Minimal Line Art style definition."""
from __future__ import annotations

import math
from functools import lru_cache

from PIL import Image, ImageDraw

from ...animation.rig import Pose, RigProportions
from ...animation.state import CharacterState, FaceState, FrameState, PropState, TextState
from ...rendering import sketch
from ...rendering.canvas import Canvas, rgb
from ...rendering.text import get_font, keep_inside, paste_scaled
from ..base_style import CaptionStyle, RenderContext, StyleDefinition
from . import backgrounds, camera_rules, character_system, motion_rules, opening_templates, props, quality_validator, sound_design, typography
from .color_palette import INK, MARKER, PAPER
from .expression_library import EXPRESSIONS
from .visual_identity import INFO, TRAITS, VERSION, VISUAL_RULES


@lru_cache(maxsize=128)
def _rich_text(text: str, size: int, color: str, emph: tuple[str, ...], emph_color: str, max_w: int, font_name: str, weight: int):
    """Render wrapped hand-lettered text; returns (RGBA image, emphasis word boxes)."""
    font = get_font(font_name, size, weight)
    words = text.split()
    space = font.getlength(" ")
    lines: list[list[str]] = [[]]
    cur_w = 0.0
    for w in words:
        wl = font.getlength(w)
        if lines[-1] and cur_w + space + wl > max_w:
            lines.append([w])
            cur_w = wl
        else:
            cur_w = cur_w + (space if lines[-1] else 0) + wl
            lines[-1].append(w)
    asc, desc = font.getmetrics()
    lh = int((asc + desc) * 0.98)
    widths = [sum(font.getlength(w) for w in ln) + space * (len(ln) - 1) for ln in lines]
    W = int(max(widths or [1]) + size * 0.4)
    Hh = int(lh * len(lines) + size * 0.4)
    img = Image.new("RGBA", (W, Hh), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    boxes = []
    line_boxes = []
    emph_l = {e.lower().strip(".,!?") for e in emph}
    y = size * 0.15
    for ln, lw in zip(lines, widths):
        x = (W - lw) / 2
        line_boxes.append((int(x), int(y), int(x + lw + size * 0.1), int(y + lh + size * 0.12)))
        for w in ln:
            is_e = w.lower().strip(".,!?\"'") in emph_l
            # paper halo: lettering stays readable over painted scenery and drawn lines behind it
            d.text((x, y), w, font=font, fill=rgb(emph_color if is_e else color),
                   stroke_width=max(2, int(size * 0.07)), stroke_fill=rgb(PAPER))
            wl = font.getlength(w)
            if is_e:
                boxes.append((x, y + asc * 0.95, x + wl))
            x += wl + space
        y += lh
    return img, tuple(boxes), tuple(line_boxes)


class B1Style(StyleDefinition):
    info = INFO
    traits = TRAITS

    def thumbnail_title(self, img: Image.Image, title: str, fmt: str) -> Image.Image:
        from .thumbnail import title as draw_title
        return draw_title(img, title, fmt)

    def config(self) -> dict:
        return {"id": "B1", "version": VERSION, "name": INFO.name, "visual_rules": VISUAL_RULES,
                "palette": {"paper": PAPER, "ink": INK, "markers": MARKER},
                "typography": {"scene_text": f"{typography.HAND_FONT} {typography.HAND_WEIGHT}", "role_sizes": typography.ROLE_SIZE,
                               "captions_landscape": "Noto Sans 600, 34/1280 width, baseline 660/720",
                               "captions_portrait": "Caveat 700 hand font in reserved band"},
                "motion": {"max_static_seconds": motion_rules.MAX_STATIC, "text_counts_as_progress": motion_rules.COUNT_TEXT},
                "camera": {"allowed_moves": camera_rules.ALLOWED_MOVES, "max_intensity": camera_rules.MAX_INTENSITY},
                "sound": {"music": sound_design.MUSIC, "ambience": sound_design.AMBIENCE},
                "opening": "b1-headline-v1",
                "characters": list(character_system.CAST),
                "quality": [c["id"] for c in quality_validator.REVIEW_CRITERIA]}

    # characters ------------------------------------------------------------------
    def characters(self) -> dict[str, dict]:
        out = {}
        for cid, b in character_system.CAST.items():
            p = character_system.proportions(cid, "short")
            out[cid] = {"id": cid, "style": "B1", **b, "geometry": {
                "head_radius_frac": p.head_r, "spine_frac": p.spine, "upper_arm_frac": p.upper_arm, "forearm_frac": p.forearm,
                "thigh_frac": p.thigh, "shin_frac": p.shin, "line_width_frac": character_system.LINE_W,
                "eyes": "big almond eyes with coloured irises", "body": "full cartoon body with clothes; outfit dressed fresh for every video"},
                "expressions": list(EXPRESSIONS), "poses": list(character_system.POSES), "version": 1}
        return out

    def proportions(self, character_id: str, fmt: str) -> RigProportions:
        return character_system.proportions(character_id, fmt)

    def poses(self) -> dict[str, Pose]:
        return character_system.POSES

    def gait(self) -> dict:
        return character_system.GAIT

    def expressions(self) -> dict[str, FaceState]:
        return EXPRESSIONS

    def draw_character(self, cv: Canvas, st: CharacterState, ctx: RenderContext) -> None:
        character_system.draw(cv, st, ctx.boil, ctx.fmt, light_dir=ctx.scene.get("_key_light_dir", -1.0),
                              cast_seed=ctx.scene.get("cast_seed"))

    # world --------------------------------------------------------------------------
    def background_templates(self) -> list[str]:
        return backgrounds.TEMPLATES

    def place_neighbours(self) -> dict[str, list[tuple[str, str]]]:
        return backgrounds.NEIGHBOURS

    def place_views(self) -> dict[str, list[str]]:
        return backgrounds.VIEWS

    def paint_kit(self):
        from .paint_kit import kit
        return kit()

    def render_background(self, spec: dict, w: int, h: int, ctx: RenderContext) -> Image.Image:
        return backgrounds.render(spec, w, h, ctx.design_w, ctx.design_h, ctx.seed, ctx.fmt,
                                  salt=str((ctx.scene or {}).get("cast_seed") or ""))

    def prop_ids(self) -> list[str]:
        from ...assets.prop_geometry import PROPS
        return list(PROPS)

    def draw_prop(self, cv: Canvas, st: PropState, ctx: RenderContext) -> None:
        props.draw(cv, st, ctx.boil, character_system.BASE_HEIGHT.get(ctx.fmt, 600.0))

    def draw_fx(self, cv: Canvas, fs: FrameState, ctx: RenderContext) -> None:
        for fx in fs.fx:
            p = fx.progress
            s = fx.size
            if fx.kind == "motion_lines":
                for i in range(3):
                    y = fx.y + (i - 1) * s * 0.35
                    ln = s * (0.9 - abs(i - 1) * 0.3)
                    a = math.radians(fx.angle)
                    x0 = fx.x - math.cos(a) * s * 0.3
                    pts = [(x0, y), (x0 - math.cos(a) * ln, y - math.sin(a) * ln)]
                    cv.ink(pts, INK, s * 0.05, opacity=(1 - p) * 0.8, taper=0.6)
            elif fx.kind == "impact":
                for i in range(8):
                    a = math.radians(i * 45 + 20)
                    r0, r1 = s * (0.3 + p * 0.3), s * (0.55 + p * 0.45)
                    cv.ink([(fx.x + math.cos(a) * r0, fx.y + math.sin(a) * r0), (fx.x + math.cos(a) * r1, fx.y + math.sin(a) * r1)],
                           INK, s * 0.045, opacity=1 - p, taper=0.5)
            elif fx.kind == "sparkle":
                k = math.sin(p * math.pi)
                for a in (0, 90):
                    ra = math.radians(a)
                    cv.ink([(fx.x - math.cos(ra) * s * k, fx.y - math.sin(ra) * s * k), (fx.x + math.cos(ra) * s * k, fx.y + math.sin(ra) * s * k)],
                           MARKER["yellow"], s * 0.12, opacity=k, taper=0.8)
            elif fx.kind == "dust":
                for i in range(5):
                    a = math.radians(180 + i * 45)
                    r = s * (0.2 + p * 0.8)
                    cv.ellipse(fx.x + math.cos(a) * r, fx.y + math.sin(a) * r * 0.3, s * 0.12 * (1 - p), s * 0.08 * (1 - p),
                               stroke=INK, width=s * 0.025, opacity=(1 - p) * 0.7)

    # type ---------------------------------------------------------------------------
    def draw_text(self, img: Image.Image, st: TextState, ctx: RenderContext) -> None:
        if st.opacity <= 0.003 or st.reveal <= 0:
            return
        s = img.width / ctx.design_w
        base = typography.ROLE_SIZE.get(st.role, typography.ROLE_SIZE["headline"])[0 if ctx.portrait else 1]
        size = max(8, int(base * st.size * s))
        color = st.color or typography.ROLE_COLOR.get(st.role, INK)
        max_w = int((st.max_width or ctx.design_w * 0.86) * s)
        while True:  # a word longer than the line would run off the frame: letter it smaller
            timg, boxes, line_boxes = _rich_text(st.text, size, color, tuple(st.emphasis), typography.EMPHASIS_COLOR, max_w,
                                     typography.HAND_FONT, typography.HAND_WEIGHT)
            if timg.width <= max_w * 1.04 or size <= 12:
                break
            size = max(12, int(size * 0.9))
        # never cut off at the frame edge: a block placed near the side slides inwards
        m = img.width * 0.04
        cx = keep_inside(st.x * s, timg.width * st.scale, img.width, m)
        cy = keep_inside(st.y * s, timg.height * st.scale, img.height, m)
        if st.underline > 0 and boxes:
            d = ImageDraw.Draw(img, "RGBA")
            ox, oy = cx - timg.width / 2, cy - timg.height / 2
            for (x0, y0, x1) in boxes:
                xe = x0 + (x1 - x0) * min(1.0, st.underline)
                pts = [(ox + x0 - size * 0.05 + (xe - x0) * u / 8, oy + y0 + size * 0.06 + math.sin(u * 1.3) * size * 0.02) for u in range(9)]
                d.line(pts, fill=rgb(typography.UNDERLINE_COLOR) + (200,), width=max(2, int(size * 0.14)), joint="curve")
        paste_scaled(img, timg, cx, cy, st.scale, st.opacity, st.reveal, reveal_soft=max(4, size // 6), reveal_lines=line_boxes)

    def caption_style(self, fmt: str, design_w: int, design_h: int) -> CaptionStyle:
        return typography.caption_style(fmt, design_w, design_h)

    # rules ----------------------------------------------------------------------------
    @property
    def max_static_seconds(self) -> float:
        return motion_rules.MAX_STATIC

    @property
    def count_text_as_motion(self) -> bool:
        return motion_rules.COUNT_TEXT

    def ground_y(self, fmt: str) -> float:
        return 0.68 if fmt == "short" else 0.84

    def build_opening(self, scene: dict, fmt: str, setup: str, payoff: str) -> dict:
        return opening_templates.apply(scene, fmt, setup, payoff)

    def ensure_motion_density(self, scene: dict, fmt: str) -> dict:
        camera_rules.clamp_camera(scene)
        return motion_rules.ensure_motion_density(scene)

    def sound_plan(self, scene: dict, scene_start: float) -> list[dict]:
        return sound_design.plan(scene)

    def ambience_for(self, template: str) -> tuple[str, float]:
        return sound_design.AMBIENCE.get(template, sound_design.AMBIENCE["default"])

    def music_profile(self) -> dict:
        return sound_design.MUSIC

    def validate_scene(self, scene: dict, fmt: str) -> list[dict]:
        return quality_validator.validate_scene(scene, fmt)

    def visual_review_criteria(self) -> list[dict]:
        return quality_validator.REVIEW_CRITERIA

    def action_sfx(self, action: str) -> str | None:
        hit = sound_design.ACTION_SFX.get(action)
        return hit[0] if hit else None
