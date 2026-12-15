"""Beats -> a shot plan.

A free text model chooses one shot per beat from the menu (shots.MENU). It is told what each shot can and cannot show,
so it cannot ask for something the engine cannot make (audit F5, F6). Its reply is untrusted: shots.sanitize clamps it,
and a plan that still breaks the rules is repaired here or replaced by the rule planner.
"""
from __future__ import annotations

import json
import re

from ..core.logging_setup import get_logger
from .beats import Beat
from .shots import CAMERAS, DOC_OPS, EFFECTS, MENU, PATTERNS, SFX, TIMES_OF_DAY, Shot, clean_text, sanitize

log = get_logger("stickframe.film.planner")


def _menu_text() -> str:
    return "\n".join(f'- "{k}" ({v["kind"]}): {v["use"]}' for k, v in MENU.items())


PROMPT = """You are the film editor for a narrated short video. Plan one shot for every beat of narration.

Title: {title}

Beats (id: words spoken; the writer's picture note):
{beats}

Shot menu. Use ONLY these types:
{menu}

Rules:
1. Every beat id appears in exactly one shot, in order. A shot may carry two short beats that belong together.
2. The picture must show what the words say at that moment. Prefer code shots ("screen_doc", "phone_notify", "clock",
   "kinetic_text", "compare") whenever the words are about a screen, a phone, a time or a number, because they are exact.
3. Painted shots ("place_wide", "detail_insert", "pov", "metaphor") show places and objects only. Their "subject" names
   things, never people: no person, face, eyes, hands, body, reflection of a person, "you" or "your". Describe objects,
   light and the room instead (for "you rub your eyes" use "a desk lamp turned low beside a closed notebook").
4. One place for the whole story ("place"), named with the objects the story uses so every painting shows the same
   room (e.g. "a small dark bedroom desk with an open laptop, a phone and a mug"), unless the words clearly move. A word inside a sentence never changes the
   place ("bridge of your nose" is not a bridge).
5. Variety: never three shots of the same type in a row; use at least four different types in the film.
6. "kinetic_text" uses only words the narrator says in that beat. Use it for the hook, a punchline and the final ask.
7. "screen_doc" ops are a list of {{"op": one of {ops}, "text": words typed (only for "type")}}. The document's text
   carries over from one screen_doc shot to the next. "frame" is "full" or "close". Set "dark": true only when the
   laptop is shut. effect "lid_close" shows the lid shutting.
8. "clock" uses "clock_from" and "clock_to" as "H:MM"; they must agree with the words (three minutes pass: 2:47 -> 2:50).
9. "phone_notify" uses "title" (the app, one or two words, e.g. "Messages") and "body" (two to four plain words, e.g.
   "New message"; never a person's name, never words the narrator does not imply), "pulses" (1 to 3) and "frame"
   ("full" shows the phone on the desk, "close" fills the frame with the notification).
10. "compare" uses "left", "right" (one or two words each) and "left_pattern"/"right_pattern" from {patterns}.
11. camera is one of {cameras}; effect one of {effects}; sfx one of {sfx}.
12. At most a third of the shots are "screen_doc". When the words stay on the screen for several beats, put the typing in
   fewer, longer screen shots and cut away for a beat to a painted detail of the room or a short kinetic line.
13. Painted "detail_insert" and "metaphor" subjects are simple solid everyday objects that a painter draws well and a
   viewer names at a glance: a mug, a desk lamp, a notebook, a pen, a sticky note, a phone lying face down, a window, the
   closed laptop seen from the side. Never a fan, vent, cable, small light, glow, sound, pattern or texture on its own.

Answer with JSON only:
{{"place": "the story's place in a few words", "time_of_day": one of {times},
 "shots": [{{"beats": ["b01"], "type": "...", "subject": "...", "camera": "...", "effect": "none", "sfx": "none",
   ...type fields...}}]}}"""


def plan_with_model(title: str, beats: list[Beat], notes: dict[str, str]) -> tuple[dict | None, str]:
    from ..content.engine import GenerationFailed, _ask_json
    lines = []
    for b in beats:
        n = notes.get(b.segment_id, "")
        lines.append(f"{b.id}: {b.text}" + (f"  [note: {clean_text(n, 120)}]" if n else ""))
    prompt = PROMPT.format(title=clean_text(title, 80), beats="\n".join(lines), menu=_menu_text(), ops=list(DOC_OPS),
                           patterns=list(PATTERNS), cameras=list(CAMERAS), effects=list(EFFECTS), sfx=list(SFX),
                           times=list(TIMES_OF_DAY))
    try:
        data, res = _ask_json(prompt, "film_plan", 6000, temperature=0.4, use_cache=False)
        return (data if isinstance(data, dict) else None), f"{res.provider}/{res.model}"
    except (GenerationFailed, Exception) as e:  # noqa: BLE001 - no model: the rule planner
        log.info("film planner model failed: %s", type(e).__name__)
        return None, f"failed: {type(e).__name__}"


# ------------------------------------------------------------------ rule planner (no model needed)
_SCREEN = re.compile(r"\b(cursor|type|typed|typing|backspace|delete|highlight|document|letter|letters|word|title|screen|page)\b", re.I)
_PHONE = re.compile(r"\b(phone|notification|text message|buzz|chime|chimes)\b", re.I)
_TIME = re.compile(r"\b(minutes?|hours?|o'clock|\d{1,2}:\d{2}|clock|midnight)\b", re.I)


def plan_by_rules(beats: list[Beat], notes: dict[str, str]) -> dict:
    shots = []
    for i, b in enumerate(beats):
        t = b.text
        if i == 0 or i == len(beats) - 1 or t.strip().endswith("?"):
            shots.append({"beats": [b.id], "type": "kinetic_text", "text": t, "camera": "still"})
        elif _PHONE.search(t):
            shots.append({"beats": [b.id], "type": "phone_notify", "pulses": 2, "sfx": "buzz"})
        elif _TIME.search(t):
            shots.append({"beats": [b.id], "type": "clock", "clock_from": "2:47", "clock_to": "2:50", "sfx": "tick"})
        elif _SCREEN.search(t):
            shots.append({"beats": [b.id], "type": "screen_doc", "ops": [{"op": "wait"}], "frame": "full" if i % 2 else "close"})
        else:
            shots.append({"beats": [b.id], "type": "detail_insert" if i % 2 else "place_wide",
                          "subject": notes.get(b.segment_id) or "a quiet desk at night", "camera": "push_in"})
    return {"place": "a small home office", "time_of_day": "night", "shots": shots}


# ------------------------------------------------------------------ plan checks and repairs
def variety_problems(shots: list[Shot]) -> list[str]:
    out = []
    key = lambda s: (s.type, s.frame if s.type == "screen_doc" else "")  # noqa: E731
    for i in range(2, len(shots)):
        if key(shots[i]) == key(shots[i - 1]) == key(shots[i - 2]):
            out.append(f"{shots[i - 2].id}..{shots[i].id}: three {shots[i].type} shots in a row")
    if len({s.type for s in shots}) < min(4, len(shots)):
        out.append("fewer than four shot types")
    return out


FRAMED = ("screen_doc", "phone_notify")


def repair_variety(shots: list[Shot]) -> list[str]:
    """Break up repeats without changing what they show: two neighbouring screen or phone shots never share a framing
    (pilot 2: two identical phone shots ran for eight seconds), and three same shots in a row get another camera."""
    notes = []
    for i in range(1, len(shots)):
        a, b = shots[i - 1], shots[i]
        if a.type == b.type and a.type in FRAMED and a.frame == b.frame and not b.dark and b.effect != "lid_close":
            b.frame = "close" if a.frame == "full" else "full"
            notes.append(f"{b.id}: {b.type} framing changed to {b.frame} so it differs from {a.id}")
    for i in range(2, len(shots)):
        a, b, c = shots[i - 2], shots[i - 1], shots[i]
        if a.type == b.type == c.type:
            if b.type in FRAMED and a.frame == c.frame == b.frame:
                b.frame = "close" if a.frame == "full" else "full"
                notes.append(f"{b.id}: screen framing changed to {b.frame} for variety")
            else:
                b.camera = "pull_out" if a.camera != "pull_out" else "pan_left"
                notes.append(f"{b.id}: camera changed to {b.camera} for variety")
    return notes


def plan(title: str, beats: list[Beat], notes: dict[str, str], use_model: bool = True) -> dict:
    """{"place", "time_of_day", "shots": [Shot], "notes": [...], "planner": str}"""
    raw, who = (plan_with_model(title, beats, notes) if use_model else (None, "rules"))
    if not raw:
        raw, who = plan_by_rules(beats, notes), who if who != "rules" else "rules"
        who = "rules" if who.startswith("failed") is False and who == "rules" else f"rules ({who})"
    text = {b.id: b.text for b in beats}
    shots, sn = sanitize(raw, [b.id for b in beats], text)
    place = clean_text(raw.get("place"), 110) or "a small home office"
    tod = str(raw.get("time_of_day", "night")).lower()
    tod = tod if tod in TIMES_OF_DAY else "night"
    sn += repair_variety(shots)
    return {"place": re.sub(r"\b(your|my|his|her|their)\b", "a", place, flags=re.I), "time_of_day": tod,
            "shots": shots, "notes": sn, "planner": who, "raw": json.loads(json.dumps(raw))}
