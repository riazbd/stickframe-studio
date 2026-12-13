"""The one cartoon engine. There is no fixed style: each scene's mood, time of day and weather (rendering/mood.py) pick
its palette, light, effects and place sounds, and the story's tone picks the music."""
from __future__ import annotations

import math
from functools import lru_cache

from PIL import Image, ImageDraw

from ...animation.rig import Pose, RigProportions
from ...animation.state import CharacterState, FaceState, FrameState, LightState, PropState, TextState
from ...rendering import sketch
from ...rendering.canvas import Canvas, rgb
from ...rendering.text import get_font, keep_inside, paste_scaled, render_text_block, wrap_text
from ..base_style import CaptionStyle, RenderContext, StyleDefinition
from . import backgrounds, camera_rules, character_system, lighting, motion_rules, opening_templates, props, quality_validator, sound_design, staging, typography
from .color_palette import CONTOUR, CORAL, CREAM, POSTER_CORAL, POSTER_CREAM, POSTER_SHADOW, TYPE_OUTLINE, TYPE_SHADOW
from .expression_library import EXPRESSIONS
from .visual_identity import INFO, TRAITS, VERSION, VISUAL_RULES


@lru_cache(maxsize=128)
def _text_img(text: str, font: str, size: int, color: str, outline: str, stroke: int, shadow_dx: int, shadow_dy: int,
              shadow_color: str, max_w: int):
    f = get_font(font, size, 900 if font == "nunito" else None)
    lines = wrap_text(text, f, max_w, stroke)
    return render_text_block([(ln, f, rgb(color) + (255,)) for ln in lines], align="center", stroke=stroke,
                             stroke_color=rgb(outline), shadow=(shadow_dx, shadow_dy) if (shadow_dx or shadow_dy) else None,
                             shadow_color=rgb(shadow_color) + (235,), line_gap=max(2, size // 10))


ACTOR_LIGHT = 0.35


def _wears(scene: dict | None, cid: str) -> str:
    w = (scene or {}).get("cast_wear") or {}
    return str(w.get(cid) or w.get(character_system.canon(cid)) or "") if isinstance(w, dict) else ""


class CartoonStyle(StyleDefinition):
    info = INFO
    traits = TRAITS

    def config(self) -> dict:
        return {"id": "CARTOON", "version": VERSION, "name": INFO.name, "visual_rules": VISUAL_RULES,
                "palette": {"cream": CREAM, "coral": CORAL, "poster_cream": POSTER_CREAM, "poster_coral": POSTER_CORAL,
                            "contour": CONTOUR, "min_light": lighting.MIN_LIGHT},
                "typography": {"hook": typography.HOOK, "poster": typography.POSTER,
                               "captions": "Nunito 900 rounded, warm-white fill, dark-gray outline, soft shadow, no box"},
                "motion": {"max_static_seconds": motion_rules.MAX_STATIC, "max_shot_seconds": camera_rules.MAX_SHOT,
                           "text_counts_as_progress": False},
                "camera": {"allowed_moves": camera_rules.ALLOWED_MOVES, "framings": camera_rules.FRAMINGS},
                "sound": {"music": [sound_design.MUSIC_LIGHT, sound_design.MUSIC_TENSE],
                          "ambience": {"bright": sound_design.AMBIENCE_BRIGHT, "dark": sound_design.AMBIENCE_DARK}},
                "look": "chosen per scene from mood, time of day and weather (bright or dark)",
                "opening": {"landscape": "hook-v1", "portrait": "portrait-poster-v1"},
                "characters": list(character_system.CAST),
                "quality": [c["id"] for c in quality_validator.REVIEW_CRITERIA]}

    def thumbnail_title(self, img: Image.Image, title: str, fmt: str) -> Image.Image:
        from .thumbnail import title as draw_title
        return draw_title(img, title, fmt)

    # characters ----------------------------------------------------------------------
    def characters(self) -> dict[str, dict]:
        out = {}
        for cid, b in character_system.CAST.items():
            p = character_system.proportions(cid, "short")
            out[cid] = {"id": cid, "style": "CARTOON", **b, "geometry": {
                "head_radius_frac": p.head_r, "spine_frac": p.spine, "upper_arm_frac": p.upper_arm, "forearm_frac": p.forearm,
                "thigh_frac": p.thigh, "shin_frac": p.shin, "line_width_frac": character_system.LIMB_W,
                "eyes": "almond eyes with coloured irises", "head": "skin-toned cartoon head with hair, cel-shaded",
                "body": "full cartoon body with clothes; outfit dressed fresh for every video"},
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
        character_system.draw(cv, st, ctx.fmt, light_dir=ctx.scene.get("_key_light_dir", -1.0),
                              cast_seed=ctx.scene.get("cast_seed"), wears=_wears(ctx.scene, st.character_id))

    def draw_grip(self, cv: Canvas, st: CharacterState, limb: str, ctx: RenderContext) -> None:
        character_system.draw_grip(cv, st, limb, ctx.fmt, cast_seed=ctx.scene.get("cast_seed"),
                                   wears=_wears(ctx.scene, st.character_id))

    # world ------------------------------------------------------------------------------
    def background_templates(self) -> list[str]:
        return backgrounds.TEMPLATES

    def render_background(self, spec: dict, w: int, h: int, ctx: RenderContext) -> Image.Image:
        return backgrounds.render(spec, w, h, ctx.design_w, ctx.design_h, ctx.seed, ctx.fmt, self.ground_y(ctx.fmt),
                                  salt=str((ctx.scene or {}).get("cast_seed") or ""))

    def paint_kit(self):
        from .paint_kit import kit
        return kit()

    def grade_painting(self, img: Image.Image, spec: dict, ctx: RenderContext) -> Image.Image:
        """Push the painting behind the cast: a little less contrast, lifted shadows at night, and a slight softening so
        its line work never competes with the characters' thin black limbs."""
        from ...rendering.mood import scene_look
        if scene_look(spec) == "bright":
            return img
        return backgrounds.grade_painting(img, spec.get("time_of_day", "day"))

    def prop_ids(self) -> list[str]:
        from ...assets.prop_geometry import PROPS
        return list(PROPS)

    def draw_prop(self, cv: Canvas, st: PropState, ctx: RenderContext) -> None:
        props.draw(cv, st, character_system.BASE_HEIGHT.get(ctx.fmt, 560.0))

    def prop_light(self, st: PropState, ctx: RenderContext) -> LightState | None:
        """Practical lights emitted by props (the lighting is motivated by sources in the scene)."""
        pid = st.prop_id
        raw = st.params.get({"lamp": "on", "flashlight": "on", "candle": "lit", "tv": "on", "phone": "screen",
                             "laptop": "screen", "streetlight": "on", "car": "lights", "car_side": "lights"}.get(pid, "_none"), 0)
        try:
            on = float(raw or 0)
        except (TypeError, ValueError):  # a word from a model ("glowing"): treat as on unless it says off
            on = 0.0 if str(raw).strip().lower() in ("off", "false", "dark", "no", "none") else 1.0
        if on < 0.5 or st.opacity < 0.2:
            return None
        u = character_system.BASE_HEIGHT.get(ctx.fmt, 560.0) / 100 * st.scale
        if pid == "flashlight":
            ang = st.rotation + (180 if st.flip else 0)
            a = math.radians(ang)
            return LightState(st.ref + "_beam", "beam", st.x + math.cos(a) * 13 * u, st.y + math.sin(a) * 13 * u,
                              radius=ctx.design_w * 0.45, intensity=1.25, color="#ffe9b0", angle=ang, spread=30)
        spec = {"lamp": (0, -82, 0.42, 0.9, "#ffd28a"), "candle": (0, -17, 0.22, 0.7, "#ffb35c"), "tv": (0, -13, 0.3, 0.6, "#a9c8ff"),
                "phone": (0, -6, 0.16, 0.55, "#bcd6ff"), "laptop": (0, -9, 0.22, 0.6, "#bcd6ff"),
                "streetlight": (19, -156, 0.55, 1.0, "#ffd28a"), "car": (44, -17, 0.3, 0.8, "#fff1c4"),
                "car_side": (103, -36, 0.35, 0.85, "#fff1c4")}.get(pid)
        if not spec:
            return None
        dx, dy, rad, inten, col = spec
        return LightState(st.ref + "_light", "point", st.x + dx * u * (-1 if st.flip else 1), st.y + dy * u,
                          radius=ctx.design_w * rad * max(0.6, st.scale ** 0.5), intensity=inten * min(1.0, st.opacity), color=col)

    def draw_fx(self, cv: Canvas, fs: FrameState, ctx: RenderContext) -> None:
        for lt in fs.lights:
            if lt.kind == "beam" and lt.intensity > 0.3:
                a = math.radians(lt.angle)
                for i in range(9):
                    d = ((i * 0.137 + ctx.global_t * 0.05) % 1.0) * lt.radius * 1.2
                    off = math.sin(i * 2.1 + ctx.global_t * 0.7) * d * 0.18
                    x = lt.x + math.cos(a) * d - math.sin(a) * off
                    y = lt.y + math.sin(a) * d + math.cos(a) * off
                    cv.disc(x, y, ctx.design_w * 0.0018, "#fff2cf", 0.35)
        for fx in fs.fx:
            if fx.kind == "impact":
                for i in range(6):
                    ang = math.radians(i * 60 + 15)
                    r0, r1 = fx.size * (0.3 + fx.progress * 0.3), fx.size * (0.5 + fx.progress * 0.5)
                    cv.ink([(fx.x + math.cos(ang) * r0, fx.y + math.sin(ang) * r0), (fx.x + math.cos(ang) * r1, fx.y + math.sin(ang) * r1)],
                           "#e8e0cf", fx.size * 0.04, opacity=(1 - fx.progress) * 0.8, taper=0.5)
            elif fx.kind == "sparkle":
                k = math.sin(fx.progress * math.pi)
                for ang in (0, 90):
                    ra = math.radians(ang)
                    cv.ink([(fx.x - math.cos(ra) * fx.size * k, fx.y - math.sin(ra) * fx.size * k),
                            (fx.x + math.cos(ra) * fx.size * k, fx.y + math.sin(ra) * fx.size * k)],
                           "#f2d04b", fx.size * 0.12, opacity=k, taper=0.8)
            elif fx.kind == "motion_lines":
                a = math.radians(fx.angle)
                for i in range(3):
                    y = fx.y + (i - 1) * fx.size * 0.35
                    ln = fx.size * (0.9 - abs(i - 1) * 0.3)
                    x0 = fx.x - math.cos(a) * fx.size * 0.3
                    cv.ink([(x0, y), (x0 - math.cos(a) * ln, y - math.sin(a) * ln)], "#e8e0cf", fx.size * 0.05,
                           opacity=(1 - fx.progress) * 0.8, taper=0.6)
            elif fx.kind == "dust":
                for i in range(6):
                    ang = math.radians(180 + i * 36)
                    r = fx.size * (0.2 + fx.progress)
                    cv.disc(fx.x + math.cos(ang) * r, fx.y + math.sin(ang) * r * 0.25, fx.size * 0.08 * (1 - fx.progress), "#8b8f99", 0.6 * (1 - fx.progress))

    def apply_lighting(self, img: Image.Image, lights: list[LightState], fs: FrameState, ctx: RenderContext) -> Image.Image:
        cam = fs.camera
        if ctx.scene.get("_painted"):
            # A painting has no gaps left around the cast the way the hand-built sets do, so each character gets a
            # soft actor light (light map only, no glow): black limbs stay readable against dark painted walls.
            h = character_system.BASE_HEIGHT.get(ctx.fmt, 560.0)
            lights = list(lights) + [LightState(f"_actor_{c.ref}", "actor", c.x, c.y - 0.55 * h * c.scale, radius=0.8 * h * c.scale,
                                                intensity=ACTOR_LIGHT * c.opacity) for c in fs.characters if c.opacity > 0.05]
        s = img.width / ctx.design_w

        def to_screen(x: float, y: float):
            return (((x - cam[0]) * cam[2] + ctx.design_w / 2 + cam[3]) * s, ((y - cam[1]) * cam[2] + ctx.design_h / 2 + cam[4]) * s)

        key = (tuple((l.kind, round(l.x, 1), round(l.y, 1), round(l.radius, 1), round(l.intensity, 3), l.color, round(l.angle, 1)) for l in lights),
               round(fs.ambient, 3), tuple(round(c, 2) for c in cam), img.size)
        cache = ctx.scene.setdefault("_light_cache", {})
        if cache.get("key") != key:
            painted = bool(ctx.scene.get("_painted"))
            from ...rendering.mood import scene_look
            dark = scene_look(ctx.scene.get("background")) == "dark"
            mult, glow = lighting.compute(lights, fs.ambient, img.size, to_screen, s * cam[2],
                                          vignette=(0.3 if painted else 0.35) if dark else 0.12,
                                          min_light=lighting.PAINTED_MIN_LIGHT if painted else lighting.MIN_LIGHT)
            cache["key"], cache["mult"], cache["glow"] = key, mult, glow
        out = lighting.apply(img, cache["mult"], cache["glow"])
        return lighting.apply_scrim(out, fs.scrim, ctx.portrait)

    # type ----------------------------------------------------------------------------------
    def draw_text(self, img: Image.Image, st: TextState, ctx: RenderContext) -> None:
        if st.opacity <= 0.003 or st.reveal <= 0:
            return
        s = img.width / ctx.design_w
        poster = ctx.portrait and ctx.scene.get("opening", {}) and st.ref.startswith("open_")
        font, ps, ls, color = typography.ROLE.get(st.role, typography.ROLE["headline"])
        size = max((ps if ctx.portrait else ls) * st.size, typography.MIN_SIZE[bool(ctx.portrait)])
        outline, shadow_c = TYPE_OUTLINE, TYPE_SHADOW
        if poster:
            if st.role == "payoff":
                font, color, size = "anton", POSTER_CORAL, 150 * st.size
            elif st.role == "setup":
                color = POSTER_CREAM
            shadow_c = POSTER_SHADOW
        color = st.color or color
        px = max(8, int(size * s))
        stroke = max(1, int(px * 0.06)) if font != "caveat" else max(2, int(px * 0.05))  # handwriting read thin
        sh = max(1, int(px * 0.06))
        max_w = int((st.max_width or (ctx.design_w * (0.86 if ctx.portrait else 0.44))) * s)
        while True:  # a word longer than the line would run off the frame: set it smaller
            timg = _text_img(st.text, font, px, color, outline, stroke, int(sh * 0.6), sh, shadow_c, max_w)
            if timg.width <= max_w * 1.04 or px <= 12:
                break
            px = max(12, int(px * 0.9))
            stroke = max(1, int(px * 0.06)) if font != "caveat" else max(2, int(px * 0.05))
            sh = max(1, int(px * 0.06))
        m = img.width * 0.04
        cx = keep_inside(st.x * s, timg.width * st.scale, img.width, m)
        cy = keep_inside(st.y * s, timg.height * st.scale, img.height, m)
        paste_scaled(img, timg, cx, cy, st.scale, st.opacity, 1.0)
        if st.underline > 0:  # short accent line that resolves with the emphasis
            d = ImageDraw.Draw(img, "RGBA")
            half = timg.width * 0.22
            y = cy + timg.height / 2 + px * 0.08
            x0 = cx - half
            x1 = x0 + 2 * half * min(1.0, st.underline)
            pts = [(x0 + (x1 - x0) * u / 10, y + math.sin(u * 0.9) * px * 0.025) for u in range(11)]
            d.line(pts, fill=rgb(POSTER_CORAL if ctx.portrait else CORAL) + (235,), width=max(2, int(px * 0.07)), joint="curve")

    def text_settle(self) -> tuple[float, float]:
        return typography.HOOK["settle_from"], typography.HOOK["settle_s"]

    def caption_style(self, fmt: str, design_w: int, design_h: int) -> CaptionStyle:
        return typography.caption_style(fmt, design_w, design_h)

    # rules ------------------------------------------------------------------------------------
    @property
    def max_static_seconds(self) -> float:
        return motion_rules.MAX_STATIC

    @property
    def count_text_as_motion(self) -> bool:
        return motion_rules.COUNT_TEXT

    def ground_y(self, fmt: str) -> float:
        return 0.70 if fmt == "short" else 0.82

    def place_neighbours(self) -> dict[str, list[tuple[str, str]]]:
        return backgrounds.NEIGHBOURS

    def place_views(self) -> dict[str, list[str]]:
        return backgrounds.VIEWS

    def storyboard_notes(self) -> str:
        # Judge 2026-12-11: videos lost points for one place in every shot and for places that contradicted the voice.
        return (self.info.animation_summary + " Look: there is no fixed style. Give every scene the time_of_day, mood "
                "and weather its narration implies (a sunny walk to school is day and calm; a knock at 3 a.m. is night "
                "and tense; a storm is weather 'storm'); they decide the colours, light, weather, place sounds and "
                "music, and one video may move between bright and dark. Places: take each scene's place from what its narration says (a "
                "'basement with no windows' is a basement, never an alley). Across the video use two to four distinct "
                "places as the story moves (for example the room, the hallway outside it, the street), switching only "
                "where the narration allows it. On-screen text must never repeat the spoken words; the captions show them.")

    def build_opening(self, scene: dict, fmt: str, setup: str, payoff: str) -> dict:
        return opening_templates.apply(scene, fmt, setup, payoff)

    def ensure_motion_density(self, scene: dict, fmt: str) -> dict:
        # people in a car and the car itself are already placed (builder.seat_drivers): the set rules for people on
        # foot (spacing, chairs for sitters, props clear of people) would pull the car away from its driver
        riders = [c for c in scene.get("characters", []) or [] if c.get("in_vehicle")]
        cars = {str(c["in_vehicle"]).partition(":")[0] for c in riders}
        rides = [p for p in scene.get("props", []) or [] if p.get("ref") in cars]
        scene["characters"] = [c for c in scene.get("characters", []) or [] if not c.get("in_vehicle")]
        scene["props"] = [p for p in scene.get("props", []) or [] if p.get("ref") not in cars]
        staging.space_people(scene)
        staging.tidy_set(scene)
        staging.stage_sitting(scene, fmt)
        staging.stage_lying(scene, self.ground_y(fmt), fmt)
        staging.stage_holding(scene)
        staging.float_symbols(scene, self.ground_y(fmt), fmt)
        scene["characters"] = riders + scene["characters"]
        scene["props"] = scene["props"] + rides
        if riders:
            from ...storyboard.builder import CAR_STILL
            seated = {c.get("ref") for c in riders}
            motion_rules.ensure_motion_density(scene)
            scene["animation_events"] = [e for e in scene.get("animation_events", []) or []
                                         if not (e.get("target") in seated and e.get("action") in CAR_STILL)]
            return camera_rules.plan_shots(scene, fmt)
        motion_rules.ensure_motion_density(scene)
        return camera_rules.plan_shots(scene, fmt)

    def finish_film(self, scenes: list[dict], fmt: str) -> None:
        camera_rules.vary_film(scenes, fmt)

    def sound_plan(self, scene: dict, scene_start: float, fmt: str = "long") -> list[dict]:
        return sound_design.plan(scene, fmt)

    def ambience_for(self, template: str, bg: dict | None = None) -> tuple[str, float]:
        return sound_design.ambience_for(template, bg)

    def music_profile(self, scenes: list[dict] | None = None) -> dict:
        return sound_design.music_for(scenes)

    def canonical_character(self, character_id: str) -> str:
        return character_system.canon(character_id)

    def validate_scene(self, scene: dict, fmt: str) -> list[dict]:
        return quality_validator.validate_scene(scene, fmt)

    def visual_review_criteria(self) -> list[dict]:
        return quality_validator.REVIEW_CRITERIA

    def action_sfx(self, action: str) -> str | None:
        hit = sound_design.ACTION_SFX.get(action)
        return hit[0] if hit else None
