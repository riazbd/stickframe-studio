"""Typed, versioned storyboard/scene schema.

Coordinates are normalized to the frame (0..1) so each format is composed natively;
the style's layout rules adapt placements per aspect ratio. Event times are seconds
relative to the scene start and are rescaled proportionally when narration timing changes.
"""
from __future__ import annotations

import re

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = "1.2"

ACTIONS = [
    # character body actions
    "idle", "walk_to", "run_to", "jump", "fall", "sit", "stand", "turn", "look", "reach", "hold",
    "push", "pull", "wave", "point", "react", "embrace", "pick_up", "drop", "give", "nod", "shake_head",
    "shrug", "cower", "freeze", "lean_in", "talk", "think", "celebrate", "slump", "tremble", "step_back",
    "enter", "exit",
    # face
    "expression",
    # props / environment
    "prop_move", "prop_state", "prop_reveal", "prop_hide", "prop_bounce", "prop_shake", "prop_fall",
    "light_on", "light_off", "light_flicker", "light_move", "shadow_approach", "ambient_change",
    # graphics
    "draw_on", "text_reveal", "text_hide", "emphasis", "fx",
    # explicit keyframe (Animation Studio): params x/y/scale/rotation/opacity
    "transform",
    # editor operation (styles that list it in traits.extra_actions): select -> move -> release; params x/y or dx/dy
    "drag",
    # camera (never counts as meaningful picture motion)
    "camera_push", "camera_pull", "camera_pan", "camera_shake", "camera_focus",
]

STYLE_ONLY_ACTIONS = {"drag"}  # offered to (and kept for) only the styles that name them in traits.extra_actions
CAMERA_ACTIONS = {"camera_push", "camera_pull", "camera_pan", "camera_shake", "camera_focus"}
TEXT_ACTIONS = {"text_reveal", "text_hide", "emphasis"}

EXPRESSIONS = ["neutral", "happy", "sad", "angry", "afraid", "surprised", "confused", "determined",
               "curious", "exhausted", "embarrassed", "worried", "relieved", "smug", "shocked"]

MOTION_KINDS = ["local_action", "state_reveal", "environment", "motivated_hold", "camera", "text", "decorative"]

TRANSITIONS = ["cut", "fade", "dip_black", "dip_white", "wipe", "match"]
SHOT_TYPES = ["wide", "medium", "close", "extreme_close", "insert", "over_shoulder"]
CAMERA_MOVES = ["static", "push_in", "pull_out", "pan_left", "pan_right", "tilt_up", "tilt_down", "drift", "shake"]
TEXT_ROLES = ["headline", "setup", "payoff", "label", "note", "warning", "number", "question"]


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")


class CharacterPlacement(_M):
    ref: str = Field(min_length=1, max_length=40)
    character_id: str
    x: float = Field(0.5, ge=-0.5, le=1.5)
    y: float | None = Field(None, ge=0.0, le=1.4)  # None = style ground line
    scale: float = Field(1.0, gt=0.05, le=4.0)
    depth: float = Field(0.0, ge=0.0, le=0.9)  # 0 = front on the ground line, larger = further back in the room (smaller, higher)
    facing: Literal["left", "right", "front"] = "right"
    pose: str = "stand"
    expression: str = "neutral"
    visible: bool = True
    layer: int = 0
    talking: bool = False
    wears: str = Field("", max_length=80)  # what the story says this person wears ("a yellow raincoat"): sets their outfit
    in_vehicle: str | None = None  # ref of the car prop this person sits in (drawn in the seat, moves with it)

    @model_validator(mode="before")
    @classmethod
    def _trim_wears(cls, d: Any) -> Any:
        if isinstance(d, dict) and isinstance(d.get("wears"), str):
            d = {**d, "wears": d["wears"].strip()[:80]}
        elif isinstance(d, dict) and "wears" in d and not isinstance(d.get("wears"), str):
            d = {k: v for k, v in d.items() if k != "wears"}
        return d


class PropPlacement(_M):
    ref: str = Field(min_length=1, max_length=40)
    prop_id: str
    x: float = Field(0.5, ge=-0.5, le=1.5)
    y: float | None = Field(None, ge=-0.5, le=1.5)  # None = style ground line
    scale: float = Field(1.0, gt=0.05, le=8.0)
    depth: float = Field(0.0, ge=0.0, le=0.9)  # as a character's: a chair under someone further back goes back with them
    rotation: float = 0.0
    state: dict[str, Any] = Field(default_factory=dict)
    layer: Literal["background", "main", "foreground"] = "main"
    visible: bool = True
    flip: bool = False
    held_by: str | None = None  # "<character_ref>.f" or ".b"

    @model_validator(mode="before")
    @classmethod
    def _coerce_state(cls, d: Any) -> Any:
        """Models often write a prop state as a word ("screen_on", "hidden", "open"): turn it into the state dict."""
        if not isinstance(d, dict) or not isinstance(d.get("state"), (str, list)):
            return d
        d = dict(d)
        words = d["state"] if isinstance(d["state"], list) else [d["state"]]
        state: dict[str, Any] = {}
        for w in words:
            w = str(w).strip().lower().replace(" ", "_").replace("-", "_")[:40]
            if not w:
                continue
            if w in ("hidden", "invisible", "gone"):
                d["visible"] = False
            elif w.endswith("_on") or w.endswith("_off"):
                k, _, v = w.rpartition("_")
                state[k] = 1.0 if v == "on" else 0.0
            elif w in ("on", "off"):
                state["on"] = 1.0 if w == "on" else 0.0
            elif w in ("open", "closed", "shut"):
                state["open"] = 1.0 if w == "open" else 0.0
            else:
                state[w] = 1.0
        d["state"] = state
        return d

    @field_validator("state")
    @classmethod
    def _numeric_state(cls, v: dict[str, Any]) -> dict[str, Any]:
        """Every prop state is a number (0 off .. 1 on, or a level). Models write words such as "glowing_coral" or
        "dark" there, which crashed the renderer: words become 1.0 or 0.0, anything else is dropped."""
        out: dict[str, Any] = {}
        for k, val in list(v.items())[:12]:
            key = str(k)[:40]
            if isinstance(val, bool):
                out[key] = 1.0 if val else 0.0
            elif isinstance(val, (int, float)):
                out[key] = max(-100.0, min(100.0, float(val))) if val == val else 0.0
            elif isinstance(val, str):
                w = val.strip().lower()
                try:
                    f = float(w)
                    out[key] = max(-100.0, min(100.0, f)) if f == f else 0.0
                except ValueError:
                    out[key] = 0.0 if re.match(r"^(off|false|no|none|dark|closed|shut|dead|black|empty|hidden|0)\b", w) else 1.0
        return out


class LightSpec(_M):
    ref: str
    kind: Literal["point", "beam", "window", "ambient"] = "point"
    x: float = 0.5
    y: float = 0.3
    radius: float = 0.35
    intensity: float = Field(1.0, ge=0, le=3)
    color: str = "#ffd28a"
    angle: float = 90.0
    spread: float = 28.0
    on: bool = True

    @field_validator("color", mode="before")
    @classmethod
    def _drawable_color(cls, v: Any) -> str:
        from ..rendering.colors import safe_color
        return safe_color(v, "#ffd28a")


# 2026-12-13: a whole storyboard was refused because one scene said "evening"; everyday words map to the three looks
TIME_WORDS = {"morning": "day", "noon": "day", "midday": "day", "afternoon": "day", "daytime": "day",
              "dawn": "dusk", "sunrise": "dusk", "evening": "dusk", "sunset": "dusk", "twilight": "dusk",
              "golden hour": "dusk", "midnight": "night", "late night": "night", "nighttime": "night"}


class BackgroundSpec(_M):
    template: str = "blank"
    time_of_day: Literal["day", "dusk", "night"] = "day"
    variant: int = 0
    mood: str = "neutral"
    ambient: float = Field(1.0, ge=0.0, le=1.0)  # base light level
    location: str = Field("", max_length=120)  # place description for the painter; scenes at one place share a painting
    paint: bool = True  # False keeps the style's hand-built background for this scene
    painting: dict | None = None  # attached at render time by backend.painting.service.attach (never stored)

    @field_validator("time_of_day", mode="before")
    @classmethod
    def _everyday_time(cls, v: Any) -> Any:
        if isinstance(v, str):
            w = v.strip().lower()
            return TIME_WORDS.get(w, w)
        return v


class AnimationEvent(_M):
    id: str = ""
    action: str
    target: str = ""
    start: float = Field(0.0, ge=0)
    duration: float = Field(0.6, ge=0.0, le=60)
    params: dict[str, Any] = Field(default_factory=dict)
    ease: str = "ease_in_out"
    intent: str | None = None  # narrative purpose (picture plan)
    motion_kind: str | None = None

    @field_validator("params", mode="before")
    @classmethod
    def _clean_params(cls, v: Any) -> dict[str, Any]:
        from ..animation.params import clean_params
        return clean_params(v)

    @field_validator("action")
    @classmethod
    def _known_action(cls, v: str) -> str:
        if v not in ACTIONS:
            raise ValueError(f"unsupported animation action '{v}'")
        return v


class CameraSpec(_M):
    move: str = "static"
    intensity: float = Field(0.06, ge=0, le=0.5)
    focus_x: float = 0.5
    focus_y: float = 0.5
    zoom: float = Field(1.0, ge=0.5, le=3.0)

    @field_validator("move")
    @classmethod
    def _known_move(cls, v: str) -> str:
        if v not in CAMERA_MOVES:
            raise ValueError(f"unsupported camera move '{v}'")
        return v


class TextElement(_M):
    ref: str
    text: str = Field(min_length=1, max_length=160)
    role: str = "headline"
    x: float = 0.5
    y: float = 0.2
    size: float = Field(1.0, gt=0.2, le=4.0)  # relative to the style's role size
    start: float = 0.0
    end: float | None = None
    reveal: Literal["write_on", "fade", "pop", "group", "none"] = "write_on"
    emphasis: list[str] = Field(default_factory=list)
    underline: bool = False
    group: int = 0
    color: str | None = None

    @field_validator("color", mode="before")
    @classmethod
    def _drawable_color(cls, v: Any) -> Any:
        from ..rendering.colors import safe_color
        return None if v in (None, "") else safe_color(v)

    @field_validator("text", mode="before")
    @classmethod
    def _no_emoji(cls, v: Any) -> Any:
        """The caption fonts have no emoji: "Fast! \U0001F602" drew an empty box (frames 2026-12-12)."""
        if not isinstance(v, str):
            return v
        out = _EMOJI.sub("", v)
        out = re.sub(r"\s{2,}", " ", out).strip()
        return out or v


_EMOJI = re.compile("[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0000FE00-\U0000FE0F\U0000200D\U00002B00-\U00002BFF"
                    "\U0001F1E6-\U0001F1FF]+")


class AudioCue(_M):
    sfx: str
    at: float = Field(0.0, ge=0)
    volume_db: float = Field(-8.0, ge=-60, le=6)
    duration: float | None = None
    event_id: str | None = None
    reason: str | None = None


class CaptionSpec(_M):
    enabled: bool = True
    position: Literal["auto", "top", "middle", "bottom"] = "auto"


class TransitionSpec(_M):
    type: str = "cut"
    duration: float = Field(0.3, ge=0, le=2)

    @field_validator("type")
    @classmethod
    def _known(cls, v: str) -> str:
        if v not in TRANSITIONS:
            raise ValueError(f"unsupported transition '{v}'")
        return v


class ShotSpec(_M):
    """An in-scene cut: framing changes instantly at `start` (shot size / focus)."""
    start: float = Field(0.0, ge=0)
    focus_x: float = 0.5
    focus_y: float = 0.5
    zoom: float = Field(1.0, ge=1.0, le=2.2)
    label: str = "wide"


class OpeningSpec(_M):
    """Opening composition (hook and payoff) for the first scene."""
    template: str
    setup: str = ""
    payoff: str = ""
    accent: bool = True


class SceneSpec(_M):
    scene_id: str = Field(pattern=r"^scene_[0-9]{3,4}$")
    sequence: int = Field(ge=1)
    duration: float = Field(gt=0.3, le=120)
    duration_locked: bool = False
    narration_segment_ids: list[str] = Field(default_factory=list)
    visual_style: str = Field(pattern=r"^[A-Z][A-Z0-9]{1,15}$")
    shot_type: str = "medium"
    summary: str = ""
    main_action: str = ""
    background: BackgroundSpec = Field(default_factory=BackgroundSpec)
    characters: list[CharacterPlacement] = Field(default_factory=list)
    props: list[PropPlacement] = Field(default_factory=list)
    lights: list[LightSpec] = Field(default_factory=list)
    texts: list[TextElement] = Field(default_factory=list)
    animation_events: list[AnimationEvent] = Field(default_factory=list)
    camera: CameraSpec = Field(default_factory=CameraSpec)
    shots: list[ShotSpec] = Field(default_factory=list)
    audio_cues: list[AudioCue] = Field(default_factory=list)
    music: str | None = None
    caption: CaptionSpec = Field(default_factory=CaptionSpec)
    transition: TransitionSpec = Field(default_factory=TransitionSpec)
    opening: OpeningSpec | None = None
    notes: str | None = None

    @property
    def narration_segment_id(self) -> str | None:
        return self.narration_segment_ids[0] if self.narration_segment_ids else None

    @model_validator(mode="after")
    def _refs(self) -> "SceneSpec":
        refs = [c.ref for c in self.characters] + [p.ref for p in self.props] + [t.ref for t in self.texts] + [l.ref for l in self.lights]
        if len(refs) != len(set(refs)):
            raise ValueError(f"{self.scene_id}: duplicate element refs")
        known = set(refs) | {"camera", "scene", ""}
        for ev in self.animation_events:
            if ev.target not in known:
                raise ValueError(f"{self.scene_id}: event '{ev.action}' targets unknown element '{ev.target}'")
            if ev.start > self.duration + 0.05:
                raise ValueError(f"{self.scene_id}: event '{ev.action}' starts after the scene ends")
        for p in self.props:
            if p.held_by and p.held_by.split(".")[0] not in {c.ref for c in self.characters}:
                raise ValueError(f"{self.scene_id}: prop '{p.ref}' held by unknown character")
        return self


class Storyboard(_M):
    schema_version: str = SCHEMA_VERSION
    style: str = Field(pattern=r"^[A-Z][A-Z0-9]{1,15}$")
    format: Literal["short", "long"]
    scenes: list[SceneSpec]

    @field_validator("style")
    @classmethod
    def _known_style(cls, v: str) -> str:
        from ..styles.registry import known  # lazy: styles import storyboard helpers
        if not known(v):
            raise ValueError(f"unknown style '{v}'")
        return v

    @model_validator(mode="after")
    def _sequence(self) -> "Storyboard":
        ids = [s.scene_id for s in self.scenes]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate scene ids")
        for i, s in enumerate(self.scenes, start=1):
            if s.sequence != i:
                raise ValueError(f"scene sequence must be contiguous: {s.scene_id} has {s.sequence}, expected {i}")
            if s.visual_style != self.style:
                raise ValueError(f"{s.scene_id}: style {s.visual_style} differs from episode style {self.style} (styles may not be mixed)")
        return self


def retime_scene(scene: dict, new_duration: float) -> dict:
    """Scale event, text and cue times when the measured narration changes the duration."""
    old = float(scene.get("duration") or new_duration)
    if old <= 0 or abs(old - new_duration) < 1e-3:
        scene["duration"] = new_duration
        return scene
    k = new_duration / old
    for ev in scene.get("animation_events", []):
        ev["start"] = round(ev.get("start", 0) * k, 3)
        ev["duration"] = round(min(ev.get("duration", 0.6) * max(k, 0.6) if k < 1 else ev.get("duration", 0.6), new_duration), 3)
    for tx in scene.get("texts", []):
        tx["start"] = round(tx.get("start", 0) * k, 3)
        if tx.get("end") is not None:
            tx["end"] = round(tx["end"] * k, 3)
    for cue in scene.get("audio_cues", []):
        cue["at"] = round(cue.get("at", 0) * k, 3)
    for sh in scene.get("shots", []):
        sh["start"] = round(sh.get("start", 0) * k, 3)
    scene["duration"] = round(new_duration, 3)
    return scene
