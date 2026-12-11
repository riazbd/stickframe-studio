"""B4 static plan checks and human visual review criteria."""
from __future__ import annotations

from ...animation.motion_analysis import motion_report
from .camera_rules import MAX_SHOT
from .motion_rules import COUNT_TEXT, MAX_STATIC

REVIEW_CRITERIA = [
    {"id": "opening_suspense", "label": "Opening suspense", "check": "Danger or mystery is visible immediately; a clear suspense question; no channel intro."},
    {"id": "early_narration", "label": "Early narration", "check": "Narration starts with the opening, no silent pad."},
    {"id": "early_sound", "label": "Early sound", "check": "Perceptible story-led sound from the first frame."},
    {"id": "first_three_seconds", "label": "First-three-second escalation", "check": "A readable principal-picture change happens inside 3 s besides the text."},
    {"id": "local_motion", "label": "Meaningful local motion", "check": "Every shot has story-relevant local action; camera/crop/subtitle changes alone fail."},
    {"id": "three_second_rule", "label": "Three-second visual-state rule", "check": "No shot and no unchanged principal picture lasts over 3 s."},
    {"id": "character_continuity", "label": "Character continuity", "check": "White round heads, white gloves attached at the wrist, coherent limbs between shots."},
    {"id": "lighting", "label": "Lighting quality", "check": "Stark but legible light; no crushed blacks; practical lights motivate the mood."},
    {"id": "shadows", "label": "Shadow treatment", "check": "Restrained cel shadows; threats emerge from darkness legibly."},
    {"id": "typography", "label": "Main typography", "check": "Cream setup, whole coral payoff with the 1.035->1 settle; no word-by-word stagger."},
    {"id": "caption_style", "label": "Caption hierarchy", "check": "Rounded warm-white captions with dark outline, no box, quieter than titles."},
    {"id": "ambient_bed", "label": "Continuous ambient bed", "check": "A subtle bed ~20 dB under the voice; clean crossfades."},
    {"id": "story_sfx", "label": "Story-synchronized SFX", "check": "Each effect has a visible cause; no hit on every cut; silence used deliberately."},
    {"id": "portrait_opening", "label": "Native portrait opening", "check": "Poster title upper area, story picture lower; readable at ~360x640."},
    {"id": "phone_size", "label": "Full video at phone size", "check": "Watched start-to-end at normal speed at phone size."},
]


def validate_scene(scene: dict, fmt: str) -> list[dict]:
    issues: list[dict] = []
    rep = motion_report(scene, COUNT_TEXT, MAX_STATIC)
    for a, b in rep["violations"]:
        issues.append({"level": "error", "code": "b4_static_state",
                       "message": f"{scene['scene_id']}: unchanged principal picture from {a}s to {b}s (B4 limit {MAX_STATIC}s; camera/text do not count)."})
    if rep["only_camera_or_decorative"] and scene.get("duration", 0) > 1.0:
        issues.append({"level": "error", "code": "b4_camera_only",
                       "message": f"{scene['scene_id']}: only camera/text/decorative motion planned; B4 needs local action."})
    shots = sorted(scene.get("shots") or [{"start": 0}], key=lambda s: s.get("start", 0))
    bounds = [s.get("start", 0) for s in shots] + [scene.get("duration", 0)]
    for i in range(len(bounds) - 1):
        if bounds[i + 1] - bounds[i] > MAX_SHOT + 1e-3:
            issues.append({"level": "error", "code": "b4_long_shot",
                           "message": f"{scene['scene_id']}: shot {i + 1} lasts {bounds[i + 1] - bounds[i]:.2f}s (max {MAX_SHOT}s)."})
    if scene.get("background", {}).get("time_of_day") == "night" and not scene.get("lights"):
        issues.append({"level": "warning", "code": "b4_unlit_night",
                       "message": f"{scene['scene_id']}: night scene without a practical light; consider a motivated light source."})
    for c in scene.get("characters", []):
        if not c.get("character_id", "").startswith("b4_"):
            issues.append({"level": "error", "code": "b4_foreign_character",
                           "message": f"{scene['scene_id']}: character '{c['ref']}' is not from the B4 library."})
    return issues
