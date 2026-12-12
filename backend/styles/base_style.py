"""Stable engine interface. The cartoon engine (styles/cartoon) implements it; its look follows each story.
The shared renderer only calls these methods; it never hardcodes a style decision."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image

from ..animation.rig import Pose, RigProportions
from ..animation.state import CharacterState, FaceState, FrameState, LightState, PropState, TextState
from ..rendering.canvas import Canvas


@dataclass
class RenderContext:
    fmt: str            # short / long
    design_w: int
    design_h: int
    fps: int
    frame: int
    t: float            # scene-local seconds
    global_t: float
    seed: int
    scene: dict         # SceneSpec as dict
    preview: bool = False

    @property
    def portrait(self) -> bool:
        return self.design_h > self.design_w

    @property
    def boil(self) -> int:
        """Line-boil index (changes ~8 times/second)."""
        return self.frame // max(1, self.fps // 8)


@dataclass
class CaptionStyle:
    font: str
    weight: int | None
    size: float           # design units
    fill: str
    outline: str | None
    outline_w: float
    shadow: tuple[float, float] | None
    shadow_color: tuple[int, int, int, int]
    y: float              # baseline center in design units
    max_width: float
    highlight: str | None
    box: bool = False
    shadow_blur: float = 0.0


@dataclass
class StyleInfo:
    id: str
    version: str
    name: str
    tagline: str
    description: str
    suitable_for: list[str]
    sound_direction: str
    animation_summary: str
    example_topics: list[str]
    narration_direction: str
    sample_assets: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class StyleTraits:
    """What the shared platform needs to know about a style, so nothing outside the style's package branches on its id.
    Defaults describe a flat, daylight, explainer-type style."""
    engine: str = "code"                                 # "code" (B engine) or "model" (A engine): UI grouping only
    look: dict[str, str] = field(default_factory=lambda: {"paper": "#ebe7dc", "ink": "#24262a", "accent": "#d0613f"})
    char_height: tuple[float, float] = (600.0, 470.0)  # character height in design units for (short, long)
    lit: bool = False                                  # uses the ambient level and light map (night scenes get darker)
    default_time_of_day: str = "day"
    preview_background: str = "blank"                  # background used for character and prop previews
    preview_lights: tuple[dict, ...] = ()              # lights added to previews (lit styles)
    prop_reveal: str = "pop"                           # "pop" (scale overshoot, draw_on draws the line) or "fade"
    opening_scrim: bool = False                        # darken behind the opening title until it ends
    rule_profile: str = "explainer"                    # offline storyboard builder profile: "explainer", "thriller" or "whiteboard"
    content_keywords: tuple[str, ...] = ()             # topics that suit the style (idea scoring)
    publish_category: str = "Education"                # YouTube category suggestion
    variants: tuple[tuple[str, str], ...] = ()         # (id, label); the first is the default
    extra_actions: tuple[str, ...] = ()                # style-only storyboard actions it supports (schema.STYLE_ONLY_ACTIONS)
    canvas_continuation: bool = False                  # scenes may keep the previous scene's finished drawing (pen styles)
    fixed_camera: bool = False                         # the frame never moves (no Shorts framing or close-ups)
    depth_25d: bool = False                            # painted rooms: camera moves travel through the room's depth
    weather: bool = True                               # rain, snow, sun glare... drawn over the frame (rendering/weather.py)
                                                       # with parallax (rendering/depth.py), not a flat zoom or pan
    shorts_text_top: float = 0.3                       # Shorts: highest a scene text may sit (opening titles excepted)
    drop_spoken_text: bool = False                     # Shorts: drop on-screen texts that repeat the narration under them
                                                       # (the burned captions already show it; the judge reads it as a duplicate)


class StyleDefinition(ABC):
    info: StyleInfo
    traits: StyleTraits = StyleTraits()
    variant: str = ""

    def with_variant(self, variant: str | None) -> "StyleDefinition":
        """A copy of this style set to one of its variants (unknown or empty -> the default)."""
        import copy
        ids = [v for v, _ in self.traits.variants]
        v = variant if variant in ids else (ids[0] if ids else "")
        if v == self.variant:
            return self
        twin = copy.copy(self)
        twin.variant = v
        return twin

    def char_base_height(self, fmt: str) -> float:
        return self.traits.char_height[0 if fmt == "short" else 1]

    def thumbnail_title(self, img: Image.Image, title: str, fmt: str) -> Image.Image:
        """Draw the publishing thumbnail's title over a story frame. Default: the frame unchanged."""
        return img

    # ---- identity / config ---------------------------------------------------------
    @abstractmethod
    def config(self) -> dict:
        """Complete style configuration, stored with every project (versioned)."""

    def to_card(self) -> dict:
        i = self.info
        return {"id": i.id, "version": i.version, "name": i.name, "tagline": i.tagline,
                "description": i.description, "suitable_for": i.suitable_for, "sound_direction": i.sound_direction,
                "animation_summary": i.animation_summary, "example_topics": i.example_topics,
                "narration_direction": i.narration_direction, "engine": self.traits.engine, "look": dict(self.traits.look),
                "variants": [{"id": v, "label": label} for v, label in self.traits.variants],
                "default_time_of_day": self.traits.default_time_of_day, "paintable": self.paint_kit() is not None,
                "canvas_continuation": self.traits.canvas_continuation}

    # ---- characters ---------------------------------------------------------------------
    @abstractmethod
    def characters(self) -> dict[str, dict]:
        """Character bibles keyed by character id."""

    @abstractmethod
    def proportions(self, character_id: str, fmt: str) -> RigProportions: ...

    @abstractmethod
    def poses(self) -> dict[str, Pose]: ...

    @abstractmethod
    def expressions(self) -> dict[str, FaceState]: ...

    @abstractmethod
    def draw_character(self, cv: Canvas, st: CharacterState, ctx: RenderContext) -> None: ...

    # ---- world ----------------------------------------------------------------------------
    @abstractmethod
    def background_templates(self) -> list[str]: ...

    @abstractmethod
    def render_background(self, spec: dict, w: int, h: int, ctx: RenderContext) -> Image.Image:
        """Static background raster for a scene (rendered once per scene at oversize)."""

    def paint_kit(self):
        """Painting prompt kit (backend.painting.kit.PaintKit), or None to keep hand-built backgrounds only."""
        return None

    def grade_painting(self, img: Image.Image, spec: dict, ctx: RenderContext) -> Image.Image:
        """Fit a painted background into the style (colour grade, texture). Default: unchanged."""
        return img

    def draw_background_dynamic(self, cv: Canvas, fs: FrameState, ctx: RenderContext) -> None:
        """Per-frame background elements (optional)."""

    @abstractmethod
    def prop_ids(self) -> list[str]: ...

    @abstractmethod
    def draw_prop(self, cv: Canvas, st: PropState, ctx: RenderContext) -> None: ...

    def draw_fx(self, cv: Canvas, fs: FrameState, ctx: RenderContext) -> None:
        """Hand-drawn marks / particles."""

    def apply_lighting(self, img: Image.Image, lights: list[LightState], fs: FrameState, ctx: RenderContext) -> Image.Image:
        return img

    def post_process(self, img: Image.Image, ctx: RenderContext) -> Image.Image:
        return img

    # ---- type --------------------------------------------------------------------------
    @abstractmethod
    def draw_text(self, img: Image.Image, st: TextState, ctx: RenderContext) -> None: ...

    @abstractmethod
    def caption_style(self, fmt: str, design_w: int, design_h: int) -> CaptionStyle: ...

    def draw_caption(self, img: Image.Image, text: str, t: float, ctx: RenderContext) -> bool:
        """Burn one caption line with the style's own treatment. Return False to use caption_style instead."""
        return False

    # ---- planning rules ----------------------------------------------------------------
    @property
    @abstractmethod
    def max_static_seconds(self) -> float:
        """Longest allowed window without meaningful local picture motion."""

    @abstractmethod
    def ground_y(self, fmt: str) -> float:
        """Normalized default ground line."""

    @abstractmethod
    def build_opening(self, scene: dict, fmt: str, setup: str, payoff: str) -> dict:
        """Apply the style's opening template to the first scene."""

    @abstractmethod
    def ensure_motion_density(self, scene: dict, fmt: str) -> dict:
        """Add story-relevant secondary actions so no window exceeds max_static_seconds."""

    @abstractmethod
    def sound_plan(self, scene: dict, scene_start: float, fmt: str = "long") -> list[dict]:
        """Ambience/SFX cues implied by the scene (bed, action-synced effects)."""

    @abstractmethod
    def music_profile(self, scenes: list[dict] | None = None) -> dict:
        """The music for a film (its scenes let the engine follow the story's tone)."""

    @abstractmethod
    def validate_scene(self, scene: dict, fmt: str) -> list[dict]:
        """Static plan checks: returns issues [{level, code, message}]."""

    @abstractmethod
    def visual_review_criteria(self) -> list[dict]:
        """Human review checklist (criterion id, label, what to look for)."""

    def action_sfx(self, action: str) -> str | None:
        return None

    def rule_draft(self, scenes: list[dict], script: dict, fmt: str) -> None:
        """Adjust an offline (rule-based) storyboard draft to the style's composition grammar. Default: unchanged."""

    def link_scenes(self, scenes: list[dict], fmt: str) -> None:
        """Film-level preparation before each scene's motion density pass (e.g. carry a canvas across scenes)."""

    def finish_film(self, scenes: list[dict], fmt: str) -> None:
        """Film-level checks/fixes after every scene is finished (e.g. a required operation somewhere in the film)."""

    def license_files(self) -> list[tuple[str, "Path", str]]:
        """Third-party notices the style's output depends on: (file name, bundled path, credit line).
        They are copied into every export of a project in this style."""
        return []

    def storyboard_notes(self) -> str:
        """Style direction for the AI storyboard prompt."""
        return self.info.animation_summary

    def motion_profile(self, runtime, step: float = 0.1) -> list[tuple[float, float]]:
        """Measured local picture motion of a compiled scene, [(t, amount)]. Styles whose drawing process is itself the
        motion (a pen writing) add that activity here."""
        return runtime.local_motion_profile(step)
