"""Per-frame evaluated states handed from the animation runtime to a style renderer."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .rig import Pose


@dataclass
class FaceState:
    eye_open: float = 1.0      # 0 closed .. 1 normal .. 1.5 wide
    eye_scale: float = 1.0
    pupil_dx: float = 0.0      # -1..1 gaze
    pupil_dy: float = 0.0
    brow_l: float = 0.0        # angle deg (+ = inner end down = angry, - = worried)
    brow_r: float = 0.0
    brow_y: float = 0.0        # + raised
    mouth_curve: float = 0.2   # -1 frown .. +1 smile
    mouth_open: float = 0.0    # 0..1
    mouth_width: float = 1.0
    mouth_skew: float = 0.0
    happy_eyes: float = 0.0    # 0..1 closed upward arcs
    extras: tuple[str, ...] = ()  # sweat, tears, blush, anger, sparkle, question, zzz, shock_lines


@dataclass
class CharacterState:
    ref: str
    character_id: str
    x: float
    y: float
    scale: float
    facing: float
    pose: Pose
    face: FaceState
    opacity: float = 1.0
    ik: dict[str, tuple[tuple[float, float], float]] = field(default_factory=dict)  # limb -> (target, weight)
    grounded: bool = True
    talking: float = 0.0
    layer: int = 0
    shadow: bool = True
    mouth_shape: str = ""     # lip sync shape A-H or X (rest); "" = no lip sync, use `talking`
    steps: dict | None = None  # walking: each foot's place (rig.plant_feet); None = standing, feet planted
    drag: float = 0.0          # loose hair, scarf and skirt swing, about -1.5..1.5 (+ toward screen right)


@dataclass
class PropState:
    ref: str
    prop_id: str
    x: float
    y: float
    scale: float
    rotation: float = 0.0
    opacity: float = 1.0
    params: dict[str, Any] = field(default_factory=dict)
    progress: float = 1.0  # draw-on progress
    layer: str = "main"
    flip: bool = False
    held_by: str | None = None


@dataclass
class TextState:
    ref: str
    text: str
    role: str
    x: float
    y: float
    size: float
    opacity: float = 1.0
    reveal: float = 1.0
    scale: float = 1.0
    color: str | None = None
    emphasis: tuple[str, ...] = ()
    underline: float = 0.0  # draw-on progress of the emphasis underline
    group: int = 0
    max_width: float | None = None
    align: str = "center"


@dataclass
class LightState:
    ref: str
    kind: str  # point / beam / window / ambient
    x: float
    y: float
    radius: float
    intensity: float
    color: str = "#ffd28a"
    angle: float = 0.0
    spread: float = 30.0


@dataclass
class FxState:
    kind: str  # motion_lines, impact, sparkle, dust, scribble, shake_marks
    x: float
    y: float
    size: float
    progress: float
    angle: float = 0.0
    seed: int = 0


@dataclass
class FrameState:
    t: float
    global_t: float
    frame: int
    characters: list[CharacterState]
    props: list[PropState]
    texts: list[TextState]
    lights: list[LightState]
    fx: list[FxState]
    camera: tuple[float, float, float, float, float]  # cx, cy, zoom, ox, oy
    ambient: float = 1.0  # global light level (B4)
    background_params: dict[str, Any] = field(default_factory=dict)
    scrim: float = 0.0  # opening half-shadow scrim amount
