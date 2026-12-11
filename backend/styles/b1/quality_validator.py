"""B1 static plan checks and human visual review criteria."""
from __future__ import annotations

from ...animation.motion_analysis import motion_report
from .motion_rules import COUNT_TEXT, MAX_STATIC

REVIEW_CRITERIA = [
    {"id": "line_quality", "label": "Line quality", "check": "Thin, lively, consistent ink; no broken or jagged strokes."},
    {"id": "paper_texture", "label": "Paper texture", "check": "Warm near-white paper with an extremely faint grid; no grain or parchment."},
    {"id": "character_consistency", "label": "Character consistency", "check": "Same proportions, hair and accent in every shot."},
    {"id": "local_animation", "label": "Meaningful local animation", "check": "Faces, hands and props act on the narration; not a still with a zoom."},
    {"id": "handwritten_type", "label": "Handwritten type treatment", "check": "Large short scene text is the focal point; readable at phone size."},
    {"id": "semantic_reveals", "label": "Semantic reveals", "check": "Elements appear in the order the viewer needs them, then hold readably."},
    {"id": "object_interaction", "label": "Object interaction", "check": "Hands genuinely touch props; cause and effect are visible."},
    {"id": "caption_readability", "label": "Caption readability", "check": "Captions quieter than scene text, inside the safe band, in sync."},
    {"id": "visual_rhythm", "label": "Visual rhythm", "check": "Settled frames between actions; no constant camera motion; varied builds."},
    {"id": "native_portrait", "label": "Native portrait composition", "check": "9:16 shots composed vertically, not cropped from landscape."},
]


def validate_scene(scene: dict, fmt: str) -> list[dict]:
    issues: list[dict] = []
    rep = motion_report(scene, COUNT_TEXT, MAX_STATIC)
    for a, b in rep["violations"]:
        issues.append({"level": "error", "code": "b1_static_window",
                       "message": f"{scene['scene_id']}: no picture progress from {a}s to {b}s (B1 limit {MAX_STATIC}s)."})
    if rep["only_camera_or_decorative"] and scene.get("duration", 0) > MAX_STATIC:
        issues.append({"level": "error", "code": "b1_camera_only",
                       "message": f"{scene['scene_id']}: only camera/decorative motion planned; B1 needs local animation."})
    if not scene.get("characters") and not scene.get("props") and not scene.get("texts"):
        issues.append({"level": "warning", "code": "b1_empty", "message": f"{scene['scene_id']}: empty composition."})
    for t in scene.get("texts", []):
        if len(t.get("text", "")) > 60:
            issues.append({"level": "warning", "code": "b1_long_text",
                           "message": f"{scene['scene_id']}: scene text '{t['text'][:24]}…' is long; B1 favours short phrases."})
    if fmt == "short":
        for c in scene.get("characters", []):
            if (c.get("y") or 0.68) > 0.9:
                issues.append({"level": "warning", "code": "b1_caption_overlap",
                               "message": f"{scene['scene_id']}: character '{c['ref']}' stands in the caption band."})
    return issues
