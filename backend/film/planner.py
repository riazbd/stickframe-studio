"""Beats -> a shot plan.

A free text model chooses one shot per beat from the menu (shots.MENU). It is told what each shot can and cannot show,
so it cannot ask for something the engine cannot make (audit F5, F6). Its reply is untrusted: shots.sanitize clamps it,
and a plan that still breaks the rules is repaired here or replaced by the rule planner.
"""
from __future__ import annotations

import json
import re

from ..core.logging_setup import get_logger
from .beats import Beat, shot_bounds
from .shots import (CAMERAS, DOC_OPS, EFFECTS, FIGURE_POSES, MENU, PATTERNS, SFX, TIMES_OF_DAY, Shot, clean_text,
                    sanitize)

log = get_logger("stickframe.film.planner")


def _menu_text() -> str:
    return "\n".join(f'- "{k}" ({v["kind"]}): {v["use"]}' for k, v in MENU.items())


PROMPT = """You are the film editor for a narrated short video. Plan one shot for every beat of narration.

Title: {title}

Beats (id (spoken length): words spoken; the writer's picture note):
{beats}

Shot menu. Use ONLY these types:
{menu}

Rules:
1. Every beat id appears in exactly one shot, in order. A shot may carry two short beats that belong together, but a
   shot lasts at most 5.5 seconds of speech, and a shot's picture must fit every beat it carries.
2. The picture must show what the words say at that moment. Prefer code shots ("screen_doc", "phone_notify", "clock",
   "kinetic_text", "compare") whenever the words are about a screen, a phone, a time or a number, because they are exact.
3. Painted shots ("place_wide", "detail_insert", "pov", "metaphor") show places and objects only. Their "subject" names
   things, never people: no person, face, eyes, hands, body, reflection of a person, "you" or "your". A "detail_insert",
   "pov" or "metaphor" is only for words that name an object the painting can show (the mug, the window, the laptop).
   Words about the viewer's body or feelings (a sigh, tired eyes, staring, waiting) get "kinetic_text" of those words,
   a "compare", or the "place_wide" of the room; never an unrelated object.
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
   No two painted shots show the same objects; each painting is a new thing to look at.
14. "figure" is the film's one drawn character at the desk, for words about the body or a feeling. "pose" is one of
   {poses}; "cue" is "exhale" only for a sigh or breath, "hum" only for a hum or fan, "blink" only when the shut laptop's
   cursor blinks, else "none". A second pose ("pose2") may follow when the word "switch" is spoken (a sigh, then a hand
   to the nose on "rub"). At most a quarter of the shots are "figure".

Answer with JSON only:
{{"place": "the story's place in a few words", "time_of_day": one of {times},
 "shots": [{{"beats": ["b01"], "type": "...", "subject": "...", "camera": "...", "effect": "none", "sfx": "none",
   ...type fields...}}]}}"""


def plan_with_model(title: str, beats: list[Beat], notes: dict[str, str], fix: list[str] | None = None) -> tuple[dict | None, str]:
    from ..content.engine import GenerationFailed, _ask_json
    lines = []
    for b in beats:
        n = notes.get(b.segment_id, "")
        lines.append(f"{b.id} ({b.end - b.start:.1f}s): {b.text}" + (f"  [note: {clean_text(n, 120)}]" if n else ""))
    prompt = PROMPT.format(title=clean_text(title, 80), beats="\n".join(lines), menu=_menu_text(), ops=list(DOC_OPS),
                           patterns=list(PATTERNS), cameras=list(CAMERAS), effects=list(EFFECTS), sfx=list(SFX),
                           times=list(TIMES_OF_DAY), poses=list(FIGURE_POSES))
    if fix:   # a second try is told exactly what was wrong with the first plan
        prompt += "\n\nYour last plan broke these rules; fix them:\n- " + "\n- ".join(fix[:10])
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


MAX_SPAN = 6.0
_ERASE = re.compile(r"\b(every letter|empty again|erase|delete (it|everything|all))\b", re.I)


def spans(shots: list[Shot], beats: list[Beat]) -> list[float]:
    end = beats[-1].end + 1.2 if beats else 0.0
    return [e - s for s, e in shot_bounds(beats, [x.beat_ids for x in shots], end)]


_STOP = set("""a an the and or of to in on at for with from by into onto over under beside next near its it is are
was were be this that these those your you my our their his her one two some any all very just still only low soft
small little quiet dark open closed shut half light lit""".split())
DETAIL = ("detail_insert", "pov", "metaphor")


def _nouns(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[a-z]+", text.lower()):
        if len(w) > 2 and w not in _STOP:
            out.add(w[:-1] if w.endswith("s") and len(w) > 4 else w)
    return out


def detail_problems(shots: list[Shot], text: dict[str, str]) -> list[tuple[int, str]]:
    """Pilot 4: three painted close-ups showed "a desk lamp beside a closed notebook" for a sigh, a fan's hum and a stare.
    A close-up must show something the words name, and no two paintings may show the same things."""
    out, seen = [], []
    for i, s in enumerate(shots):
        if s.kind != "paint":
            continue
        subj = _nouns(s.subject)
        if s.type in DETAIL:
            words = _nouns(" ".join(text.get(b, "") for b in s.beat_ids))
            if not subj & words:
                out.append((i, f"{s.id} is a painted {s.type} of '{s.subject}' but its words name none of it; use "
                               f"kinetic_text of the words, a compare or the place_wide"))
                continue
        for j, prev in seen:
            if len(subj & prev) >= 2 and shots[i].type != "place_wide":
                out.append((i, f"{s.id} paints the same things as {shots[j].id}; show something else"))
                break
        seen.append((i, subj))
    return out


def repair_details(shots: list[Shot], text: dict[str, str]) -> list[str]:
    """Last resort after the model's tries: a close-up that fits nothing becomes the spoken words on screen (exact by
    construction), or the room's wide when kinetic text sits next to it."""
    notes = []
    for i, why in detail_problems(shots, text):
        s = shots[i]
        nb = [shots[k].type for k in (i - 1, i + 1) if 0 <= k < len(shots)]
        words = " ".join(text.get(b, "") for b in s.beat_ids)
        if "kinetic_text" not in nb and len(words.split()) <= 12:
            s.type, s.text, s.subject, s.camera, s.effect = "kinetic_text", words, "", "still", "none"
        else:
            s.type, s.subject, s.camera = "place_wide", "the whole room, seen wide", "push_in"
        notes.append(f"{s.id}: now {s.type} ({why})")
    return notes


def plan_problems(shots: list[Shot], beats: list[Beat]) -> list[str]:
    """What the plan gets wrong before anything is drawn (pilot 3: a weak free model gave half the shots to the screen,
    ran two shots past 7 seconds and opened on a near-empty screen)."""
    out = variety_problems(shots)
    for s, d in zip(shots, spans(shots, beats)):
        if d > MAX_SPAN:
            out.append(f"{s.id} ({'+'.join(s.beat_ids)}) lasts {d:.1f}s; split it into shots of at most 5.5s")
    n = len(shots)
    screens = sum(1 for s in shots if s.type == "screen_doc")
    if n and screens > n / 3 + 0.5:
        out.append(f"{screens} of {n} shots are screen_doc; at most a third may be")
    painted = sum(1 for s in shots if s.kind == "paint")
    if n >= 8 and painted < 4:
        out.append(f"only {painted} painted shots; use at least four, so the room is seen")
    if shots and shots[0].type == "screen_doc" and not any(o.op == "type" for o in shots[0].ops):
        out.append("the film opens on an empty screen; open on the hook as kinetic_text or a painted shot")
    out += [why for _, why in detail_problems(shots, {b.id: b.text for b in beats})]
    return out


def split_long(shots: list[Shot], beats: list[Beat]) -> list[str]:
    """Last resort for a shot that still runs past MAX_SPAN: split it at the beat nearest its middle. The second part
    keeps the type with another framing or camera, so it shows the same thing from closer or further."""
    notes = []
    changed = True
    while changed:
        changed = False
        for i, (s, d) in enumerate(zip(shots, spans(shots, beats))):
            if d <= MAX_SPAN or len(s.beat_ids) < 2:
                continue
            k = max(1, len(s.beat_ids) // 2)
            t = Shot(**{**s.__dict__, "id": s.id + "b", "beat_ids": s.beat_ids[k:], "ops": [], "checks": {}})
            s.beat_ids = s.beat_ids[:k]
            if t.type in FRAMED:
                t.frame = "close" if s.frame == "full" else "full"
            t.camera = "pull_out" if s.camera != "pull_out" else "push_in"
            if t.type == "phone_notify":
                t.pulses = max(1, min(3, s.pulses))
            if t.type == "clock":
                t.clock_from = s.clock_to
            shots.insert(i + 1, t)
            notes.append(f"{s.id}: split, {d:.1f}s was too long")
            changed = True
            break
    for j, s in enumerate(shots):
        s.id = f"shot_{j + 1:02d}"
    return notes


def fix_doc_ops(shots: list[Shot], text: dict[str, str]) -> list[str]:
    """The words decide what the document does: "backspace every letter" / "empty again" clears it all."""
    notes = []
    for s in shots:
        if s.type != "screen_doc":
            continue
        words = " ".join(text.get(b, "") for b in s.beat_ids)
        if _ERASE.search(words):
            for o in s.ops:
                if o.op in ("backspace", "delete"):
                    o.op = "backspace_all"
                    notes.append(f"{s.id}: '{o.op}' because the words empty the page")
    return notes


def plan(title: str, beats: list[Beat], notes: dict[str, str], use_model: bool = True, tries: int = 3) -> dict:
    """{"place", "time_of_day", "shots": [Shot], "notes": [...], "planner": str}

    The model gets up to `tries` attempts; each retry is told what the last plan broke, and the plan with the fewest
    problems is kept."""
    text = {b.id: b.text for b in beats}
    best = None
    fix: list[str] = []
    for attempt in range(tries if use_model else 1):
        raw, who = (plan_with_model(title, beats, notes, fix) if use_model else (None, "rules"))
        if not raw:
            break
        shots, sn = sanitize(raw, [b.id for b in beats], text)
        sn += repair_variety(shots)
        probs = plan_problems(shots, beats)
        if best is None or len(probs) < len(best[3]):
            best = (raw, who, (shots, sn), probs)
        if not probs:
            break
        fix = probs
        log.info("plan try %d broke %d rule(s): %s", attempt + 1, len(probs), "; ".join(probs[:4]))
    if best is None:
        raw, who = plan_by_rules(beats, notes), "rules" if not use_model else "rules (model failed)"
        shots, sn = sanitize(raw, [b.id for b in beats], text)
        sn += repair_variety(shots)
    else:
        raw, who, (shots, sn), probs = best
        sn += [f"left after {tries} tries: {p}" for p in probs]
    place = clean_text(raw.get("place"), 110) or "a small home office"
    tod = str(raw.get("time_of_day", "night")).lower()
    tod = tod if tod in TIMES_OF_DAY else "night"
    sn += repair_details(shots, text) + split_long(shots, beats) + fix_doc_ops(shots, text)
    return {"place": re.sub(r"\b(your|my|his|her|their)\b", "a", place, flags=re.I), "time_of_day": tod,
            "shots": shots, "notes": sn, "planner": who, "raw": json.loads(json.dumps(raw))}
