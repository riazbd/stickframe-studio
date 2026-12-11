"""B9 — Whiteboard Animation style definition.

The whole canvas is drawn by one pen in `draw_background_dynamic`: figures, objects, labels and underlines are owners
in a single per-scene writing queue (pen_plan). The per-element hooks (draw_character, draw_prop, draw_text) are
therefore no-ops: drawing them separately would give each group its own invisible pen.
"""
from __future__ import annotations

from functools import lru_cache

from PIL import Image

from ...animation.rig import Pose, RigProportions
from ...animation.state import CharacterState, FaceState, FrameState, PropState, TextState
from ...rendering.canvas import Canvas
from ..base_style import CaptionStyle, RenderContext, StyleDefinition
from ..kit import lettering, pen, pen_schedule
from . import (backgrounds, camera_rules, canvas, rule_layout, character_system, editor, motion_rules, opening_templates, pen_plan, props,
               quality_validator, sound_design, typography)
from .color_palette import GRAY, INK, PAPER, RED, SELECT
from .expression_library import EXPRESSIONS
from .visual_identity import INFO, TRAITS, VERSION, VISUAL_RULES

STORYBOARD_NOTES = (
    "Whiteboard explainer: one pen draws everything on a white canvas, one path after another, so give each scene ONE "
    "clear idea built in order (the figure or object doing the action first, then the detail, then a short label or an "
    "arrow prop that relates two things). Keep scene texts short (1-4 words; labels are handwritten by the pen). Set "
    "text 'start' and draw_on events to the moment the narration mentions them; hide props with visible=false until "
    "their draw_on. Plan at least one meaningful editor 'drag' per film (params x,y 0..1 destination, duration about "
    "1.5 s): move a finished label or object into its place in the explanation (e.g. sort items, line up before/after). "
    "No camera moves; scenes change with clean cuts.")


@lru_cache(maxsize=256)
def _caption_strokes(text: str, w: int, h: int, fmt: str):
    """One caption cue as gray pen strokes; the last line sits on the layout baseline."""
    lay = typography.caption_layout(fmt, w, h)
    gap = 1.55
    n = len(lettering.wrap(text, lay["cap"], lay["max_w"]))
    block_h = lay["cap"] + (n - 1) * lay["cap"] * gap
    return tuple(lettering.write(text, w / 2, lay["baseline"] - block_h / 2, lay["cap"], "caption", 11,
                                 max_w=lay["max_w"], color=lay["color"], width=lay["width"], line_gap=gap))


class B9Style(StyleDefinition):
    info = INFO
    traits = TRAITS

    def thumbnail_title(self, img: Image.Image, title: str, fmt: str) -> Image.Image:
        from .thumbnail import title as draw_title
        return draw_title(img, title, fmt)

    def config(self) -> dict:
        return {"id": "B9", "version": VERSION, "name": INFO.name, "visual_rules": VISUAL_RULES,
                "palette": {"paper": PAPER, "ink": INK, "accent": RED, "caption": GRAY, "selection": SELECT},
                "typography": {"scene_text": "pen alphabet (single-stroke hand printing)", "role_sizes": typography.ROLE_SIZE,
                               "captions": "pen alphabet, gray, static, one semantic line"},
                "pen": {"base_speed": pen_schedule.BASE_SPEED, "letter_speed": pen_schedule.LETTER_SPEED,
                        "max_speedup": pen_schedule.MAX_SPEEDUP, "concurrency": 1},
                "motion": {"max_static_seconds": motion_rules.MAX_STATIC, "pen_counts_as_motion": True},
                "camera": {"allowed_moves": camera_rules.ALLOWED_MOVES, "transitions": "cut"},
                "sound": {"music": sound_design.MUSIC, "ambience": sound_design.AMBIENCE},
                "opening": "b9-pen-title-v1",
                "characters": list(character_system.CAST),
                "quality": [c["id"] for c in quality_validator.REVIEW_CRITERIA],
                "licenses": ["backend/styles/kit/data/HERSHEY_NOTICE.txt"]}

    def storyboard_notes(self) -> str:
        return STORYBOARD_NOTES

    def license_files(self):
        notice = lettering.DATA.parent / "HERSHEY_NOTICE.txt"
        return [("HERSHEY_NOTICE.txt", notice, "Handwritten lettering: single-stroke paths derived from the Hershey fonts "
                 "(Dr. A. V. Hershey, U.S. National Bureau of Standards); see licenses/HERSHEY_NOTICE.txt.")]

    # characters ----------------------------------------------------------------------
    def characters(self) -> dict[str, dict]:
        out = {}
        for cid, b in character_system.CAST.items():
            p = character_system.proportions(cid, "short")
            out[cid] = {"id": cid, "style": "B9", **b, "geometry": {
                "head_radius_frac": p.head_r, "spine_frac": p.spine, "upper_arm_frac": p.upper_arm, "forearm_frac": p.forearm,
                "thigh_frac": p.thigh, "shin_frac": p.shin, "line_width_frac": character_system.LINE_W,
                "eyes": "dot eyes", "hands": None, "paths": character_system.path_names(cid)},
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
        """Drawn by the scene pen in draw_background_dynamic."""

    # world -----------------------------------------------------------------------------
    def background_templates(self) -> list[str]:
        return backgrounds.TEMPLATES

    def render_background(self, spec: dict, w: int, h: int, ctx: RenderContext) -> Image.Image:
        return backgrounds.render(w, h)

    def prop_ids(self) -> list[str]:
        from ...assets.prop_geometry import PROPS
        return list(PROPS)

    def draw_prop(self, cv: Canvas, st: PropState, ctx: RenderContext) -> None:
        """Drawn by the scene pen in draw_background_dynamic."""

    def draw_background_dynamic(self, cv: Canvas, fs: FrameState, ctx: RenderContext) -> None:
        sp = pen_plan.plan_for(ctx.scene, self, ctx.fmt)
        t = ctx.t
        sc = ctx.scene
        if ctx.preview and float(sc.get("duration", 0) or 0) <= 1.0 and not sc.get("animation_events"):
            t = 1e6  # a library still (character, object or canvas preview): show the finished drawing
        chars = {c.ref: c for c in fs.characters}
        prps = {p.ref: p for p in fs.props}
        texts = {x.ref: x for x in fs.texts}
        char_h = self.char_base_height(ctx.fmt)
        bounds: dict[str, list[float]] = {}
        for ow in sp.owners:
            sched = ow.strokes
            if not sched or t < sched[0].start:
                continue
            op = 1.0
            if ow.kind == "char":
                st = chars.get(ow.ref)
                if st is None:
                    continue
                if ow.hide_at is not None and t >= ow.hide_at:
                    op = st.opacity
                geom = character_system.strokes(st, ctx.fmt)
            elif ow.kind == "prop":
                st = prps.get(ow.ref)
                if st is None:
                    continue
                if ow.hide_at is not None and t >= ow.hide_at:
                    op = st.opacity
                geom = props.strokes(st, char_h)
            else:
                ts = texts.get(ow.ref)
                if ts is None:
                    continue
                op = ts.opacity if ow.hide_at is not None and t >= ow.hide_at else 1.0
                dx, dy = ts.x - ow.origin[0], ts.y - ow.origin[1]
                geom = [pen.offset(s, dx, dy) for s in sched] if (dx or dy) else sched
            if op <= 0.003:
                continue
            done = t >= ow.finish
            box = bounds.setdefault(ow.gid, [1e9, 1e9, -1e9, -1e9])
            for i, g in enumerate(geom):
                prog = pen_schedule.progress(sched[i], t) if i < len(sched) else (1.0 if done else 0.0)
                if prog <= 0:
                    continue
                pen.ink(cv, g, prog, op)
                x0, y0, x1, y1 = g.bounds()
                box[0], box[1], box[2], box[3] = min(box[0], x0), min(box[1], y0), max(box[2], x1), max(box[3], y1)
        unit = min(ctx.design_w, ctx.design_h) * 0.012  # editor UI scale (screen-like, not figure-like)
        for dg in sp.drags:
            if dg.active(ctx.t) and dg.gid in bounds and bounds[dg.gid][2] > bounds[dg.gid][0]:
                editor.draw(cv, dg, tuple(bounds[dg.gid]), ctx.t, unit)

    def draw_fx(self, cv: Canvas, fs: FrameState, ctx: RenderContext) -> None:
        """No effects: every mark on a whiteboard is drawn by the pen."""

    # type ------------------------------------------------------------------------------
    def draw_text(self, img: Image.Image, st: TextState, ctx: RenderContext) -> None:
        """Written by the scene pen in draw_background_dynamic."""

    def caption_style(self, fmt: str, design_w: int, design_h: int) -> CaptionStyle:
        return typography.caption_style(fmt, design_w, design_h)

    def draw_caption(self, img: Image.Image, text: str, t: float, ctx: RenderContext) -> bool:
        if not text.strip() or not lettering.covers(text):
            return False
        cv = Canvas(img, ctx.design_w, ctx.design_h, screen_space=True)
        for st in _caption_strokes(text, ctx.design_w, ctx.design_h, ctx.fmt):
            pen.ink(cv, st)
        cv.flush()
        return True

    # rules ----------------------------------------------------------------------------
    @property
    def max_static_seconds(self) -> float:
        return motion_rules.MAX_STATIC

    @property
    def count_text_as_motion(self) -> bool:
        return True

    def ground_y(self, fmt: str) -> float:
        return 0.64 if fmt == "short" else 0.8

    def build_opening(self, scene: dict, fmt: str, setup: str, payoff: str) -> dict:
        return opening_templates.apply(scene, fmt, setup, payoff)

    def ensure_motion_density(self, scene: dict, fmt: str) -> dict:
        camera_rules.clamp_camera(scene)
        return motion_rules.ensure_motion_density(scene, self, fmt)

    def rule_draft(self, scenes: list[dict], script: dict, fmt: str) -> None:
        rule_layout.draft(scenes, script, self, fmt)

    def link_scenes(self, scenes: list[dict], fmt: str) -> None:
        canvas.link_scenes(scenes, self, fmt)

    def finish_film(self, scenes: list[dict], fmt: str) -> None:
        canvas.finish_film(scenes, self, fmt)

    def sound_plan(self, scene: dict, scene_start: float) -> list[dict]:
        return sound_design.plan(scene)

    def ambience_for(self, template: str) -> tuple[str, float]:
        return sound_design.AMBIENCE["default"]

    def music_profile(self) -> dict:
        return sound_design.MUSIC

    def validate_scene(self, scene: dict, fmt: str) -> list[dict]:
        return quality_validator.validate_scene(scene, fmt, self)

    def visual_review_criteria(self) -> list[dict]:
        return quality_validator.REVIEW_CRITERIA

    def action_sfx(self, action: str) -> str | None:
        hit = sound_design.ACTION_SFX.get(action)
        return hit[0] if hit else None

    def motion_profile(self, runtime, step: float = 0.1) -> list[tuple[float, float]]:
        sp = pen_plan.plan_for(runtime.scene, self, runtime.fmt)
        return [(t, mv + (60.0 if sp.active_at(t) else 0.0)) for t, mv in runtime.local_motion_profile(step)]

    def stroke_ledger(self, scene: dict, fmt: str) -> list[dict]:
        """The inspectable stroke ledger for a scene (one row per growing path)."""
        return pen_plan.plan_for(scene, self, fmt).ledger(scene.get("scene_id", "scene"))
