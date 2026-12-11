"""B9 plan checks (run on the compiled pen plan, not only the storyboard) and the human review checklist."""
from __future__ import annotations

from ..kit import lettering, pen_schedule
from . import motion_rules, pen_plan

REVIEW_CRITERIA = [
    {"id": "one_pen", "label": "One pen", "check": "Watching at normal speed, only one path grows at any moment; the pen lifts and travels between paths."},
    {"id": "pen_rhythm", "label": "Pen rhythm", "check": "Speed changes within strokes, deliberate pauses, readable letter-by-letter writing; nothing completes in an imperceptible burst."},
    {"id": "line_quality", "label": "Line quality", "check": "Fine black organic lines with visible tapered ends; no boiling, no scan-reveal of a finished picture."},
    {"id": "explanation", "label": "Explanation order", "check": "Action/contact first, then details, then the label or relation; new ink explains something."},
    {"id": "editor_drag", "label": "Editor drag", "check": "Select -> continuous move of the same object -> land -> release; UI attached throughout, gone afterwards; pen paused."},
    {"id": "captions", "label": "Captions", "check": "Gray handwritten single static line, no panel/outline/shadow/pop; clear of the drawing; in sync."},
    {"id": "native_ratio", "label": "Native ratio", "check": "Portrait recomposed vertically (start above, result below), not a shrunk landscape."},
    {"id": "cuts_and_ending", "label": "Cuts and ending", "check": "Clean cuts between canvases; the film ends on the completed white canvas (no fade to black)."},
    {"id": "sound", "label": "Sound", "check": "Light music under a clear voice; only restrained taps/clicks for real edits; no pencil scratching bed."},
]


def validate_scene(scene: dict, fmt: str, style) -> list[dict]:
    sid = scene.get("scene_id", "scene")
    issues: list[dict] = []

    def add(level, code, msg):
        issues.append({"level": level, "code": code, "message": f"{sid}: {msg}"})

    for t in scene.get("texts", []):
        if not lettering.covers(t.get("text", "")):
            add("error", "b9_text_glyphs", f"text '{t.get('text', '')[:24]}' has characters the pen alphabet cannot write "
                                           "(B9 writes printable Latin text only).")
        if len(t.get("text", "")) > 48:
            add("warning", "b9_long_text", f"text '{t['text'][:24]}…' is long for pen writing; keep labels to a few words.")
    try:
        sp = pen_plan.build(scene, style, fmt)
    except Exception as exc:  # noqa: BLE001 - a broken plan is reported, not raised
        add("error", "b9_plan", f"pen plan could not be built ({type(exc).__name__}).")
        return issues
    n, pairs = pen_schedule.max_concurrency(sp.plan.strokes if sp.plan else [])
    if n > 1:
        add("error", "b9_two_pens", f"{len(pairs)} overlapping paths (the canvas has one pen).")
    if sp.plan and sp.plan.overflow > 0.3:
        add("warning", "b9_pen_overflow", f"the drawing needs {sp.plan.overflow:.1f}s more than the scene at the fastest pen; "
                                          "simplify the drawing or give it more narration.")
    for o in sp.owners:
        if o.ref not in sp.kept and o.strokes and o.strokes[0].start - o.onset > 1.5:
            add("warning", "b9_pen_late", f"'{o.gid}' starts {o.strokes[0].start - o.onset:.1f}s after it is due "
                                          "(the pen is busy or an editor drag is in the way).")
    for d in sp.drags:
        ow = sp.owner(d.gid)
        if ow is None:
            add("error", "b9_drag_target", f"drag target '{d.gid}' is not a drawn label or object.")
        elif ow.finish > d.t0 + 1e-3:
            add("error", "b9_drag_unfinished", f"'{d.gid}' is dragged at {d.t0:.2f}s before the pen finishes it ({ow.finish:.2f}s).")
    for a, b in motion_rules.gaps(scene, sp):
        if b - a > motion_rules.MAX_STATIC + 1e-6:
            add("error", "b9_still", f"nothing is drawn or moves from {a:.2f}s to {b:.2f}s (limit {motion_rules.MAX_STATIC}s).")
    if not scene.get("characters") and not scene.get("props") and not scene.get("texts"):
        add("warning", "b9_empty", "empty canvas.")
    return issues
