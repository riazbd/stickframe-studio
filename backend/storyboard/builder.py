"""Storyboard creation and finishing.

* `generate_ai` - asks the free-only router for a storyboard in the style's vocabulary, then
  validates (pydantic + vocabulary) with one bounded repair pass.
* `build_rule_based` - deterministic offline draft from the script (keyword -> background/props/
  actions). Labeled "rule-based draft" so it is never mistaken for AI or hand-made work.
* `finish` - applies the style's opening template, motion-density rules and shot planning, then
  collects style validation issues and measured motion reports.
"""
from __future__ import annotations

import copy
import json
import hashlib
import re
from functools import lru_cache

from pydantic import ValidationError

from ..animation.motion_analysis import motion_report
from ..audio.narration import estimate_duration, strip_tags
from ..assets.prop_geometry import PROPS
from ..config.settings import FORMATS
from ..content.engine import GenerationFailed, _ask_json, load_prompt
from ..rendering.mood import story_tone
from ..styles.registry import get_style
from .schema import ACTIONS, CAMERA_MOVES, EXPRESSIONS, SCHEMA_VERSION, STYLE_ONLY_ACTIONS, TEXT_ROLES, TRANSITIONS, Storyboard

# ------------------------------------------------------------------ vocabulary
def vocabulary(style_id: str) -> dict:
    st = get_style(style_id)
    chars = st.characters()
    actions = [a for a in ACTIONS if a not in STYLE_ONLY_ACTIONS or a in st.traits.extra_actions]
    return {"characters": {cid: c.get("role", c.get("description", "")) for cid, c in chars.items()},
            "backgrounds": st.background_templates(), "props": sorted(PROPS), "actions": actions,
            "expressions": sorted(st.expressions()), "poses": sorted(st.poses()), "text_roles": TEXT_ROLES,
            "camera_moves": CAMERA_MOVES}


def sanitize(data: dict, style_id: str, fmt: str) -> tuple[dict, list[str]]:
    """Coerce near-misses to valid vocabulary; report what was changed. Unknown ids that cannot be
    mapped are left for validation to reject."""
    voc = vocabulary(style_id)
    canon = getattr(get_style(style_id), "canonical_character", lambda x: x)
    notes = []
    data = copy.deepcopy(data)
    data["style"], data["format"] = style_id, fmt
    data.setdefault("schema_version", SCHEMA_VERSION)
    for i, sc in enumerate(data.get("scenes", []), start=1):
        sc["sequence"] = i
        sc["scene_id"] = f"scene_{i:03d}"
        if not sc.get("narration_segment_ids"):
            # a long video failed because the model filed its lines under another key (2026-12-12)
            for key in ("segment_ids", "narration_ids", "narration_segments", "segments", "segment_id", "narration"):
                v = sc.get(key)
                if isinstance(v, (str, int)):
                    v = [v]
                if isinstance(v, list) and v:
                    ids = [str(x.get("id")) if isinstance(x, dict) else str(x) for x in v]
                    if all(len(x) < 40 for x in ids):
                        sc["narration_segment_ids"] = ids
                        notes.append(f"{sc['scene_id']}: narration ids read from '{key}'")
                        break
        cam = sc.get("camera")
        if isinstance(cam, dict) and cam.get("move") not in CAMERA_MOVES:
            mv = str(cam.get("move") or "").lower().replace("-", "_").replace(" ", "_")
            near = next((m for m in CAMERA_MOVES if m in mv or mv in m and mv), None)
            near = near or ("push_in" if "zoom_in" in mv or "dolly_in" in mv else "pull_out" if "zoom_out" in mv or "dolly_out" in mv
                            else "pan_left" if "left" in mv else "pan_right" if "right" in mv else "static")
            notes.append(f"{sc['scene_id']}: camera move '{cam.get('move')}' -> '{near}'")
            cam["move"] = near
        sc["visual_style"] = style_id
        bg = sc.setdefault("background", {})
        bg.pop("painting", None)  # set only by the studio at render time, never by a model
        loc = re.sub(r"[^A-Za-z0-9 ,'&-]+", " ", str(bg.get("location") or ""))
        bg["location"] = re.sub(r"\s+", " ", loc).strip()[:60]
        if bg.get("template") not in voc["backgrounds"]:
            notes.append(f"{sc['scene_id']}: background '{bg.get('template')}' -> 'blank'")
            bg["template"] = "blank"
        for c in sc.get("characters", []):
            if c.get("character_id"):
                c["character_id"] = canon(c["character_id"])
            if c.get("character_id") not in voc["characters"]:
                fallback = list(voc["characters"])[0]
                notes.append(f"{sc['scene_id']}: character '{c.get('character_id')}' -> '{fallback}'")
                c["character_id"] = fallback
            if c.get("pose") and c["pose"] not in voc["poses"]:
                notes.append(f"{sc['scene_id']}: pose '{c['pose']}' -> 'stand'")
                c["pose"] = "stand"
            if c.get("expression") and c["expression"] not in voc["expressions"]:
                c["expression"] = "neutral"
        sc["props"] = [p for p in sc.get("props", []) if p.get("prop_id") in PROPS or notes.append(
            f"{sc['scene_id']}: dropped unknown prop '{p.get('prop_id')}'")]
        chars = {c.get("ref") for c in sc.get("characters", [])}
        for p in sc["props"]:
            if "state" in p and not isinstance(p["state"], dict):  # models write state: "screen_on"
                notes.append(f"{sc['scene_id']}: prop '{p.get('ref')}' state '{p['state']}' dropped")
                p["state"] = {}
            if p.get("held_by") and str(p["held_by"]).split(".")[0] not in chars:
                p["held_by"] = None
        tr = sc.get("transition")
        if isinstance(tr, dict) and tr.get("type") not in TRANSITIONS:
            tr["type"] = nearest_transition(tr.get("type"))
            notes.append(f"{sc['scene_id']}: transition -> '{tr['type']}'")
        refs = {x["ref"] for k in ("characters", "props", "texts", "lights") for x in sc.get(k, []) if "ref" in x}
        evs = []
        for j, ev in enumerate(sc.get("animation_events", [])):
            if ev.get("action") not in voc["actions"]:
                notes.append(f"{sc['scene_id']}: dropped unknown action '{ev.get('action')}'")
                continue
            if ev.get("target", "") not in refs | {"camera", "scene", ""}:
                notes.append(f"{sc['scene_id']}: dropped event on unknown target '{ev.get('target')}'")
                continue
            ev.setdefault("id", f"e{j + 1}")
            evs.append(ev)
        sc["animation_events"] = evs
        for t in sc.get("texts", []):
            if t.get("role") not in TEXT_ROLES:
                t["role"] = "headline"
            t["text"] = str(t.get("text", ""))[:160]
    return data, notes


def nearest_transition(name) -> str:
    n = str(name or "").lower()
    for key, tr in (("black", "dip_black"), ("white", "dip_white"), ("fade", "fade"), ("dissolve", "fade"),
                    ("wipe", "wipe"), ("match", "match")):
        if key in n:
            return tr
    return "cut"


def prune_dangling_events(scene: dict) -> int:
    """Drop events whose target left the scene (a text removed by layout, a prop dropped), or whose action no style
    rule should have added. Returns how many."""
    refs = {x.get("ref") for k in ("characters", "props", "texts", "lights") for x in scene.get(k, []) or []}
    evs = scene.get("animation_events", []) or []
    keep = [e for e in evs if e.get("target", "") in refs | {"camera", "scene", ""} and e.get("action") in ACTIONS]
    scene["animation_events"] = keep
    return len(evs) - len(keep)


def match_segment_ids(scenes: list[dict], order: list[str]) -> None:
    """Models write "seg_1", "1" or "segment 1" for "seg_001": map ids by their number when that is unambiguous."""
    by_num: dict[int, str] = {}
    for sid in order:
        m = re.search(r"(\d+)\s*$", str(sid))
        if m:
            by_num.setdefault(int(m.group(1)), sid)
    known = set(order)
    for sc in scenes:
        out = []
        for sid in sc.get("narration_segment_ids") or []:
            if sid not in known:
                m = re.search(r"(\d+)\s*$", str(sid))
                sid = by_num.get(int(m.group(1)), sid) if m else sid
            if sid not in out:
                out.append(sid)
        sc["narration_segment_ids"] = out


def spread_segments(scenes: list[dict], order: list[str]) -> None:
    """The model gave no scene any narration: hand the segments out in order, evenly across the scenes."""
    n, m = len(order), len(scenes)
    for k, sc in enumerate(scenes):
        sc["narration_segment_ids"] = order[k * n // m:(k + 1) * n // m]


def validate(data: dict) -> Storyboard:
    return Storyboard.model_validate(data)


# ------------------------------------------------------------------ AI path
SHORT_CHUNK_AFTER = 18  # a Short with more lines than this is storyboarded in parts like a long video
LONG_CHUNK_SEGMENTS = 10  # a long video's storyboard is asked for in parts: 50 lines in one answer ran past the
# model's output budget, the JSON came back cut, and the whole video fell back to the rule draft


def _chunks(segments: list, size: int) -> list[list]:
    n = max(1, round(len(segments) / size))
    return [segments[k * len(segments) // n:(k + 1) * len(segments) // n] for k in range(n)]


def lead_of(scenes: list[dict], style_id: str) -> tuple[str, str] | None:
    """(ref, character_id) of the figure seen in the most scenes, never a threat; the first seen wins a tie."""
    chars = get_style(style_id).characters()
    seen: dict[str, int] = {}
    looks: dict[str, str] = {}
    for sc in scenes:
        for c in sc.get("characters", []):
            ref, cid = c.get("ref"), c.get("character_id")
            if not ref or "threat" in str((chars.get(cid) or {}).get("role", "")):
                continue
            seen[ref] = seen.get(ref, 0) + 1
            looks.setdefault(ref, cid)
    if not seen:
        return None
    lead = max(seen, key=lambda r: seen[r])
    return lead, looks[lead]


def _swap_refs(scene: dict, a: str, b: str) -> None:
    def sw(v):
        if v == a:
            return b
        if v == b:
            return a
        if isinstance(v, str) and "." in v and v.split(".")[0] in (a, b):  # held_by "hero.f"
            head, _, limb = v.partition(".")
            return f"{b if head == a else a}.{limb}"
        return v
    for c in scene.get("characters", []):
        c["ref"] = sw(c.get("ref"))
    for q in scene.get("props", []):
        if q.get("held_by"):
            q["held_by"] = sw(q["held_by"])
    for e in scene.get("animation_events", []):
        e["target"] = sw(e.get("target"))
        prm = e.get("params")
        if isinstance(prm, dict):
            for k, v in list(prm.items()):
                prm[k] = sw(v)


def match_lead(before: list[dict], part: list[dict], style_id: str) -> None:
    """Parts of a long storyboard are written separately and each picks its own lead: give a later part's lead the
    first part's ref and look, so the film keeps one main character (and the series host lands on all of it)."""
    first, mine = lead_of(before, style_id), lead_of(part, style_id)
    if not first or not mine:
        return
    (ref0, look0), (ref1, look1) = first, mine
    for sc in part:
        if ref1 != ref0:
            _swap_refs(sc, ref1, ref0)
        for c in sc.get("characters", []):
            if c.get("ref") == ref0:
                c["character_id"] = look0
            elif c.get("character_id") == look0:
                c["character_id"] = look1 if look1 != look0 else c["character_id"]


def renumber_scenes(scenes: list[dict]) -> None:
    for k, sc in enumerate(scenes, start=1):
        sc["scene_id"], sc["sequence"] = f"scene_{k:03d}", k


def generate_ai(script: dict, style_id: str, fmt: str, notes: str = "") -> dict:
    """AI storyboard. A long script is storyboarded part by part, each part with the story so far as context; a part
    the model cannot do becomes a rule draft for just those lines instead of costing the whole video."""
    segs_all = script.get("segments") or []
    # Shorts run to 28 lines now (story band): 24 lines in one answer dropped the first 17 (2026-12-12), so they are
    # asked for in parts too once they pass SHORT_CHUNK_AFTER.
    limit = LONG_CHUNK_SEGMENTS * 1.5 if fmt == "long" else SHORT_CHUNK_AFTER
    if len(segs_all) <= limit:
        return _generate_ai_part(script, style_id, fmt, notes)
    parts = _chunks(segs_all, LONG_CHUNK_SEGMENTS)
    same = ("the same cast, look and recurring host as the other parts; start fresh places and shots of your own"
            if fmt == "long" else "the same cast, look and main setting as the other parts; vary the shots")
    scenes, sanitized, sources, attempts = [], [], [], []
    for k, part in enumerate(parts, start=1):
        sub = {**script, "segments": part}
        before = " ".join(strip_tags(x["text"]) for p in parts[:k - 1] for x in p)[-1200:]
        cue = (f"This is part {k} of {len(parts)} of one {'long video' if fmt == 'long' else 'Short'}. Keep {same}."
               + (f" Story so far: {before}" if before else ""))
        try:
            got = _generate_ai_part(sub, style_id, fmt, (notes + "\n\n" + cue).strip())
            attempts += list(got.get("attempts") or [])
            sources.append(got["source"])
        except Exception as e:  # noqa: BLE001 - one bad part falls back alone
            got = build_rule_based(sub, style_id, fmt)
            sanitized.append(f"part {k}: AI storyboard failed ({str(e)[:120]}); rule draft for these lines")
            sources.append("rule")
        part_scenes = got["storyboard"]["scenes"]
        if scenes:
            match_lead(scenes, part_scenes, style_id)
        scenes += part_scenes
        sanitized += got.get("sanitized") or []
    if all(src == "rule" for src in sources):
        raise GenerationFailed("every part of the long storyboard failed; see the notes", attempts=attempts)
    renumber_scenes(scenes)
    sb = validate({"schema_version": SCHEMA_VERSION, "style": style_id, "format": fmt, "scenes": scenes})
    ai = [x for x in sources if x != "rule"]
    return {"storyboard": sb.model_dump(), "source": f"{ai[0]} ({len(ai)}/{len(parts)} parts)", "sanitized": sanitized,
            "attempts": attempts}


def _generate_ai_part(script: dict, style_id: str, fmt: str, notes: str = "") -> dict:
    st = get_style(style_id)
    voc = vocabulary(style_id)
    segs = [{"id": s["id"], "beat": s.get("beat"), "text": strip_tags(s["text"]), "visual": s.get("visual"),
             "approx_seconds": estimate_duration(s["text"])} for s in script["segments"]]
    prompt = load_prompt("storyboard", style_name=st.info.name, style_id=style_id,
                         format="YouTube Short" if fmt == "short" else "long-form", aspect=FORMATS[fmt].aspect,
                         characters=json.dumps(voc["characters"], ensure_ascii=False), backgrounds=", ".join(b for b in voc["backgrounds"] if b != "blank"),
                         props=", ".join(voc["props"]), actions=", ".join(voc["actions"]), expressions=", ".join(voc["expressions"]),
                         text_roles=", ".join(voc["text_roles"]), camera_moves=", ".join(voc["camera_moves"]),
                         motion_rule=f"no more than {st.max_static_seconds:.1f}s without meaningful local motion",
                         style_notes=st.storyboard_notes(), segments=json.dumps(segs, ensure_ascii=False))
    if notes and str(notes).strip():
        prompt += ("\n\nDirection notes (follow them unless they conflict with the rules and vocabulary above):\n"
                   + str(notes).strip()[:3000])
    notes_holder: list[str] = []

    def _validate(d):
        clean, notes = sanitize(d if isinstance(d, dict) else {"scenes": d}, style_id, fmt)
        if not getattr(st.traits, "canvas_continuation", False):
            notes += fill_void_places(clean.get("scenes") or [], {s["id"]: s["text"] for s in segs},
                                      [t for t in st.background_templates() if t != "blank"])
        clean, placed = ground_places(clean, script, style_id)
        clean, varied = vary_places(clean, script, style_id)
        notes_holder[:] = notes + placed + varied
        # A storyboard that drops narration renders a 5-second video that passes every other check.
        # A few dropped segments are attached to the scene of the segment before them; most dropped -> invalid.
        order = [s["id"] for s in segs]
        scenes = clean.get("scenes") or []
        match_segment_ids(scenes, order)
        covered = {sid for sc in scenes for sid in (sc.get("narration_segment_ids") or [])} & set(order)
        missing = [sid for sid in order if sid not in covered]
        if not scenes:
            raise ValueError("the model returned no scenes")
        if not covered:
            # ids none of which name a line (2026-12-13: a Short's 13 lines all "missing") are no narration at all;
            # long scenes hold several lines, and split_long_scenes cuts Shorts' apart later
            spread_segments(scenes, order)
            notes_holder.append("no scene had narration: segments spread over the scenes in order")
            missing = []
        if missing and scenes and len(missing) <= max(1, len(order) * 0.4):
            for sid in missing:
                i = order.index(sid)
                host = scenes[0]
                for prev in reversed(order[:i]):
                    hit = next((sc for sc in scenes if prev in (sc.get("narration_segment_ids") or [])), None)
                    if hit is not None:
                        host = hit
                        break
                ids = list(host.get("narration_segment_ids") or [])
                ids.append(sid)
                host["narration_segment_ids"] = sorted(ids, key=lambda x: order.index(x) if x in order else 999)
            notes_holder.append(f"attached dropped narration segments {missing} to neighbouring scenes")
            missing = []
        if missing:
            raise ValueError(f"every narration segment must be in a scene's narration_segment_ids; missing: {missing}")
        return validate(clean)
    # ~450 tokens per scene; a 3000 cap cut 8-scene Shorts mid-array and the JSON repair returned no scenes
    cap = 12000 if fmt == "long" else min(14000, max(9000, 520 * len(segs) + 1500))
    sb, res = _ask_json(prompt, "storyboard", cap, validate=_validate, use_cache=False)
    return {"storyboard": sb.model_dump(), "source": res.source, "sanitized": notes_holder, "attempts": res.attempts}


# ------------------------------------------------------------------ rule-based path
BG_KEYWORDS = {
    "office": ["work", "boss", "office", "meeting", "email", "job", "desk", "task", "to-do", "deadline", "project"], "kitchen": ["cook", "food", "kitchen", "eat", "coffee", "cafe", "café", "restaurant", "waiter", "dinner", "lunch", "breakfast"],
    "bedroom": ["sleep", "bed", "night", "dream", "wake", "alarm", "pillow", "blanket", "mattress"], "classroom": ["school", "class", "learn", "teacher", "exam", "study", "puzzle", "quiz", "homework"],
    "street": ["street", "walk", "outside", "city", "car", "road"], "forest": ["forest", "tree", "woods", "hike"],
    "store": ["buy", "shop", "store", "money", "price"], "lab": ["science", "experiment", "brain", "test", "research"],
    "space": ["space", "planet", "rocket", "star"], "beach": ["beach", "sea", "ocean", "sun"],
    "alley": ["alley", "follow", "footsteps", "behind"], "hallway": ["hallway", "corridor", "door"],
    "basement": ["basement", "stairs", "below", "downstairs"], "elevator": ["elevator", "lift", "floor"],
    "parking": ["parking", "garage"], "road": ["highway", "drive", "road"], "rooftop": ["roof", "rooftop", "skyline"],
    "room": ["home", "room", "house", "living", "sofa", "couch", "show", "binge", "netflix", "tv"],
}
# Explainers (not thrillers): each line is a new example, so a line that names no place of its own keeps the last place
# for at most this many scenes and then moves on, in this order. Psych sheet 2026-12-12: all ten scenes were one lab.
EXPLAINER_HOLD = 2
EXPLAINER_PLACES = ["room", "office", "kitchen", "street", "classroom", "store", "bedroom", "city", "field"]
# Explainer acting: a rule draft left every lead "neutral", so the Shorts pose picker only ever chose talk or point and
# ten scenes read as one. The line's own words pick the feeling (first match wins); the pose follows the feeling.
EXPLAINER_MOODS = [
    ("shocked", re.compile(r"\b(shock|wow|whoa|unbelievable|insane)")),
    ("surprised", re.compile(r"\b(surpris|turns out|actually|secret|weird|strange|odd)")),
    ("confused", re.compile(r"\b(confus|why|how come|makes no sense|puzzl|riddle)")),
    ("worried", re.compile(r"\b(didn.t finish|never finish|stuck|nag|can't stop|cannot stop|unfinished|anxi|stress|worr|itch|bugg|haunt)")),
    ("exhausted", re.compile(r"\b(tired|exhaust|burn(ed|t)? out|drain)")),
    ("relieved", re.compile(r"\b(relie|finally|finish|done|calm|let go|free)")),
    ("determined", re.compile(r"\b(try|start|write|plan|trick|fix|next time|step|tip|instead)")),
    ("happy", re.compile(r"\b(win|better|love|great|good news|smile)")),
    ("curious", re.compile(r"\?|\b(wonder|ever notice|imagine|what if|here's)")),
]
EXPLAINER_PROP_SCALE = 1.9      # props that carry the idea fill a phone screen; at 1.0 a brain was a speck on the floor
EXPLAINER_PROP_UNITS = 46       # ...but only small things grow: a prop is scaled toward this many units on its long side
EXPLAINER_HELD_SCALE = 1.8      # a held prop sits in the hand at chest height
EXPLAINER_HELD_UNITS = 30
# a neutral line still gets its own body language, never the last scene's
EXPLAINER_NEUTRAL_POSES = ["talk", "think", "point", "lean_in", "shrug"]


def explainer_scale(prop_id: str, held: bool = False) -> float:
    """Small props grow so they read on a phone; furniture and big things keep their size."""
    if prop_id in SHORTS_PROP_FIXTURES or prop_id not in PROPS:
        return 1.0
    side = max(PROPS[prop_id].size) or 1
    units, cap = (EXPLAINER_HELD_UNITS, EXPLAINER_HELD_SCALE) if held else (EXPLAINER_PROP_UNITS, EXPLAINER_PROP_SCALE)
    if not held and PROPS[prop_id].handheld:
        cap = min(cap, 1.4)  # a hand-sized thing on the floor at hip height reads as giant
    return round(min(cap, max(1.0, units / side)), 2)


def explainer_mood(text: str, avail, prev: str | None = None) -> str:
    """The feeling a teaching line plays, from its words. A second hit replaces a repeat of the last scene's feeling."""
    low = text.lower()
    hits = [m for m, rx in EXPLAINER_MOODS if m in avail and rx.search(low)]
    if not hits:
        return "neutral"
    return next((m for m in hits if m != prev), hits[0])
# Words that name a place outright. Only these move a story to a new place after its first scene; the cues above
# ("footsteps", "door", "night") are too weak and would scatter one house story across an alley and a street.
from .places import AMBIGUOUS, EXTRA_PLACES, NOT_PLACES, PLACE_NOUNS, VOID_WORDS, all_place_nouns, template_nouns  # noqa: E402


# ------------------------------------------------------------------ places from the narration
# The painter paints what background.location says. Models often keep a generic template ("alley") while the narration
# names another place ("a basement with no windows"); the judge then sees a picture that contradicts the voice.
_DETERMINERS = r"(?:an?|the|this|that|my|his|her|their|our|your|its)"
_QUALIFIER = (r"(?:\s+(?:with|without|that has|that had|full of)\s+[a-z0-9' -]{1,40}?"
              r"(?=[.,;:!?]|\s+(?:and|but|where|when|as|while|until)\b|$))?")
_STOP_BEFORE_NOUN = {"to", "into", "in", "at", "on", "of", "from", "through", "down", "up", "out", "and", "but", "was", "is",
                     "were", "are", "had", "has", "be", "been"}


def place_phrase(text: str, noun: str) -> str:
    """The narration's own words for a place: 'the old basement with no windows' for noun 'basement' (at most 60
    characters). Falls back to the noun alone."""
    low = re.sub(r"\s+", " ", strip_tags(text or "").lower())
    m = re.search(rf"\b({_DETERMINERS}\s+)?((?:[a-z'-]+\s+){{0,3}}?){re.escape(noun)}(?:s|es)?\b({_QUALIFIER})", low)
    if not m:
        return noun
    adj = [w for w in (m.group(2) or "").split() if w]
    while adj and adj[0] in _STOP_BEFORE_NOUN:
        adj.pop(0)
    if any(w in _STOP_BEFORE_NOUN for w in adj) or not m.group(1):
        adj = []  # "the basement" stays as is; "went down basement" is not a description
    phrase = " ".join(adj + [noun]) + (m.group(3) or "")
    phrase = re.sub(r"[^a-z0-9 ,'&-]+", " ", phrase)
    return re.sub(r"\s+", " ", phrase).strip()[:60].strip()


def narration_place(text: str, templates: list[str]) -> tuple[str, str] | None:
    """(template, location) when the narration names a place this style can show, else None."""
    low = strip_tags(text or "").lower()
    for phrase in NOT_PLACES:
        low = re.sub(rf"(?<![a-z]){re.escape(phrase)}(?![a-z])", " " * len(phrase), low)
    best = None
    for w, key in all_place_nouns().items():  # longest words first: "movie theater" before "theater"
        if key not in templates:
            continue
        m = _word_re(w).search(low)
        if m and w in AMBIGUOUS and not re.search(r"\b(?:the|a|an|at|in|into|to|on|this|that|your|my|our)\s+(?:[a-z'-]+\s+)?$", low[:m.start()]):
            m = None
        if m and (best is None or m.start() < best[0] or (m.start() == best[0] and len(w) > len(best[2]))):
            if NEGATION.search(low[:m.start()]) and not re.search(r"\b(?:in|at|inside|into|to)\s+(?:\w+\s+){0,2}$", low[:m.start()]):
                continue  # "never go to the gym" still puts us at the gym; "not a movie theater" does not
            best = (m.start(), key, w)
    if best is None:
        return None
    _, key, word = best
    return key, place_phrase(text, word)


def ground_places(data: dict, script: dict, style_id: str) -> tuple[dict, list[str]]:
    """Make each scene's background match the place its narration names. A scene whose narration names no place
    keeps the model's choice. Returns (data, notes)."""
    templates = get_style(style_id).background_templates()
    seg_text = {s.get("id"): strip_tags(s.get("text", "")) for s in (script or {}).get("segments") or []}
    notes = []
    for sc in data.get("scenes") or []:
        text = " ".join(seg_text.get(sid, "") for sid in sc.get("narration_segment_ids") or [])
        hit = narration_place(text, templates)
        if not hit:
            continue
        tmpl, loc = hit
        bg = sc.setdefault("background", {})
        cur_loc = str(bg.get("location") or "").lower()
        nouns = [w for w in all_place_nouns() if _word_re(w).search(loc)] or template_nouns(tmpl)
        if bg.get("template") != tmpl or not any(_word_re(w).search(cur_loc) for w in nouns):
            notes.append(f"{sc.get('scene_id')}: place from narration -> {tmpl} ('{loc}')")
            bg["template"] = tmpl
            bg["location"] = loc
        elif len(loc) > len(cur_loc) and " " in loc:
            bg["location"] = loc  # the narration describes it better ("with no windows")
    return data, notes


# A figure who lies down stays down until a line gets them up. "lie" alone is too loose ("don't lie to them").
LYING_CUE = re.compile(r"(?<![a-z])(?:(?:lie|lies|lying|lay|laid)\s+(?:still|frozen|awake|there|down|back|in\s+bed|in\s+the\s+dark|on\s+"
                       r"(?:your|the|my|his|her|their)\s+(?:back|bed|side))|in\s+bed|asleep|under\s+the\s+(?:covers|blankets?|sheets))(?![a-z])")
UP_CUE = re.compile(r"(?<![a-z])(?:get(?:s)?\s+up|got\s+up|stand(?:s)?\s+up|stood|sit(?:s)?\s+up|sat\s+up|climb(?:s|ed)?\s+out|"
                    r"walk|run|ran|leave|left\s+the|step(?:s|ped)?\s+(?:out|into|onto|toward)|jump(?:s|ed)?\s+(?:up|out))")
MOVE_CUE = re.compile(r"(?<![a-z])(?:walk|run|ran|leave|left\s+the|go(?:es)?\s+(?:to|down|up|out|into)|went|step(?:s|ped)?\s+"
                      r"(?:out|into|onto)|follow|climb|stairs|outside|enter|head(?:s|ed)?\s+(?:to|for|down|out))")


def lying_flags(texts: list[str]) -> list[bool]:
    """For each scene's narration: is the lead lying down? Starts on a lying cue, ends on a getting-up cue."""
    out, down = [], False
    for t in texts:
        low = strip_tags(t or "").lower()
        if UP_CUE.search(low):
            down = False
        if LYING_CUE.search(low):
            down = True
        out.append(down)
    return out


def stays_put(script: dict) -> bool:
    """The story never leaves where it starts: someone lies in bed, or no line moves anyone anywhere."""
    text = " ".join(strip_tags(s.get("text", "")) for s in (script or {}).get("segments") or []).lower()
    return bool(LYING_CUE.search(text)) or not MOVE_CUE.search(text)


SHAKE_CUE = re.compile(r"\b(shudder\w*|rumbl\w*|quak\w*|thud\w*|bang\w*|slam\w*|pound\w*|knock\w*|shak(?:e|es|ing)\b(?!\s+(?:\w+\s+)?(?:head|hands?))|"
                       r"rattl\w*|explod\w*|crash\w*|boom\w*)", re.I)
IMPACT_CUE = re.compile(r"\b(smash\w*|shatter\w*|crack\w*|break(?:s|ing)?\b(?! (?:the )?(?:rule|silence|news))|crash\w*|slam\w*|bang\w*|"
                        r"explod\w*|burst\w*)", re.I)
FLICKER_CUE = re.compile(r"\b(flicker\w*|lights? (?:go|went|goes|die|died|cut) out|blackout|power (?:cut|out)|"
                         r"bulb\w*|lights? dim\w*|darkness falls)", re.I)


def atmosphere_beats(scenes: list[dict], narration: dict[str, str]) -> list[str]:
    """Survival stories said "the room shudders", "glass shatters", "the lights flicker" over a still picture (the
    judge: "minimal visual representation of room shuddering"). Give each such line its beat: a camera shake, an
    impact burst at the lead's side, a flicker of the scene's light. Never doubles a beat the storyboard has."""
    notes = []
    for sc in scenes:
        text = " ".join(narration.get(i, "") for i in sc.get("narration_segment_ids") or [])
        if not text:
            continue
        dur = float(sc.get("duration") or 4.0)
        evs = sc.setdefault("animation_events", [])
        have = {e.get("action") for e in evs}
        t = round(min(dur - 0.8, max(0.3, dur * 0.4)), 2)
        if SHAKE_CUE.search(text) and "camera_shake" not in have:
            evs.append({"id": f"{sc.get('scene_id', 's')}_shake", "action": "camera_shake", "target": "camera", "start": t,
                        "duration": 0.6, "params": {"amount": 0.7}, "intent": "rule: the narration shakes the room"})
            notes.append(f"{sc.get('scene_id')}: shake")
        if IMPACT_CUE.search(text) and not any(e.get("action") == "fx" and (e.get("params") or {}).get("kind") == "impact" for e in evs):
            lead = next((c for c in sc.get("characters", []) if c.get("visible", True)), None)
            x = float(lead.get("x", 0.5)) if lead else 0.5
            x = x + 0.2 if x < 0.5 else x - 0.2
            evs.append({"id": f"{sc.get('scene_id', 's')}_impact", "action": "fx", "target": "scene", "start": t,
                        "duration": 0.5, "params": {"kind": "impact", "x": round(x, 3), "y": 0.5, "size": 0.12},
                        "intent": "rule: something breaks"})
            notes.append(f"{sc.get('scene_id')}: impact")
        lights = [l for l in sc.get("lights", []) if l.get("ref")]
        if FLICKER_CUE.search(text) and lights and "light_flicker" not in have:
            evs.append({"id": f"{sc.get('scene_id', 's')}_flicker", "action": "light_flicker", "target": lights[0]["ref"],
                        "start": round(max(0.2, t - 0.3), 2), "duration": 1.2, "intent": "rule: the light fails"})
            notes.append(f"{sc.get('scene_id')}: flicker")
    return notes


WEATHER_CUES = (  # first match wins: the stronger weather
    ("storm", re.compile(r"\b(storm\w*|thunder\w*|lightning|tempest|hurricane|typhoon|cyclone)\b", re.I)),
    ("snow", re.compile(r"\b(snow\w*|blizzard\w*|sleet|snowflake\w*)\b", re.I)),
    ("rain", re.compile(r"\b(rain\w*|downpour|pouring|drench\w*|soaked|monsoon|umbrella)\b", re.I)),
    ("drizzle", re.compile(r"\b(drizzl\w*|showers?)\b", re.I)),
    ("fog", re.compile(r"\b(fog\w*|mist\w*|haze|hazy)\b", re.I)),
    ("wind", re.compile(r"\b(wind(?:y|s)?|gusts?|breeze|gale|leaves (?:blow|swirl|fall)\w*)\b", re.I)),
    ("sun", re.compile(r"\b(sunny|sunshine|sunlight|blazing sun|scorching|heatwave)\b", re.I)),
)


def weather_of(text: str) -> str | None:
    for kind, rx in WEATHER_CUES:
        if rx.search(text):
            return kind
    return None


def weather_beats(scenes: list[dict], narration: dict[str, str]) -> list[str]:
    """Rain, storms, snow, fog and wind the story talks about show up on screen and in the sound. The weather holds
    while the story stays in the same place, and ends when the place changes or the words name other weather.
    Night sun is moonlight; a scene that already names its weather keeps it."""
    notes, cur, place = [], None, None
    for sc in scenes:
        bg = sc.setdefault("background", {})
        here = (bg.get("template"), bg.get("location"))
        text = " ".join(narration.get(i, "") for i in sc.get("narration_segment_ids") or [])
        found = weather_of(text) if text else None
        if here != place:
            cur, place = None, here
        if found:
            cur = found
        if bg.get("weather"):
            cur = bg["weather"]
            continue
        if cur:
            kind = "moon" if cur == "sun" and bg.get("time_of_day") == "night" else cur
            bg["weather"] = kind
            notes.append(f"{sc.get('scene_id')}: {kind}")
    return notes


FEELINGS = (  # strongest first: the first feeling a sentence names is the face it gets
    ("shocked", r"shock\w*|stunned|gasp\w*|can.?t believe|jaw.?drop\w*|froze|horrif\w*"),
    ("afraid", r"scar(?:ed|y)|afraid|terrif\w*|fear\w*|panic\w*|dread\w*|creep\w*"),
    ("angry", r"angry|anger|furious|rage|mad at|annoy\w*|hate[sd]?|livid"),
    ("sad", r"sad|cr(?:y|ied|ies|ying)|tears?|lonely|grief|regret\w*|heartbr\w*|miss(?:es|ed)? (?:him|her|them|you|home)"),
    ("relieved", r"relie(?:f|ved)|phew|finally safe|safe at last|thank god"),
    ("happy", r"happ(?:y|ier|iest)|joy\w*|smil\w*|laugh\w*|excit\w*|wonderful|love[sd]?|grin\w*|delight\w*"),
    ("surprised", r"surpris\w*|wow|unexpected\w*|turns out|out of nowhere|suddenly"),
    ("worried", r"worr\w*|anxi\w*|nervous\w*|uneasy|stress\w*|uh.?oh"),
    ("embarrassed", r"embarrass\w*|awkward\w*|blush\w*|ashamed|cringe\w*"),
    ("exhausted", r"tired|exhaust\w*|sleepy|drained|worn out|yawn\w*"),
    ("determined", r"decid\w*|determin\w*|refus\w*|no matter what|focus\w*|won.?t give up|fight\w*"),
    ("smug", r"clever|outsmart\w*|knew it|told you so|trick(?:ed)?"),
    ("confused", r"confus\w*|puzzl\w*|strange|weird|doesn.?t make sense|baffl\w*"),
    ("curious", r"curious|wonder\w*|secret\w*|discover\w*|what if|mystery|interesting"),
    # parking-meter Short 2026-12-13, judge: "expression remains neutral despite losing money and facing a $40 fine".
    # Lines that name no feeling still carry one when they say what happens to the viewer's money or plans.
    ("worried", r"fined?|fines|penalt\w*|ticket(?:ed)?|lost|los(?:e|es|ing)|wast(?:e|es|ed|ing)|gone|overpa\w*|adds? up|"
                r"debt\w*|broke|late fees?|mistake\w*|trap\w*|scam\w*|drain\w*|bleed\w*"),
    ("happy", r"sav(?:e|es|ed|ing)|bargain|win(?:s|ning)?|earn\w*|profit\w*|bonus|paid off|pays off"),
)
FEELING_RX = [(k, re.compile(r"\b(?:" + rx + r")\b", re.I)) for k, rx in FEELINGS]
SENTENCE_RX = re.compile(r"[^.!?]+[.!?]*")


def feeling_of(sentence: str) -> str | None:
    for kind, rx in FEELING_RX:
        if rx.search(sentence):
            return kind
    if sentence.strip().endswith("?"):
        return "curious"
    return None


def expression_beats(scenes: list[dict], narration: dict[str, str], known: set[str]) -> list[str]:
    """The lead's face follows the words: each sentence that names a feeling turns the face to it as that sentence is
    spoken (timed by its place in the scene's text), and the face eases from one feeling to the next instead of
    holding one look for the whole scene. A scene whose storyboard already times its own expressions is left alone."""
    notes = []
    for sc in scenes:
        evs = sc.setdefault("animation_events", [])
        if any(e.get("action") == "expression" for e in evs):
            continue
        lead = next((c for c in sc.get("characters", []) if c.get("visible", True)), None)
        text = " ".join(narration.get(i, "") for i in sc.get("narration_segment_ids") or []).strip()
        if lead is None or not text:
            continue
        dur = float(sc.get("duration") or 4.0)
        cur = lead.get("expression", "neutral")
        pos, total = 0, max(1, len(text))
        for m in SENTENCE_RX.finditer(text):
            sent = m.group(0)
            start = m.start() / total * dur
            feel = feeling_of(sent)
            if feel and feel != cur and (not known or feel in known) and start < dur - 0.6:
                t = round(max(0.15, start + 0.2), 2)
                evs.append({"id": f"{sc.get('scene_id', 's')}_face{len(notes)}", "action": "expression", "target": lead["ref"],
                            "start": t, "duration": 0.45, "params": {"expression": feel}, "intent": "rule: the face follows the words"})
                notes.append(f"{sc.get('scene_id')}@{t}: {feel}")
                cur = feel
    return notes


WALL_PROPS = {"window", "clock", "calendar"}
WALL_BOARDS = {"chart", "map"}  # bottom-anchored: hung so their bottom edge sits at waist height  # centre-anchored; the mirror stands on the floor
WALL_LIFT = 0.26  # a wall prop's centre sits this far above the ground line: at head height


def cast_host(storyboard: dict, host_id: str, style_id: str) -> str | None:
    """Give the film's lead the series host's look, so every episode of a channel stars the same figure.

    The lead is the character ref seen in the most scenes (first seen wins a tie); a threat figure is never the lead.
    If another ref already wears the host's look, the two swap looks. Returns the ref that became the host, or None."""
    chars = get_style(style_id).characters()
    if host_id not in chars:
        return None
    seen: dict[str, int] = {}
    looks: dict[str, str] = {}
    for sc in storyboard.get("scenes", []):
        for c in sc.get("characters", []):
            ref, cid = c.get("ref"), c.get("character_id")
            if not ref or "threat" in str((chars.get(cid) or {}).get("role", "")):
                continue
            seen[ref] = seen.get(ref, 0) + 1
            looks.setdefault(ref, cid)
    if not seen:
        return None
    lead = max(seen, key=lambda r: seen[r])  # dicts keep insertion order: the first seen wins a tie
    old = looks[lead]
    if old == host_id:
        return lead
    for sc in storyboard.get("scenes", []):
        for c in sc.get("characters", []):
            if c.get("ref") == lead:
                c["character_id"] = host_id
            elif c.get("character_id") == host_id:
                c["character_id"] = old
    return lead


def is_void(bg: dict) -> bool:
    loc = str(bg.get("location") or "").lower()
    return bg.get("template", "blank") in ("blank", "", None) or any(w in loc for w in VOID_WORDS)


def fill_void_places(scenes: list[dict], narration: dict[str, str] | None, templates: list[str]) -> list[str]:
    """Judge 2026-12-12: "repetitive blank grey background" - the model put 9 of 15 scenes in an empty 'void' or
    'abstract' place. Every scene happens somewhere real: the place its line names, else the place the story was just
    in (an explanation happens where the people are), else the next one, else a living room."""
    narration = narration or {}
    notes = []
    real = [None if is_void(sc.get("background") or {}) else sc for sc in scenes]
    for i, sc in enumerate(scenes):
        if real[i] is not None:
            continue
        bg = sc.setdefault("background", {})
        text = " ".join(narration.get(sid, "") for sid in sc.get("narration_segment_ids") or [])
        hit = narration_place(text, templates)
        src = None
        if hit:
            tmpl, loc = hit
        else:
            src = next((real[j] for j in range(i - 1, -1, -1) if real[j] is not None), None) \
                or next((real[j] for j in range(i + 1, len(scenes)) if real[j] is not None), None)
            if src is not None:
                tmpl, loc = src["background"]["template"], src["background"].get("location") or ""
            else:
                tmpl, loc = ("room" if "room" in templates else templates[-1]), "living room"
        notes.append(f"{sc.get('scene_id')}: empty place -> {tmpl} ('{loc}')")
        bg["template"], bg["location"] = tmpl, loc
        if src is not None and src.get("background", {}).get("time_of_day") and not hit:
            bg["time_of_day"] = src["background"]["time_of_day"]  # same place, same hour: one painting, no jump in light
        real[i] = sc
    return notes


# Nouns that name the thing itself (not loose hints like "day" or "why"): when the line names one, the picture shows it.
NAMED_PROPS = {
    "balloon": "balloon", "seesaw": "seesaw", "see-saw": "seesaw", "ball": "ball", "football": "ball", "basketball": "ball",
    "gift": "gift", "dumbbell": "dumbbell", "weights": "dumbbell", "trophy": "trophy", "medal": "trophy",
    "microphone": "microphone", "mic": "microphone", "popcorn": "popcorn", "ticket": "ticket", "ladder": "ladder",
    "plant": "plant", "houseplant": "plant", "envelope": "envelope", "letter": "envelope", "pen": "pen", "pencil": "pen",
    "camera": "camera", "headphones": "headphones", "earbuds": "headphones", "briefcase": "briefcase", "bicycle": "bicycle",
    "bike": "bicycle", "swing set": "swing_set", "swingset": "swing_set", "swings": "swing_set", "apple": "apple", "pizza": "pizza", "guitar": "guitar", "building blocks": "bricks", "toy blocks": "bricks",
    "resume": "document", "r\u00e9sum\u00e9": "document", "cv": "document", "contract": "document", "document": "document",
    "report": "document", "paperwork": "document", "campfire": "campfire", "bonfire": "campfire", "alarm": "alarm_clock",
    "alarm clock": "alarm_clock", "shopping bag": "shopping_bag", "suitcase": "suitcase", "luggage": "suitcase",
    "toolbox": "toolbox", "hammer": "hammer", "wrench": "wrench", "spanner": "wrench", "cake": "cake", "presentation": "presentation_board", "whiteboard": "presentation_board",
    "slides": "presentation_board", "dog": "dog", "puppy": "dog", "cat": "cat", "kitten": "cat",
    "gym": "dumbbell", "workout": "dumbbell", "movie": "popcorn", "cinema": "popcorn", "soda": "cup",
    "phone": "phone", "smartphone": "phone", "laptop": "laptop", "computer": "laptop", "textbook": "book", "notebook": "book",
    "coffee": "cup", "mug": "cup", "cup": "cup", "tea": "cup", "clock": "clock", "wallet": "wallet", "credit card": "credit_card",
    "cash": "cash", "coin": "coin", "piggy bank": "piggy_bank", "receipt": "receipt", "shopping cart": "shopping_cart",
    "calculator": "calculator", "calendar": "calendar", "battery": "battery", "map": "map", "backpack": "backpack",
    "candle": "candle", "tv": "tv", "television": "tv", "umbrella": "umbrella", "car": "car",
    "lamp": "lamp", "flashlight": "flashlight", "mirror": "mirror", "bottle": "bottle", "scissors": "scissors",
    "parking meter": "parking_meter", "washing machine": "washing_machine", "washer": "washing_machine",
    "dryer": "washing_machine", "tumble dryer": "washing_machine", "laundry machine": "washing_machine",
    "globe": "globe", "rocket": "rocket", "hourglass": "hourglass", "chart": "chart", "graph": "chart", "radio": "radio",
}
# a hand at the chin or in the air would push a held thing over the face (frames 2026-12-12: popcorn over a "think" face)
HOLD_POSES = {"stand", "idle", "hold", "talk", "lean_in", "freeze", "cautious", "walk", "sit", "reach"}
NAMED_HELD_SCALE = 1.15     # real size in the hand: a popcorn bucket at 1.25 hid the head in a close-up
NAMED_FLOOR_SCALE = 1.2


def _hands_free(c: dict) -> bool:
    return (c.get("pose") or "stand") in HOLD_POSES


FLOOR_MOVES = {"pick_up", "kick", "push", "pull", "throw", "drop", "give", "walk_to", "run_to", "sit", "reach"}
PROP_LOOKS = {"prop_state", "prop_reveal", "prop_hide", "prop_shake", "glow", "fx"}  # change a prop's look, not where it is


def hand_loose_props(scenes: list[dict]) -> list[str]:
    """Frames 2026-12-12: a ticket the size of a doormat lay on the floor at the frame edge. A hand-sized thing that
    nobody picks up goes in the lead's free hand; when the hands are busy it keeps real size where it is."""
    notes = []
    for sc in scenes:
        props = sc.get("props", []) or []
        cast = [c for c in sc.get("characters", []) or [] if c.get("visible", True)]
        lead = cast[0] if cast else None
        evs = sc.get("animation_events", []) or []
        # parking-meter Short 2026-12-13: "hold the calculator" left it on the pavement because a light-up event also
        # named it. Only a move that needs it on the floor (a pick-up, a kick, a throw) keeps it there.
        touched = {str(e.get("target") or "") for e in evs if e.get("action") not in PROP_LOOKS} | \
                  {str((e.get("params") or {}).get(k) or "") for e in evs if e.get("action") in FLOOR_MOVES
                   for k in ("prop", "at", "object", "target_ref")}
        wanted = {str((e.get("params") or {}).get("target_ref") or "") for e in evs if e.get("action") in ("hold", "show")}
        for q in props:
            pd = PROPS.get(q.get("prop_id"))
            if pd is None or not pd.handheld or q.get("held_by") or q.get("y") is not None or q.get("ref") in touched \
                    or q.get("layer", "main") != "main" or max(pd.size) > 32:
                continue
            held = {str(p.get("held_by") or "").split(".")[0] for p in props if p.get("held_by")}
            if lead is not None and lead.get("ref") not in held and (_hands_free(lead) or q.get("ref") in wanted):
                q["held_by"], q["x"] = f"{lead['ref']}.f", float(lead.get("x", 0.5))
                q["scale"] = min(float(q.get("scale", 1.0) or 1.0), NAMED_HELD_SCALE)
                if lead.get("pose") in ("stand", "idle") or not _hands_free(lead):
                    lead["pose"] = "hold"
                for e in evs:  # pointing at the thing in your own hand swings it away: look at it instead
                    if e.get("target") == lead.get("ref") and e.get("action") == "point" \
                            and (e.get("params") or {}).get("target_ref") == q.get("ref"):
                        e["action"], e["params"] = "look", {"target_ref": q.get("ref")}
                notes.append(f"{sc.get('scene_id')}: {q['prop_id']} on the floor -> in {lead['ref']}'s hand")
            else:
                q["scale"] = min(float(q.get("scale", 1.0) or 1.0), 0.8)  # a hand-sized thing on the floor stays hand-sized
                q["x"] = min(0.85, max(0.15, float(q.get("x", 0.5))))
    return notes


EVERYDAY_CAST = ["rowan", "mara", "pip", "eli", "theo", "juno", "ada", "kit"]
THREAT_CAST = {"stranger", "b4_stranger"}


def no_clones(scenes: list[dict], tense: bool) -> list[str]:
    """Live frames 2026-12-12: an audience drawn as two identical men in black hats and long coats. The same person
    never stands twice in one picture, and the threat figure only plays a threat: in a light story the other
    people are everyday people."""
    notes = []
    for sc in scenes:
        cast = sc.get("characters", []) or []
        used = {str(c.get("character_id")) for c in cast}
        seen = set()
        for c in cast:
            cid = str(c.get("character_id"))
            if cid in seen or (cid in THREAT_CAST and not tense):
                spare = next((k for k in EVERYDAY_CAST if k not in used and k not in seen), None)
                if spare is None:
                    continue
                notes.append(f"{sc.get('scene_id')}: {c.get('ref')} {cid} -> {spare}")
                c["character_id"] = spare
                used.add(spare)
                cid = spare
            seen.add(cid)
    return notes


def people_in_every_scene(scenes: list[dict], tense: bool) -> list[str]:
    """Live frames 2026-12-12: the last three scenes were an empty hallway with a heart on the floor while the
    narrator kept talking. Someone is always in the picture; a thriller may hold one empty beat after a scene with
    people, never two in a row."""
    notes = []
    last = None
    leads = [next((c.get("character_id") for c in sc.get("characters", []) or [] if c.get("visible", True)), None) for sc in scenes]
    leads = [x for x in leads if x and x not in THREAT_CAST]
    star = max(set(leads), key=leads.count) if leads else None  # the story's lead takes the empty pictures
    for i, sc in enumerate(scenes):
        cast = [c for c in sc.get("characters", []) or [] if c.get("visible", True)]
        if cast:
            last = cast[0]
            continue
        prev_had = i > 0 and any(c.get("visible", True) for c in scenes[i - 1].get("characters", []) or [])
        if tense and prev_had:
            continue
        cid = star or (last or {}).get("character_id") or EVERYDAY_CAST[0]
        sc.setdefault("characters", []).append({"ref": "host", "character_id": cid, "x": 0.4, "facing": "right",
                                                 "pose": "talk", "expression": "neutral", "visible": True})
        notes.append(f"{sc.get('scene_id')}: empty picture -> {cid} talks")
    return notes


NAMED_PROPS_MAX = 2         # added per scene: the things the line names, not a shop window
# A place or a vehicle the line names is the setting, not an object: "the house" drew a toy house icon beside the
# bed in every scene of a backyard story (2026-12-12).
ON_A_STRING = {"balloon"}  # tall, but held at the end of its string
SIT_LIKE = {"sit", "sitting", "lying"}
NAMED_SKIP = {"house", "building", "car", "bus", "truck", "tree", "bridge", "boat", "train", "plane", "rocket", "swing_set"}
SCENE_PROPS_MAX = 4


def named_props(text: str) -> list[str]:
    """Prop ids for the things a line names outright, in the order it names them, skipping negated ones."""
    low = text.lower()
    found = []
    for word, pid in NAMED_PROPS.items():
        if pid not in PROPS:
            continue
        for m in _word_re(word).finditer(low):
            if NEGATION.search(low[:m.start()]):
                continue
            found.append((m.start(), pid))
            break
    out = []
    for _, pid in sorted(found):
        if pid not in out:
            out.append(pid)
    return out


REPEAT_PROP_MAX = 3  # scenes one loose prop may appear in when the lines don't name it
# Things that only make sense when the story is about them. Farm-silo Short 2026-12-12: the model drew the "massive
# aluminum cylinder" (a grain silo) as a rocket, and an echo across the grass as a camera; the judge called both out.
ONLY_WHEN_NAMED = {"rocket", "globe", "camera", "battery", "popcorn", "dumbbell", "trophy", "piggy_bank", "hourglass"}


def _named_in_plan(pid: str, sc: dict) -> bool:
    plan = " ".join(str(sc.get(k) or "") for k in ("summary", "main_action")).lower()
    return pid in named_props(plan) or pid.replace("_", " ") in plan


_GARMENT = re.compile(r"\b(raincoat|trench|overcoat|parka|coat|cloak|poncho|jacket|windbreaker|bomber|hoodie|sweatshirt|"
                      r"suit|blazer|tuxedo|sweater|jumper|cardigan|uniform|scrubs|overalls|pajamas|pyjamas|pjs|"
                      r"nightgown|nightshirt|robe|bathrobe|flannel|t-shirt|tshirt|shirt|blouse|dress|jeans|shorts|"
                      r"skirt|hat|fedora|beanie|cap|scarf|glasses)\b", re.I)


def own_outfits(scenes: list[dict], narration: dict[str, str] | None) -> list[str]:
    """Farm-silo Short 2026-12-13: the lines put the neighbour in plaid pajamas and the model gave the same pajamas to
    the narrator too, so two people wore one outfit. An outfit shared by several people stays only on those whose own
    scenes (plan or spoken line) name the garment; with nobody named, it stays on whoever wore it first."""
    narration = narration or {}
    by_wear: dict[str, list[str]] = {}
    text: dict[str, str] = {}
    for sc in scenes:
        said = " ".join([str(sc.get("summary") or ""), str(sc.get("main_action") or "")]
                        + [str(narration.get(i) or "") for i in sc.get("narration_segment_ids") or []]).lower()
        for c in sc.get("characters", []) or []:
            cid, w = str(c.get("character_id") or ""), str(c.get("wears") or "").strip().lower()
            text[cid] = text.get(cid, "") + " " + said
            if w and cid not in by_wear.setdefault(w, []):
                by_wear[w].append(cid)
    fixes = []
    for w, cids in by_wear.items():
        if len(cids) < 2:
            continue
        garments = {g.lower() for g in _GARMENT.findall(w)}
        named = [c for c in cids if any(re.search(rf"\b{re.escape(g)}\b", text.get(c, "")) for g in garments)]
        keep = set(named or cids[:1])
        for sc in scenes:
            for c in sc.get("characters", []) or []:
                if str(c.get("wears") or "").strip().lower() == w and str(c.get("character_id") or "") not in keep:
                    c["wears"] = ""
        fixes += [f"{c}: not in {w}" for c in cids if c not in keep]
    return fixes


def cap_repeated_props(scenes: list[dict], narration: dict[str, str] | None) -> list[str]:
    """Parking-meter Short 2026-12-13: the model put the same warning sign in 7 of 14 scenes, a calculator in 3 more.
    A thing the line doesn't name, lying in the picture rather than held, shows in a few scenes, not in every one."""
    narration = narration or {}
    seen: dict[str, int] = {}
    notes = []
    for sc in scenes:
        text = " ".join(narration.get(sid, "") for sid in sc.get("narration_segment_ids") or [])
        named = set(named_props(text)) if text else set()
        keep = []
        for q in sc.get("props", []) or []:
            pid = str(q.get("prop_id") or "")
            ours = pid not in SHORTS_PROP_FIXTURES and pid not in named \
                and not str(q.get("ref", "")).startswith(("named_", "drive_", "seat_"))
            loose = ours and not q.get("held_by")
            # held or not: an echo is no reason to hand someone a camera (farm-silo Short, scene 6)
            if ours and pid in ONLY_WHEN_NAMED and not _named_in_plan(pid, sc):
                notes.append(f"{sc.get('scene_id')}: {pid} left out (nothing in the scene is one)")
                continue
            if loose:
                seen[pid] = seen.get(pid, 0) + 1
                if seen[pid] > REPEAT_PROP_MAX:
                    notes.append(f"{sc.get('scene_id')}: {pid} left out (already in {REPEAT_PROP_MAX} scenes)")
                    continue
            keep.append(q)
        if len(keep) != len(sc.get("props", []) or []):
            gone = {q.get("ref") for q in sc.get("props", []) or []} - {q.get("ref") for q in keep}
            sc["props"] = keep
            sc["animation_events"] = [e for e in sc.get("animation_events", []) or [] if e.get("target") not in gone]
    return notes


FLOOR_OK = {"ball", "backpack", "suitcase", "briefcase", "shopping_bag", "toolbox", "dumbbell", "gift", "box", "guitar"}


# Small things with no grip that the storyboard model stood on the floor (2026-12-13 parking meter Short: a stack of
# bills on the pavement, a price tag half sunk into an office floor). A tag floats beside the person like a label;
# the rest stays out of the picture unless the line names it.
FLOAT_LABELS = {"price_tag"}
NO_FLOOR_SMALL = {"cash", "battery", "hourglass", "lock", "headphones", "candle", "calendar"}
FLOAT_LABEL_LIFT = 0.3


# Tip Short 2026-12-13: cash that was picked up and "placed on the bill folder" landed on the restaurant floor, because
# a move with no height puts a prop on the ground. A small thing that is moved, picked up or shown, but never lifted
# onto something, ends in the hand of whoever picks it up (or any free hand), with no trip to the floor.
_PROP_MOVES = {"prop_move", "prop_fall", "pick_up", "reach", "drop", "throw", "kick", "push", "pull"}


def _lifted(ref, evs: list[dict]) -> bool:
    return any(e.get("action") == "prop_move" and e.get("target") == ref and (e.get("params") or {}).get("y") is not None
               for e in evs)


def _moves_prop(e: dict, ref) -> bool:
    if e.get("action") not in _PROP_MOVES:
        return False
    p = e.get("params") or {}
    return e.get("target") == ref or any(p.get(k) == ref for k in ("prop_ref", "prop", "object", "target_ref", "at"))


HELD_SMALL_U = 14.0      # a bill, a battery or a lock in a hand is about a hand's length (rig units), not chest-wide
NOT_HANDED = {"candle"}   # nobody carries a lit candle around a restaurant: it is someone's only if they pick it up


def _small_prop_holder(q: dict, sc: dict, props: list[dict], any_hand: bool = True) -> str | None:
    ref = q.get("ref")
    cast = [c for c in sc.get("characters", []) or [] if c.get("visible", True) and not c.get("in_vehicle")]
    taken = {str(p.get("held_by") or "") for p in props if p.get("held_by") and p is not q}
    picker = next((e.get("target") for e in sc.get("animation_events", []) or []
                   if e.get("action") in ("pick_up", "reach") and _moves_prop(e, ref)), None)
    order = [c for c in cast if c.get("ref") == picker]
    if any_hand:
        order += [c for c in cast if c.get("ref") != picker and _hands_free(c)]
    for c in order:
        for limb in ("f", "b"):
            if f"{c['ref']}.{limb}" not in taken:
                return f"{c['ref']}.{limb}"
    return None


def no_litter(scenes: list[dict], ground_y: float | None = None) -> list[str]:
    """Parking-meter Short 2026-12-13: coffee cups, a pizza slice, a ticket and a calculator lay about on pavements and
    office floors. A hand-sized thing belongs in a hand: when no hand is free it stays out of the picture, unless it is
    something people do put on the floor (a bag, a box) or someone is about to pick it up."""
    notes = []
    for sc in scenes:
        props = sc.get("props", []) or []
        evs = sc.get("animation_events", []) or []
        # a reach alone doesn't move a thing (Tip Short: a seated woman "reached for the menu" lying on the floor)
        moved = {str(e.get("target") or "") for e in evs if e.get("action") not in PROP_LOOKS} | \
                {str((e.get("params") or {}).get(k) or "") for e in evs if e.get("action") in FLOOR_MOVES - {"reach"}
                 for k in ("prop", "at", "object", "target_ref")}
        cast = [c for c in sc.get("characters", []) or [] if c.get("visible", True) and not c.get("in_vehicle")]
        gone = set()
        for q in props:
            pd = PROPS.get(q.get("prop_id"))
            if pd is not None and not pd.handheld and q.get("y") is None and not q.get("held_by") \
                    and q.get("layer", "main") == "main" and not str(q.get("ref", "")).startswith("named_"):
                if q.get("prop_id") in FLOAT_LABELS and ground_y is not None:
                    q["y"] = round(ground_y - FLOAT_LABEL_LIFT, 3)
                elif q.get("prop_id") in NO_FLOOR_SMALL and not _lifted(q.get("ref"), evs):
                    holder = _small_prop_holder(q, sc, props, any_hand=q.get("prop_id") not in NOT_HANDED)
                    if holder is None:
                        gone.add(q.get("ref"))
                        notes.append(f"{sc.get('scene_id')}: {q['prop_id']} left off the floor")
                    else:
                        ref = q.get("ref")
                        q.update(held_by=holder, x=next((float(c.get("x", 0.5)) for c in cast
                                                         if c.get("ref") == holder.split(".")[0]), q.get("x", 0.5)),
                                 scale=round(min(float(q.get("scale", 1.0) or 1.0), NAMED_HELD_SCALE,
                                                 HELD_SMALL_U / max(pd.size)), 3))
                        sc["animation_events"] = evs = [e for e in evs if not _moves_prop(e, ref)]
                        notes.append(f"{sc.get('scene_id')}: {q['prop_id']} into {holder}")
                continue
            if pd is None or not pd.handheld or max(pd.size) > 32 or q.get("held_by") or q.get("y") is not None \
                    or q.get("layer", "main") != "main" or q.get("prop_id") in FLOOR_OK or q.get("ref") in moved:
                continue
            if str(q.get("ref", "")).startswith("named_"):
                continue  # the line names it: it is shown even when no hand is free (show_named_props placed it)
            busy = {str(p.get("held_by") or "").split(".")[0] for p in props if p.get("held_by")}
            free = next((c for c in cast if c.get("ref") not in busy and _hands_free(c)), None)
            if free is not None:
                q.update(held_by=f"{free['ref']}.f", x=float(free.get("x", 0.5)),
                         scale=min(float(q.get("scale", 1.0) or 1.0), NAMED_HELD_SCALE))
                sc["animation_events"] = evs = [e for e in evs if not (e.get("action") == "reach" and _moves_prop(e, q.get("ref")))]
                if free.get("pose") in ("stand", "idle"):
                    free["pose"] = "hold"
                notes.append(f"{sc.get('scene_id')}: {q['prop_id']} into {free['ref']}'s hand")
            else:
                gone.add(q.get("ref"))
                notes.append(f"{sc.get('scene_id')}: {q['prop_id']} left off the floor (no free hand)")
        if gone:
            sc["props"] = [q for q in props if q.get("ref") not in gone]
            sc["animation_events"] = [e for e in evs if e.get("target") not in gone and not
                                      (e.get("action") == "point" and (e.get("params") or {}).get("target_ref") in gone)
                                      and not any(_moves_prop(e, r) for r in gone)]
    return notes


# Long hand tools stand on end only in a hand. On the ground they lie down, the way a dropped one lands (prop_fall
# settles at 80 degrees): the Swing Set Short stood a hammer upright by her foot (2026-12-13).
LIE_FLAT = {"hammer", "wrench", "pen", "flashlight", "umbrella", "scissors", "key"}
FLAT_ROTATION = 80.0


def lay_tools_down(scenes: list[dict]) -> int:
    n = 0
    for sc in scenes:
        # one picked up is held upright: it keeps its rotation
        taken = {str(v) for e in sc.get("animation_events", []) or [] if e.get("action") in ("pick_up", "hold", "give")
                 for v in [e.get("target"), *(e.get("params") or {}).values()] if isinstance(v, str)}
        for q in sc.get("props", []) or []:
            if q.get("prop_id") in LIE_FLAT and not q.get("held_by") and q.get("layer", "main") == "main" \
                    and q.get("ref") not in taken and not float(q.get("rotation") or 0.0):
                q["rotation"] = FLAT_ROTATION
                n += 1
    return n


# Things the storyboard model draws with the nearest prop it knows; when the line names the real thing, the stand-in
# becomes it, keeping its place and its events (2026-12-13: a parking meter drawn as a red warning sign).
STAND_INS = {"parking_meter": {"sign"}, "washing_machine": {"box"}, "wrench": {"hammer"}}
# A tool the story names once is the tool in every scene: the Swing Set Short said "wrench" in one line and the
# model drew a hammer in the scenes around it (2026-12-13).
STORY_WIDE_STAND_INS = {"wrench"}
PARKING = re.compile(r"\b(park|parked|parking)\b", re.I)
METER = re.compile(r"\bmeters?\b", re.I)


# Props whose drawing means one particular thing, used by the storyboard model for something else: when the lines
# don't say that thing, the prop becomes the everyday one (laundry token Short 2026-12-13: "the receipt printer
# humming nearby" drew the money-printing press on the laundromat floor).
MISREAD = {"printer": (re.compile(r"\b(money printer|print(?:ing|s|ed)? (?:more |extra )?money)\b", re.I), "receipt")}


def fix_misread_props(scene: dict, text: str) -> None:
    for q in scene.get("props", []) or []:
        rule = MISREAD.get(q.get("prop_id"))
        if rule and not rule[0].search(text or "") and rule[1] in PROPS:
            q["prop_id"] = rule[1]
            q.pop("state", None)
            if PROPS[rule[1]].handheld:
                q["y"] = None
            if any(o.get("prop_id") == rule[1] and o is not q for o in scene.get("props", []) or []):
                q["visible"] = False  # the real one is already there


def swap_stand_ins(scene: dict, said: set[str]) -> None:
    for real, stand_ins in STAND_INS.items():
        if real not in said or real not in PROPS or any(q.get("prop_id") == real for q in scene.get("props", []) or []):
            continue
        q = next((q for q in scene.get("props", []) or [] if q.get("prop_id") in stand_ins and q.get("prop_id") not in said), None)
        if q is None:
            continue
        q["prop_id"] = real
        q.pop("state", None)
        for e in scene.get("animation_events", []) or []:
            if e.get("target") == q.get("ref") and e.get("action") == "prop_state":
                st = (e.get("params") or {}).get("state") or {}
                paid = "paid" in str(st.get("label", "")).lower() or bool(st.get("glow"))
                e["params"] = {"state": {"paid": 1 if paid else 0}}


def show_named_props(scenes: list[dict], narration: dict[str, str] | None, ground_y: float) -> list[str]:
    """Judge 2026-12-12: "the visuals fail to show the seesaw and the balloons", "the coffee stain on the résumé".
    A thing the line names is in the picture: in the lead's free hand when it is hand-sized, else on the floor clear
    of the people."""
    narration = narration or {}
    notes = []
    parks = any(PARKING.search(t or "") for t in narration.values())  # "feed the meter" in a story about parking
    story_said = {pid for t in narration.values() for pid in named_props(t or "")} & STORY_WIDE_STAND_INS
    for sc in scenes:
        text = " ".join(narration.get(sid, "") for sid in sc.get("narration_segment_ids") or [])
        if not text:
            continue
        props = sc.setdefault("props", [])
        names = named_props(text)
        if parks and METER.search(text) and "parking_meter" not in names:
            names = ["parking_meter"] + names
        fix_misread_props(sc, text)
        swap_stand_ins(sc, set(names) | story_said)
        have = {q.get("prop_id") for q in props}
        want = [pid for pid in names if pid not in have and pid not in NAMED_SKIP][:NAMED_PROPS_MAX]
        cast = [c for c in sc.get("characters", []) or [] if c.get("visible", True)]
        lead = cast[0] if cast else None
        said = set(names)
        for pid in want:
            if len(props) >= SCENE_PROPS_MAX:
                break
            pd = PROPS[pid]
            ref = f"named_{pid}"
            small = max(pd.size) <= 32 or pid in ON_A_STRING
            if pd.handheld and small and lead is not None:
                # Inflation Short 2026-12-13: the line was about a balloon, she held a tiny ball the model chose and
                # the balloon stood on the pavement. The thing the line names takes the hand from one it doesn't.
                for other in [q for q in props if str(q.get("held_by") or "").split(".")[0] == lead.get("ref")
                              and q.get("prop_id") not in said and not q.get("ref", "").startswith("named_")]:
                    props.remove(other)
                    sc["animation_events"] = [e for e in sc.get("animation_events", []) or [] if e.get("target") != other.get("ref")]
                    notes.append(f"{sc.get('scene_id')}: {other.get('prop_id')} out of the hand for the named {pid}")
            held = {str(q.get("held_by") or "").split(".")[0] for q in props if q.get("held_by")}
            q = {"ref": ref, "prop_id": pid, "visible": True, "layer": "main"}
            if pd.handheld and lead is not None and lead.get("ref") not in held and _hands_free(lead) and small:
                q.update(x=float(lead.get("x", 0.5)), held_by=f"{lead['ref']}.f", scale=min(NAMED_HELD_SCALE, explainer_scale(pid, held=True)))
                if lead.get("pose") in ("stand", "idle") or (pid in ON_A_STRING and lead.get("pose") not in SIT_LIKE):
                    lead["pose"] = "hold"  # a balloon held at the side floats over the face; the arm out keeps it clear
            else:
                # beside the person who speaks of it, inside the frame a close-up keeps, clear of the others
                taken = [float(c.get("x", 0.5)) for c in cast] + [float(p.get("x", 0.5)) for p in props if not p.get("held_by")]
                lx = float(lead.get("x", 0.5)) if lead is not None else 0.5
                facing = -1 if lead is not None and lead.get("facing") == "left" else 1
                spots = [lx + facing * d for d in (0.16, 0.24)] + [lx - facing * d for d in (0.16, 0.24)] + [0.5, 0.3, 0.7]
                spots = [min(0.82, max(0.18, v)) for v in spots]
                x = next((v for v in spots if all(abs(v - t) >= 0.1 for t in taken)),
                         max(spots, key=lambda v: min([abs(v - t) for t in taken] or [1.0])))
                q.update(x=round(x, 3), scale=0.8 if pd.handheld else min(NAMED_FLOOR_SCALE, explainer_scale(pid)))
                if pd.anchor == "center":
                    q["y"] = round(ground_y - 0.08, 3)
            if pid == "document" and re.search(r"\b(?:coffee|stain|spill)", text.lower()):
                q["state"] = {"stain": 1}
            props.append(q)
            notes.append(f"{sc.get('scene_id')}: line names {pid}; shown")
    return notes


LANDMARKS = {"swing_set"}  # big things a place is known by: drawn behind the people wherever the place or line names them
LEANING = re.compile(r"\b(lean\w*|crooked|tilt\w*|unsafe|wobbl\w*|sag\w*)\b", re.I)
RUSTY = re.compile(r"\b(rust\w*|old|worn|peel\w*|corrod\w*)\b", re.I)


def place_landmarks(scenes: list[dict], narration: dict[str, str] | None, ground_y: float) -> list[str]:
    """Swing Set Short 2026-12-13: the story was about a rusty swing set and none was drawn in any scene. A landmark
    the place or the line names stands behind the people in every scene there, on the side away from the lead,
    rusty and leaning when the words say so; the state the words gave it carries through the place's scenes."""
    narration = narration or {}
    notes, state = [], {}
    for sc in scenes:
        bg = sc.get("background") or {}
        loc = str(bg.get("location") or "")
        text = " ".join(narration.get(sid, "") for sid in sc.get("narration_segment_ids") or [])
        here = [pid for pid in named_props(loc + " . " + text) if pid in LANDMARKS and pid in PROPS]
        here += [pid for pid in state if state[pid]["loc"] == loc and loc and pid not in here]
        props = sc.setdefault("props", [])
        for pid in here:
            st = state.setdefault(pid, {"loc": loc, "lean": 0.0, "rust": 0})
            st["loc"] = loc or st["loc"]
            if RUSTY.search(text) or RUSTY.search(loc):
                st["rust"] = 1
            if LEANING.search(text):
                st["lean"] = 0.6
            if any(q.get("prop_id") == pid for q in props):
                continue
            cast = [c for c in sc.get("characters", []) or [] if c.get("visible", True)]
            lx = float(cast[0].get("x", 0.5)) if cast else 0.5
            props.append({"ref": f"land_{pid}", "prop_id": pid, "x": 0.78 if lx < 0.5 else 0.22, "y": round(ground_y - 0.06, 3),
                          "scale": 0.75, "layer": "background", "visible": True,
                          "state": {"swing": 0.35, "lean": st["lean"], "rust": st["rust"]}})
            notes.append(f"{sc.get('scene_id')}: {pid} stands at {loc or 'this place'}")
    return notes


PROP_SCALE_MAX = 1.3        # props are drawn at their real size next to the cast; a model's 2.0-2.5 drew a clock as
PROP_SCALE_CAPS = {"clock": 1.15, "window": 1.25, "calendar": 1.1, "eye": 1.0, "tv": 1.2, "chart": 1.3}  # tall as a person
# In a hand: "Why Free Water Costs $20" (2026-12-13) drew a payment card the size of a torso at scale 1.0.
HELD_SCALE_CAPS = {"credit_card": 0.55}


def cap_prop_sizes(scenes: list[dict]) -> int:
    """Judge 2026-12-12: "a giant clock", eyes the size of a head, a bar chart filling the sky. Props keep their real
    size; the camera's close-up makes one large when it matters."""
    n = 0
    for sc in scenes:
        for q in sc.get("props", []) or []:
            cap = PROP_SCALE_CAPS.get(q.get("prop_id"), PROP_SCALE_MAX)
            if q.get("held_by"):
                cap = min(cap, HELD_SCALE_CAPS.get(q.get("prop_id"), cap))
            try:
                k = float(q.get("scale", 1.0) or 1.0)
            except (TypeError, ValueError):
                k = 1.0
            if k > cap:
                q["scale"] = cap
                n += 1
    return n


def hang_wall_props(scenes: list[dict], ground_y: float) -> int:
    """A window or a clock with no height was drawn standing on the floor like a cabinet (frames 2026-12-12).
    Hang it on the wall. Returns how many were moved."""
    n = 0
    for sc in scenes:
        for q in sc.get("props", []) or []:
            if q.get("prop_id") in WALL_PROPS and q.get("y") is None and not q.get("held_by"):
                q["y"] = round(ground_y - WALL_LIFT * float(q.get("scale", 1.0) or 1.0), 3)
                n += 1
            elif q.get("prop_id") in WALL_PROPS and not q.get("held_by"):
                # "Why Free Water Costs $20": a wall clock given y 0.44 hung in mid-air between two faces, in front of
                # them. It goes on the wall, no lower than a wall prop is hung, behind the people.
                hung = round(ground_y - WALL_LIFT * float(q.get("scale", 1.0) or 1.0), 3)
                if float(q["y"]) > hung or q.get("layer", "main") == "main":
                    q["y"] = min(float(q["y"]), hung)
                    q["layer"] = "background"
                    n += 1
            elif q.get("prop_id") in WALL_BOARDS and not q.get("held_by") and \
                    (q.get("y") is None or float(q["y"]) > ground_y - 0.05):
                # a chart lying on the floor read as clutter: it hangs on the wall like a poster, behind the people
                q["y"] = round(ground_y - WALL_LIFT * 0.55 * float(q.get("scale", 1.0) or 1.0), 3)
                q["layer"] = "background"
                n += 1
    return n


# A person driving is drawn in the seat of a side-on car, not standing on the road (Ohio highway Short 2026-12-12:
# the story was a night drive and she stood on the asphalt). Only plain words for someone at the wheel count: "drive
# sales" or "what drives you" are not a car.
DRIVING = re.compile(
    r"\b(?:(?:driv(?:e|es|ing|en)|drove)\b(?:\W+\w+){0,3}?\W+(?:home|work|road|highway|freeway|motorway|street|car|truck|"
    r"van|city|town|miles|hours|night|lane|traffic|through|across|past|along|around|dark|rain|storm)\b|"
    r"behind the wheel|steering wheel|road trip|car ride|pulled over|on the (?:highway|freeway|motorway)|"
    r"in (?:my|his|her|their|our|the|a) (?:car|truck|van)\b)", re.I)
DRIVE_PLACES = {"road", "street", "city", "parking", "field", "forest", "beach", "alley"}
CAR_SCALE = {"short": 0.74, "long": 0.95}
ROAD_DROP = 0.08
# 2026-12-13, the same Ohio Short read again: only the one line that said "driving through" got the car; the other 15
# scenes ("foot heavy on the gas pedal", "the car rolls through the shadows", "the passenger side glass") showed the
# driver sitting on a kitchen chair in the middle of the road. In a story about a drive, a scene on the road whose line
# or planned action is about the car, or whose lead sits, is in the car too, unless the line has them get out.
CAR_WORDS = re.compile(
    r"\b(?:steering wheel|wheel|windshield|windscreen|dashboard|gas pedal|accelerator|brakes?|headlights?|high beams|"
    r"tail ?lights|tires|tyres|bumper|passenger (?:side|seat|door|window)|driver'?s? (?:side|seat|door|window)|"
    r"rear-?view|side mirror|ignition|engine|seat ?belt|cabin|car|truck|van|steer(?:s|ed|ing)?|speed(?:ometer)?|"
    r"mile marker|lane)\b", re.I)
OUT_OF_CAR = re.compile(r"\b(?:get|gets|got|getting|step|steps|stepped|climb|climbs|climbed|jump|jumps|jumped) "
                        r"(?:out|outside)\b|\bon foot\b|\bwalk(?:s|ed|ing)? (?:away|back|over|toward|towards|to)\b|"
                        r"\b(?:bus|bench|train|subway|tram|bicycle|bike)\b", re.I)
ROADSIDE = {"sign", "streetlight", "tree", "mailbox", "hydrant", "cone", "phone_booth"}
CAR_FURNITURE = {"chair", "stool", "bench", "sofa", "couch", "bed", "table", "desk"}
CAR_STILL = {"walk_to", "run_to", "enter", "exit", "jump", "fall", "sit", "stand", "crouch", "step_back", "pick_up",
             "drop", "give", "push", "pull", "embrace", "dance", "hide"}


def seat_drivers(scenes: list[dict], narration: dict[str, str] | None, fmt: str, ground_y: float | None = None) -> list[str]:
    narration = narration or {}
    notes = []
    parks = any(PARKING.search(t or "") for t in narration.values())  # "feed the meter" in a story about parking
    story = " ".join(str(t or "") for t in narration.values())
    story_drives = bool(DRIVING.search(story))
    for sc in scenes:
        text = " ".join(narration.get(sid, "") for sid in sc.get("narration_segment_ids") or [])
        plan = " ".join(str(sc.get(k) or "") for k in ("main_action", "summary"))
        bg = sc.get("background") or {}
        if bg.get("template") not in DRIVE_PLACES:
            continue
        cast = [c for c in sc.get("characters", []) or [] if c.get("visible", True)]
        if not cast:
            continue
        seated = cast[0].get("pose") in ("sit", "drive")
        if not DRIVING.search(text) and not (story_drives and not OUT_OF_CAR.search(text)
                                             and (CAR_WORDS.search(text) or CAR_WORDS.search(plan) or seated)):
            continue
        s = CAR_SCALE.get(fmt, 0.8)
        lead = cast[0]
        flip = lead.get("facing") == "left"
        riders = cast[:2]
        for k, c in enumerate(riders):
            c.update(in_vehicle="drive_car" if k == 0 else "drive_car:back", pose="drive" if k == 0 else "sit", scale=s, depth=0.0, y=None,
                     x=0.5, facing="left" if flip else "right")
        for c in cast[2:]:
            c["visible"] = False
        refs = {c.get("ref") for c in riders}
        # a seat or a table has no place on the road; a sign or a shape by the road stays (the mile marker is the plot)
        keep = [q for q in sc.get("props", []) or [] if q.get("prop_id") not in CAR_FURNITURE and q.get("prop_id") != "car_side"
                and not str(q.get("held_by") or "").partition(".")[0] in refs and q.get("ref") != "drive_car"]
        gone = {q.get("ref") for q in sc.get("props", []) or []} - {q.get("ref") for q in keep}
        for q in keep:  # a roadside sign behind the car stood on the driver's head: it moves to the roadside ahead
            if q.get("prop_id") in ROADSIDE and isinstance(q.get("x"), (int, float)) and abs(float(q["x"]) - 0.5) < 0.3:
                q["x"] = 0.14 if flip else 0.86
        parked = bool(re.search(r"\b(?:park(?:ed|s|ing)?|pulled over|stopped|idl(?:e|ing))\b", text, re.I))
        # on the near lane, in front of the pavement the people stand on (it sat on the kerb at the ground line)
        y = round(min(0.95, ground_y + ROAD_DROP), 3) if ground_y is not None else None
        sc["props"] = [{"ref": "drive_car", "prop_id": "car_side", "x": 0.5, "y": y, "scale": s, "layer": "foreground",
                        "visible": True, "flip": flip, "state": {"lights": 1 if bg.get("time_of_day") in ("night", "dusk") else 0,
                                                                 "moving": 0 if parked else 1}}] + keep
        loc = str(bg.get("location") or "").strip()
        if "across the picture" not in loc:
            # the car is side-on, so the road has to run across the frame, not away into the distance
            bg["location"] = (f"{loc}, " if loc else "") + "seen from the roadside, the road running straight across the picture"
        sc["animation_events"] = [e for e in sc.get("animation_events", []) or [] if e.get("target") not in gone
                                  and not (e.get("target") in refs and e.get("action") in CAR_STILL)]
        notes.append(f"{sc.get('scene_id')}: {lead.get('ref')} at the wheel of a car")
    return notes


def lay_down_leads(scenes: list[dict], narration: dict[str, str], poses: set | None) -> list[str]:
    """Thriller styles: a scene whose narration has the lead lying in bed shows them lying (the judge rejected a
    "you lie frozen" line drawn over a figure standing next to the bed). Leaves a lead who walks or runs alone."""
    if not poses or "lying" not in poses:
        return []
    flags = lying_flags([" ".join(narration.get(sid, "") for sid in sc.get("narration_segment_ids") or []) for sc in scenes])
    notes = []
    for sc, down in zip(scenes, flags):
        lead = next((c for c in sc.get("characters", []) if c.get("visible", True)), None)
        if not down or lead is None or lead.get("pose") == "lying":
            continue
        if any(e.get("target") == lead.get("ref") and e.get("action") in ("walk_to", "run_to", "enter", "exit", "jump")
               for e in sc.get("animation_events", [])):
            continue
        lead["pose"] = "lying"
        notes.append(f"{sc.get('scene_id')}: the narration has the lead lying down")
    return notes


# judge 2026-12-12 (locker, lantern): "the same stiff pose, hand to head" in frame after frame. think and hide
# both bring a hand to the face; a scared lead now moves through poses that keep the face clear
THRILLER_POSES = ["cautious", "freeze", "lean_in", "crouch", "step_back"]
FEAR_WORDS = re.compile(r"\b(?:afraid|scared|terrified|terror|panic\w*|scream\w*|fear|horrified|run for)\b")


def tense_leads(scenes: list[dict], narration: dict[str, str], poses: set | None) -> list[str]:
    """Thriller styles: judge 2026-12-12, "identical poses" and a lead who talks and points calmly through a horror
    story. A lead the storyboard left neutral looks worried (afraid when the voice says so), and takes a wary pose
    that changes from scene to scene."""
    if not poses:
        return []
    options = [p for p in THRILLER_POSES if p in poses]
    notes, prev, k = [], None, 0
    for sc in scenes:
        lead = next((c for c in sc.get("characters", []) if c.get("visible", True)), None)
        if lead is None:
            continue
        spoken = " ".join(narration.get(sid, "") for sid in sc.get("narration_segment_ids") or []).lower()
        if lead.get("expression", "neutral") == "neutral":
            lead["expression"] = "afraid" if FEAR_WORDS.search(spoken) else "worried"
        if options and lead.get("pose", "stand") in ("stand", "idle", "talk", "point"):
            pick = [p for p in options if p != prev]
            lead["pose"] = pick[k % len(pick)]
            k += 1
            notes.append(f"{sc.get('scene_id')}: lead {lead['expression']}, {lead['pose']}")
        prev = lead.get("pose")
    return notes


def vary_places(data: dict, script: dict, style_id: str) -> tuple[dict, list[str]]:
    """A style with place neighbours never keeps a video in one place: the judge rejected every B4 short with
    "nearly identical backgrounds", the AI kept 10 of 10 scenes in one bedroom though told to use two to four places,
    and a B1 short spent 7 of 9 scenes at one office entrance. When one place holds most of the scenes (title cards
    aside), its later stretches move to a neighbouring place (bedroom -> the hallway outside it), never on a line that
    names its own place. Returns (data, notes)."""
    st = get_style(style_id)
    neighbours = getattr(st, "place_neighbours", lambda: {})() or {}
    scenes = data.get("scenes") or []
    if not neighbours or len(scenes) < 4:
        return data, []

    def key(sc):
        bg = sc.get("background") or {}
        return (str(bg.get("template")), str(bg.get("location") or "").lower())
    placed = [sc for sc in scenes if key(sc)[0] != "blank"]
    if len(placed) < 4:
        return data, []
    counts: dict = {}
    for sc in placed:
        counts[key(sc)] = counts.get(key(sc), 0) + 1
    top, n = max(counts.items(), key=lambda kv: kv[1])
    if len(counts) > 1 and n < max(5, 0.7 * len(placed)):
        return data, []
    stay = [sc for sc in placed if key(sc) == top]
    templates = set(st.background_templates())
    options = [o for o in neighbours.get(top[0], []) if o[0] in templates]
    if stays_put(script):
        # someone in bed, or nobody goes anywhere: moving them to the hallway would contradict the voice; change
        # the view inside the same room instead (each view is its own painting)
        views = (getattr(st, "place_views", lambda: {})() or {}).get(top[0], [])
        options = [(top[0], v) for v in views]
    used = set(counts)
    options = [o for o in options if (o[0], o[1].lower()) not in used]
    if not options:
        return data, []
    acts = min(1 + len(options), 1 + len(stay) // 3)  # two places from 4 scenes, three from 6
    seg_text = {s.get("id"): strip_tags(s.get("text", "")) for s in (script or {}).get("segments") or []}
    notes = []
    for i, sc in enumerate(stay):
        act = i * acts // len(stay)
        if act == 0:
            continue
        text = " ".join(seg_text.get(sid, "") for sid in sc.get("narration_segment_ids") or [])
        if narration_place(text, list(templates)):
            continue  # the line names its own place
        tmpl, loc = options[act - 1]
        bg = sc.setdefault("background", {})
        bg["template"], bg["location"] = tmpl, loc
        notes.append(f"{sc.get('scene_id')}: most of the video at one place -> {loc}")
    return data, notes


_FILLER = {"the", "a", "an", "and", "but", "or", "of", "to", "in", "on", "at", "is", "it", "its", "was", "you", "your", "i",
           "my", "me", "we", "they", "he", "she", "that", "this", "for", "with", "be", "are", "not", "no", "so", "just"}


def _content_words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9']+", strip_tags(text or "").lower()) if w not in _FILLER and len(w) > 1]


def repeats_narration(text: str, narration: str, share: float = 0.6) -> bool:
    """True when most of an on-screen text's words are spoken in the scene (the burned captions already show them)."""
    words = _content_words(text)
    if not words:
        return False
    spoken = set(_content_words(narration))
    return sum(1 for w in words if w in spoken) / len(words) >= share


PROP_KEYWORDS = {
    "phone": ["phone", "call", "texting", "texted", "text message", "message", "app", "scroll", "notification"], "clock": ["clock", "late", "minute", "hour", "deadline", "o'clock"],
    "door": ["door", "knock", "enter"], "lamp": ["lamp", "light"], "flashlight": ["flashlight", "torch"], "key": ["key", "lock"],
    "book": ["book", "novel", "textbook", "studying", "study"], "cup": ["coffee", "tea", "cup", "drink", "cafe", "café"], "laptop": ["laptop", "computer", "email", "screen"],
    "note": ["note", "sticky note", "post-it", "list", "paper", "write"], "coin": ["coin", "penny", "pennies", "cents", "spare change"],
    "cash": ["cash", "money", "dollar", "salary", "paycheck", "income", "earn", "wage", "dollar bill"],
    "wallet": ["wallet", "spend", "spending", "pocket"], "credit_card": ["credit card", "card", "credit", "debt", "swipe"],
    "piggy_bank": ["save", "saving", "savings", "piggy", "emergency fund"], "receipt": ["receipt", "bill", "expense", "fee", "order", "orders"],
    "shopping_cart": ["buy", "bought", "shop", "shopping", "cart", "grocery", "groceries", "store"],
    "price_tag": ["price", "cost", "sale", "discount", "cheap", "expensive", "deal", "pay"],
    "calculator": ["budget", "calculate", "math", "percent", "tax", "taxes"], "bank": ["bank", "interest", "loan", "account", "invest"], "brain": ["brain", "think", "mind", "memory"],
    "calendar": ["day", "week", "calendar", "habit", "routine"], "battery": ["energy", "tired", "battery", "charge"],
    "heart": ["love", "heart", "care"], "chart": ["growth", "progress", "chart", "grow"], "hourglass": ["wait", "patience"],
    "map": ["map", "lost", "direction"], "backpack": ["backpack", "pack", "supplies"], "radio": ["radio", "signal"],
    "candle": ["candle", "power outage", "blackout"], "tv": ["tv", "television", "news", "show", "episode", "series", "binge", "netflix"], "shadow_figure": ["someone", "stranger", "figure", "shadow"],
    "footprints": ["footprints", "tracks"], "eye": ["watching", "eyes", "stare"],
    # judge 2026-12-12: "imagery fails to depict the pillow, the eyes, the window reflection"
    "bed": ["bed", "pillow", "mattress", "blanket", "sheets"], "window": ["window", "glass", "curtain", "pane"],
    "mirror": ["mirror", "reflection"],
    # not "inches": "fingers inches away" drew a ruler on the floor (2026-12-12)
    "ruler": ["ruler", "yardstick", "measure"], "scissors": ["scissors", "snip", "trim"],
    "printer": ["money printer", "printing money", "print money"], "car": ["car", "drive"], "umbrella": ["rain", "umbrella"],
    # judge 2026-12-12: the seesaw, the balloons, the coffee on the résumé, the gym and the movie theater were not shown
    "balloon": ["balloon", "inflate", "inflating", "party"], "seesaw": ["seesaw", "see-saw", "teeter", "playground"],
    "ball": ["ball", "soccer", "football", "basketball", "kick", "throw"], "gift": ["gift", "wrapped", "birthday present"],
    "dumbbell": ["dumbbell", "gym", "workout", "exercise", "weights", "lifting", "fitness"],
    "trophy": ["trophy", "award", "prize", "champion", "winner", "medal"],
    "microphone": ["microphone", "mic", "speech", "podcast", "karaoke", "singing", "sing"],
    "popcorn": ["popcorn", "movie", "cinema", "film"], "ticket": ["ticket", "admission", "concert"],
    "ladder": ["ladder", "climb", "climbing"], "plant": ["plant", "houseplant", "garden", "seedling"],
    "envelope": ["envelope", "letter", "mail", "mailbox"], "pen": ["pen", "pencil", "signature"],
    "camera": ["camera", "photo", "picture", "selfie"], "headphones": ["headphones", "earbuds", "music", "playlist", "listening"],
    "briefcase": ["briefcase", "interview", "commute", "job"], "bicycle": ["bicycle", "bike", "cycling"],
    "apple": ["apple", "fruit", "snack"], "pizza": ["pizza", "dinner", "lunch", "hungry", "takeout"],
    "guitar": ["guitar", "band", "song"], "bricks": ["building blocks", "toy blocks"],
    "document": ["resume", "résumé", "cv", "document", "contract", "report", "application", "paperwork"],
    "campfire": ["campfire", "camping", "bonfire"], "alarm_clock": ["alarm", "wake up", "woke up", "snooze"],
    "shopping_bag": ["shopping bag", "bag"], "suitcase": ["suitcase", "luggage", "travel", "vacation", "packing"],
    "toolbox": ["toolbox", "tools", "repair", "fixing"], "hammer": ["hammer", "nail"],
    "cake": ["cake", "birthday", "dessert"], "presentation_board": ["presentation", "slides", "pitch", "whiteboard", "meeting"],
    "dog": ["dog", "puppy"], "cat": ["cat", "kitten"],
    "question_mark": ["why", "what", "?"], "exclamation": ["!"],
}
VERB_ACTIONS = [
    (["walk", "went", "goes", "arrive", "leave", "heads to", "headed to", "heading"], "walk_to"), (["run", "ran", "rush", "escape", "chase"], "run_to"),
    (["look", "see", "saw", "watch", "notice", "stare"], "look"), (["think", "wonder", "remember", "realize", "idea"], "think"),
    (["pick", "grab", "take", "took"], "pick_up"), (["point", "show"], "point"), (["shock", "scream", "gasp", "jump"], "react"),
    (["celebrate", "celebration", "win", "success", "happy"], "celebrate"), (["tired", "exhaust", "give up", "sad"], "slump"),
    (["wave", "hello", "hey"], "wave"), (["shrug", "maybe", "not sure"], "shrug"), (["afraid", "scared", "fear"], "cower"),
    (["freeze", "froze", "stop"], "freeze"), (["back away", "step back", "retreat"], "step_back"), (["turn"], "turn"),
    (["fall", "trip", "drop"], "fall"), (["sit"], "sit"),
]
THREATS = ["shadow_figure", "footprints", "eye"]  # thriller profile


NEGATION = re.compile(r"\b(?:not|never|no|don't|dont|do not|without|avoid|stop)\s+(?:\w+\s+){0,2}$")
NEGATED_SWAP = {"look": "turn", "run_to": "freeze"}  # "do not look at the glass" turns away; "do not run" stands still


def narration_action(low: str) -> str | None:
    """The body action a line asks for: the verb that comes first in the line, not the first in VERB_ACTIONS'
    order, and never the opposite of what it says ("back away slowly and do not run" drew a sprint, 2026-12-12)."""
    best = None
    for words, act in VERB_ACTIONS:
        for w in words:
            for m in _verb_re(w).finditer(low):
                a = act
                if NEGATION.search(low[:m.start()]):
                    a = NEGATED_SWAP.get(act)
                    if a is None:
                        continue
                if best is None or m.start() < best[0]:
                    best = (m.start(), a)
                break
    return best[1] if best else None


@lru_cache(maxsize=512)
def _verb_re(word: str) -> re.Pattern:
    # a verb and its endings, never a word that merely starts with it ("show" is not "showers")
    return re.compile(r"(?<![a-z])" + re.escape(word.strip()) + r"(?:s|es|d|ed|ing|ning|ped|ping)?(?![a-z])")


@lru_cache(maxsize=512)
def _word_re(word: str) -> re.Pattern:
    # whole words only ("light" must not match "flashlight"); simple plurals allowed
    return re.compile(r"(?<![a-z])" + re.escape(word) + r"(?:s|es)?(?![a-z])")


def _pick(text: str, table: dict, default: str | None = None) -> str | None:
    low = text.lower()
    best, hits = default, 0.0
    for key, words in table.items():
        # longer (more specific) keywords weigh a little more, so "flashlight" beats "light"
        h = sum(len(_word_re(w).findall(low)) * (1.0 + len(w) / 100.0) for w in words)
        if h > hits:
            best, hits = key, h
    return best


def _ranked(text: str, table: dict) -> list[str]:
    """Keys of `table` whose keywords the text names, best first (same weighting as _pick)."""
    low = text.lower()
    hits = {key: sum(len(_word_re(w).findall(low)) * (1.0 + len(w) / 100.0) for w in words) for key, words in table.items()}
    return [k for k, h in sorted(hits.items(), key=lambda kv: -kv[1]) if h > 0]


def _emphasis(text: str) -> list[str]:
    words = [w.strip(".,!?\"'") for w in text.split()]
    content = [w for w in words if len(w) > 4 and w.lower() not in {"about", "their", "there", "which", "would", "could", "every"}]
    return [max(content, key=len)] if content else []


def _headline(text: str, limit: int = 6) -> str:
    clean = strip_tags(text)
    first = re.split(r"[.!?]", clean)[0].strip()
    words = first.split()
    return " ".join(words[:limit]) + ("..." if len(words) > limit else "")


def build_rule_based(script: dict, style_id: str, fmt: str) -> dict:
    st = get_style(style_id)
    cast = list(st.characters())
    hero = cast[0]
    friend = cast[1] if len(cast) > 1 else cast[0]
    scenes = []
    # "thriller": one lone hero, a threat in every shot, no headline text, night; "explainer": teaching shots.
    # "auto" (the cartoon engine): the story's own words decide.
    thriller = st.traits.rule_profile == "thriller" or (
        st.traits.rule_profile == "auto" and story_tone([s.get("text", "") for s in script["segments"]]) == "tense")
    prev_bg = "room"
    prev_prop = None
    held = 0
    prev_mood = None
    prev_pose = None
    moods = set(st.expressions())
    poses = set(st.poses())
    for i, seg in enumerate(script["segments"], start=1):
        text = strip_tags(seg["text"]) + " " + (seg.get("visual") or "")
        dur = round(max(2.0, estimate_duration(seg["text"]) + 0.6), 2)
        bg = _pick(text, PLACE_NOUNS, None)
        if bg not in st.background_templates():
            bg = None
        if bg is None and not thriller and i > 1:
            cue = _pick(text, BG_KEYWORDS, None)
            if cue in st.background_templates():
                bg = cue
            elif held >= EXPLAINER_HOLD:
                order = [b for b in EXPLAINER_PLACES if b in st.background_templates()]
                if order:
                    bg = order[(order.index(prev_bg) + 1) % len(order)] if prev_bg in order else order[i % len(order)]
        if bg is None:
            bg = (_pick(text, BG_KEYWORDS, None) or prev_bg) if i == 1 else prev_bg
        if bg not in st.background_templates():
            bg = "room" if "room" in st.background_templates() else st.background_templates()[0]
        held = held + 1 if bg == prev_bg and i > 1 else 1
        prev_bg = bg
        mood = "neutral" if thriller else explainer_mood(strip_tags(seg["text"]), moods, prev_mood)
        prev_mood = mood
        chars = [{"ref": "hero", "character_id": hero, "x": 0.34 if not thriller else 0.4, "facing": "right", "pose": "stand",
                  "expression": mood}]
        if not thriller:
            # the feeling's own poses first (long videos never pass through the Shorts pose picker), then any other
            own = EXPLAINER_NEUTRAL_POSES if mood == "neutral" else SHORTS_POSES.get(mood, EXPLAINER_NEUTRAL_POSES)
            cycle = [q for q in own if q in poses and q != prev_pose] or \
                [q for q in EXPLAINER_NEUTRAL_POSES if q in poses and q != prev_pose]
            if cycle:
                chars[0]["pose"] = cycle[i % len(cycle)]
        low = text.lower()
        two = any(w in low for w in ("friend", "they", "someone", "other", "both", "we ")) and not thriller
        if two:
            chars.append({"ref": "pal", "character_id": friend, "x": 0.74, "facing": "left", "pose": "stand", "expression": "neutral"})
        # "same coin drawing every place": when the line names something else too, draw that instead of repeating
        ranked = [k for k in _ranked(text, PROP_KEYWORDS) if k in PROPS]
        prop_id = next((k for k in ranked if k != prev_prop), ranked[0] if ranked else None)
        prev_prop = prop_id or prev_prop
        props = []
        if thriller and not prop_id:
            prop_id = THREATS[i % len(THREATS)]
        if prop_id and prop_id in PROPS:
            pd = PROPS[prop_id]
            if pd.handheld and not thriller and narration_action(text.lower()) != "pick_up" and "hold" in poses:
                # in the hand at chest height, where the eye already is, not a speck beside the feet
                props.append({"ref": "p1", "prop_id": prop_id, "x": 0.5, "visible": True, "held_by": "hero.f",
                              "scale": explainer_scale(prop_id, held=True)})
                chars[0]["pose"] = "hold"
            elif pd.handheld and not thriller:
                props.append({"ref": "p1", "prop_id": prop_id, "x": 0.56, "visible": True})
            elif prop_id in THREATS:
                props.append({"ref": "p1", "prop_id": prop_id, "x": 0.84, "visible": False, "scale": 1.0})
            elif thriller:
                # the clue object still has to read on a phone (a brain at 1.0 was a pink dot by the skirting board)
                props.append({"ref": "p1", "prop_id": prop_id, "x": 0.66 if not two else 0.55, "visible": True,
                              "scale": explainer_scale(prop_id)})
            else:
                props.append({"ref": "p1", "prop_id": prop_id, "x": 0.68 if not two else 0.55, "visible": True,
                              "scale": explainer_scale(prop_id) if not two else round(max(1.0, explainer_scale(prop_id) * 0.8), 2)})
        prev_pose = chars[0]["pose"]
        evs = []
        # word starts only: "white-headed" is not "head", "showers" is not "show"
        action = narration_action(low)
        t = 0.35
        if action in ("walk_to", "run_to"):
            # walk through the room's depth, alternating toward and away from the camera between scenes
            toward = i % 2 == 0
            if toward:
                chars[0]["depth"] = 0.6
            evs.append({"id": "e1", "action": action, "target": "hero", "start": t, "duration": min(2.2, dur * 0.5),
                        "params": {"x": 0.5, "depth": 0.0 if toward else 0.55}, "intent": "rule: verb in narration"})
        elif action == "pick_up" and props and PROPS[props[0]["prop_id"]].handheld:
            evs.append({"id": "e1", "action": "pick_up", "target": "hero", "start": t, "duration": 1.2, "params": {"prop": "p1"},
                        "intent": "rule: verb in narration"})
        elif action in ("look",) and props:
            evs.append({"id": "e1", "action": "look", "target": "hero", "start": t, "duration": 0.6, "params": {"at": "p1"},
                        "intent": "rule: verb in narration"})
        elif action in ("point",) and props:
            evs.append({"id": "e1", "action": "point", "target": "hero", "start": t, "duration": 1.2, "params": {"at": "p1"},
                        "intent": "rule: verb in narration"})
        elif action:
            evs.append({"id": "e1", "action": action, "target": "hero", "start": t, "duration": 0.9, "intent": "rule: verb in narration"})
        if props and not props[0].get("visible", True):
            evs.append({"id": "e2", "action": "prop_reveal", "target": "p1", "start": min(dur - 0.8, 1.2), "duration": 0.4,
                        "intent": "rule: threat reveal"})
            evs.append({"id": "e3", "action": "react", "target": "hero", "start": min(dur - 0.5, 1.6), "duration": 0.6,
                        "params": {"expression": "afraid"}, "intent": "rule: reaction to the reveal"})
        elif props and not thriller and seg.get("beat") in ("build", "setup"):
            evs.append({"id": "e2", "action": "draw_on", "target": "p1", "start": 0.15, "duration": 0.8, "intent": "rule: introduce object"})
        if seg.get("beat") == "payoff":
            evs.append({"id": "e4", "action": "celebrate" if not thriller else "freeze", "target": "hero", "start": max(0.4, dur - 1.6),
                        "duration": 1.0, "intent": "rule: payoff beat"})
        texts = []
        if not thriller and i > 1 and seg.get("beat") in ("build", "turn", "payoff", "setup"):
            texts.append({"ref": "t1", "text": _headline(seg["text"]), "role": "headline", "x": 0.5,
                          "y": 0.14 if fmt == "short" else 0.15, "start": 0.2, "emphasis": _emphasis(_headline(seg["text"])),
                          "underline": seg.get("beat") == "payoff"})
        lights = []
        tod = "night" if thriller and st.traits.rule_profile == "auto" else st.traits.default_time_of_day
        if st.traits.lit:
            lights.append({"ref": "key", "kind": "point", "x": 0.2, "y": 0.25, "radius": 0.45, "intensity": 0.85, "color": "#ffd28a"})
        if (i + int(hashlib.sha1(text.encode()).hexdigest()[:6], 16)) % 2:
            # mirror the staging: a lead always on the left facing right made every scene the same picture
            for c in chars:
                c["x"] = round(1.0 - float(c.get("x", 0.5)), 3)
                c["facing"] = {"left": "right", "right": "left"}.get(c.get("facing", "right"), c.get("facing"))
            for pp in props:
                if not pp.get("held_by"):
                    pp["x"] = round(1.0 - float(pp.get("x", 0.5)), 3)
            for ev in evs:
                prm = ev.get("params") or {}
                if isinstance(prm.get("x"), (int, float)):
                    prm["x"] = round(1.0 - prm["x"], 3)
        scenes.append({"scene_id": f"scene_{i:03d}", "sequence": i, "duration": dur, "narration_segment_ids": [seg["id"]],
                       "visual_style": style_id, "summary": strip_tags(seg["text"])[:140], "main_action": action or "idle",
                       "background": {"template": bg, "time_of_day": tod, **({"mood": "tense"} if thriller else {})}, "characters": chars, "props": props, "lights": lights,
                       "texts": texts, "animation_events": [e for e in evs if e["start"] < dur],
                       "camera": {"move": "push_in" if i % 2 else "drift", "intensity": 0.04},
                       "transition": {"type": "cut"}})
    st.rule_draft(scenes, script, fmt)  # the style's own composition rules for an offline draft
    data = {"schema_version": SCHEMA_VERSION, "style": style_id, "format": fmt, "scenes": scenes}
    data, _ = ground_places(data, script, style_id)
    data, _ = vary_places(data, script, style_id)
    data, notes = sanitize(data, style_id, fmt)
    sb = validate(data)
    return {"storyboard": sb.model_dump(), "source": "rule-based draft", "sanitized": notes}


# ------------------------------------------------------------------ finishing
# Vertical Shorts layout (every style). Burned captions at the top are the one text system: storyboard texts that
# restate narration are dropped (they stacked into unreadable piles), short keywords stay below the caption band.
# The stage is framed closer so figures fill the phone screen and the ground sits just above the platform UI.
SHORTS_ZOOM = 1.4
SHORTS_GROUND_ON_SCREEN = 0.80
SHORTS_MAX_TEXT_WORDS = 4
SHORTS_TEXT_MIN_Y = 0.3
SHORTS_FACE_BAND_END = 0.62  # a Short's heads and bodies stand between the text line and here
SHORTS_OPENING_MIN_Y = 0.1   # opening titles sit at the top, clear of the app's own buttons
SHORTS_TEXT_GAP = 0.07       # two texts on screen at the same time keep this much height between their centres
SHORTS_PROP_CLEAR = 0.12   # a prop this close to a figure's x overlaps the body
SHORTS_PROP_OFFSET = 0.24
SHORTS_GROUP_MARGIN = 0.13  # a wide shot keeps each outer figure's centre this far inside the frame (arms, props)
SHORTS_MIN_WIDE_ZOOM = 1.0
SHORTS_CLOSE_ZOOM = 2.0     # punch-in on the figure halfway through every other scene
SHORTS_CLOSE_MIN_DUR = 2.2
SHORTS_MEDIUM_ZOOM = 1.7    # a waist-up opening on some scenes, between the wide shot and the close-up
# 2026-12-12 judge, scene after scene: "the character is in the same pose and spot in almost every frame". A lone lead
# left at the centre moves across the stage from scene to scene, facing into the picture.
SHORTS_MARKS = [0.5, 0.34, 0.64, 0.42, 0.58, 0.3, 0.68]
SHORTS_FIGURE_H = 0.26      # standing figure height in stage units at scale 1 (measured on B1 frames)
SHORTS_POSES = {
    "neutral": ["talk", "think", "point"], "curious": ["lean_in", "think"], "happy": ["celebrate", "wave", "talk"],
    "excited": ["celebrate", "wave"], "sad": ["slump"], "exhausted": ["slump"], "tired": ["slump"],
    "shocked": ["react", "step_back"], "surprised": ["react", "step_back"], "afraid": ["cautious", "freeze", "cower"],
    "scared": ["cautious", "cower", "freeze"], "worried": ["freeze", "cautious", "lean_in"], "angry": ["determined", "point"],
    "determined": ["determined", "point"], "confused": ["shrug", "think"], "thinking": ["think"],
    "embarrassed": ["slump", "shrug"], "proud": ["celebrate", "determined"], "smug": ["shrug", "point"],
}
# Second acting beat: a Short's scene that holds one pose for its whole length reads as a still picture in the
# judge's frame grid. Half way through, the lead moves into a second held pose that fits the feeling.
BEAT_POSES = {
    "neutral": ["think", "lean_in", "shrug", "point", "talk"], "curious": ["think", "lean_in", "point"],
    "happy": ["celebrate", "talk", "point"], "excited": ["celebrate", "point", "talk"], "sad": ["slump", "think"],
    "exhausted": ["slump"], "tired": ["slump", "think"], "shocked": ["freeze", "cower"], "surprised": ["freeze", "lean_in"],
    "afraid": ["freeze", "step_back", "cower"], "scared": ["freeze", "cower", "step_back"], "worried": ["lean_in", "freeze", "cower"],
    "angry": ["determined", "point"], "determined": ["determined", "point"], "confused": ["shrug", "think"],
    "thinking": ["think", "lean_in"], "embarrassed": ["shrug", "slump"], "proud": ["celebrate", "determined"],
    "smug": ["shrug", "lean_in"],
}
BEAT_MIN_SCENE = 3.0
_BODY_ACTIONS = {"sit", "stand", "think", "shrug", "cower", "slump", "lean_in", "freeze", "determined", "talk", "point",
                 "celebrate", "embrace", "jump", "fall", "walk_to", "run_to", "enter", "exit", "step_back"}


FRONT_HAND = {"point", "think", "celebrate", "wave", "cower"}  # poses that take the front hand away from what it holds


def fitting_poses(scene: dict, c: dict, options: list[str]) -> list[str]:
    """Parking-meter Short 2026-12-13: "character is mostly just pointing", at empty pavement, with a cup in that hand.
    Point only when there is something in the picture to point at; keep a held thing in the hand that holds it."""
    ref = c.get("ref")
    others = any(o.get("visible", True) and o.get("ref") != ref for o in scene.get("characters", []) or [])
    things = any(q.get("visible", True) and not q.get("held_by") and q.get("layer", "main") != "background"
                 for q in scene.get("props", []) or [])
    holding = any(str(q.get("held_by") or "").split(".")[0] == ref for q in scene.get("props", []) or [])
    return [p for p in options if not (p == "point" and not (others or things)) and not (p == "wave" and not others)
            and not (holding and p in FRONT_HAND)]


def second_beat(scene: dict, poses: set | None, index: int = 0) -> dict:
    """Give the lead a second held pose half way through a scene that has no body action of its own there."""
    if poses is None:
        return scene
    dur = float(scene.get("duration") or 0)
    lead = next((c for c in scene.get("characters", []) if c.get("visible", True)), None)
    if lead is None or dur < BEAT_MIN_SCENE:
        return scene
    evs = scene.setdefault("animation_events", [])
    if any(e.get("target") == lead.get("ref") and e.get("action") in _BODY_ACTIONS and float(e.get("start", 0)) >= dur * 0.35
           for e in evs):
        return scene
    cur = lead.get("pose", "stand")
    if cur == "lying":  # a second pose would stand the figure up off the bed
        return scene
    # a pose name is only usable here if it is also a storyboard action ("determined" is a pose, not an action: it
    # failed validation and threw away every AI storyboard with an angry or proud lead)
    options = [p for p in BEAT_POSES.get(str(lead.get("expression", "neutral")), BEAT_POSES["neutral"])
               if p in poses and p != cur and p in ACTIONS]
    options = fitting_poses(scene, lead, options) or fitting_poses(scene, lead, [p for p in ("lean_in", "talk", "shrug")
                                                                                if p in poses and p != cur and p in ACTIONS])
    if not options:
        return scene
    evs.append({"id": f"beat_{len(evs)}", "action": options[index % len(options)], "target": lead["ref"],
                "start": round(dur * 0.52, 2), "duration": 0.6, "params": {"hold": True}, "ease": "ease_in_out",
                "intent": "auto: second acting beat"})
    evs.sort(key=lambda e: e.get("start", 0))
    return scene


SHORTS_PROP_FIXTURES = {"chair", "table", "bed", "door", "window", "tree", "house", "car", "lamp", "sofa", "couch",
                        "desk", "bench", "stool", "bus"}  # furniture/scenery a figure may stand at or sit on


def unstack_texts(texts: list[dict]) -> None:
    """Texts on screen at the same time never sit on top of each other: a later or lower one moves down."""
    placed: list[dict] = []
    for t in sorted(texts, key=lambda t: (float(t.get("y", 0.5)), float(t.get("start", 0.0)))):
        s0 = float(t.get("start", 0.0))
        e0 = float("inf") if t.get("end") is None else float(t["end"])
        moved = True
        while moved:
            moved = False
            for o in placed:
                s1 = float(o.get("start", 0.0))
                e1 = float("inf") if o.get("end") is None else float(o["end"])
                if s0 < e1 and s1 < e0 and abs(float(t.get("y", 0.5)) - float(o["y"])) < SHORTS_TEXT_GAP - 1e-6:
                    t["y"] = round(float(o["y"]) + SHORTS_TEXT_GAP, 3)
                    moved = True
        placed.append(t)


def fit_group(shot: dict, scene: dict, ground_y: float) -> None:
    """A wide shot shows everyone: three figures at x 0.2 / 0.5 / 0.8 in a 1.4x Shorts frame (0.71 wide) lost the
    outer two at the edges. Widen the shot (never below SHORTS_MIN_WIDE_ZOOM) and centre it on the group, keeping
    the ground where it was on screen. Close-ups (zoom 1.7 and up) are about one face and are left alone."""
    z = float(shot.get("zoom", 1.0))
    if z >= 1.7 or str(shot.get("label", "")) == "close":
        return
    xs = [float(c.get("x", 0.5)) for c in scene.get("characters", []) if c.get("visible", True) and c.get("x") is not None]
    if len(xs) < 2:
        return
    cam = scene.get("camera") or {}
    lo, hi = min(xs) - SHORTS_GROUP_MARGIN, max(xs) + SHORTS_GROUP_MARGIN
    fx = float(shot.get("focus_x", 0.5))
    moving = str(cam.get("move", "static")) not in ("static", "shake", "")
    k = 1.0 + float(cam.get("intensity") or 0.06) if moving else 1.0  # camera moves zoom in on top of the shot
    if fx - 0.5 / (z * k) <= lo and fx + 0.5 / (z * k) >= hi:
        return
    if moving:  # a pan or push across a crowded wide shot only cuts people off: hold the frame still
        cam["move"] = "static"
    need = min(1.0 / max(1e-6, hi - lo), z)
    new_z = max(SHORTS_MIN_WIDE_ZOOM, int(need * 1000) / 1000)  # rounded down: never a hair too tight
    half = 0.5 / new_z
    mid = (lo + hi) / 2
    shot["focus_x"] = round(min(1 - half, max(half, mid)) if half < 0.5 else 0.5, 3)
    if new_z != z and "focus_y" in shot:  # keep the ground line at the same height on screen
        fy = float(shot["focus_y"])
        shot["focus_y"] = round(min(0.6, max(0.36, ground_y - (ground_y - fy) * z / new_z)), 3)
    shot["zoom"] = new_z


def shorts_layout(scene: dict, ground_y: float, index: int = 0, poses=None, prev_pose: str | None = None,
                  text_top: float = SHORTS_TEXT_MIN_Y, fixed_camera: bool = False) -> dict:
    keep = []
    people = any(c.get("visible", True) for c in scene.get("characters", []) or [])
    for t in scene.get("texts", []) or []:
        if len(str(t.get("text", "")).split()) > SHORTS_MAX_TEXT_WORDS:
            continue
        # the opening's question and answer are laid out as a pair at the top; pushing both to one line wrote them
        # over each other
        top = SHORTS_OPENING_MIN_Y if str(t.get("ref", "")).startswith("open_") else text_top
        if float(t.get("y", 0.5)) < top:
            t["y"] = top
        elif top == text_top and people and top < float(t.get("y", 0.5)) < SHORTS_FACE_BAND_END:
            t["y"] = top  # "3:02 AM" sat across the narrator's face (farm Short): words go above the heads
        keep.append(t)
    unstack_texts(keep)
    scene["texts"] = keep
    if poses is not None:
        vis0 = [c for c in scene.get("characters", []) or [] if c.get("visible", True)]
        walkers = {e.get("target") for e in scene.get("animation_events", []) or []
                   if e.get("action") in ("walk_to", "run_to", "enter", "exit", "move", "walk")}
        if len(vis0) == 1 and vis0[0].get("ref") not in walkers and abs(float(vis0[0].get("x", 0.5)) - 0.5) < 0.06:
            things = [float(q.get("x", 0.5)) for q in scene.get("props", []) or []
                      if not q.get("held_by") and q.get("layer") != "background" and q.get("visible", True)]
            marks = SHORTS_MARKS[index % len(SHORTS_MARKS):] + SHORTS_MARKS[:index % len(SHORTS_MARKS)]
            # never onto a table or a television: a mark clear of every standing prop, else stay put
            mx = next((m for m in marks if all(abs(m - t) >= SHORTS_PROP_CLEAR for t in things)), None)
            if mx is not None:
                dx = mx - float(vis0[0].get("x", 0.5))
                vis0[0]["x"] = mx
                if abs(mx - 0.5) > 0.05:
                    vis0[0]["facing"] = "right" if mx < 0.5 else "left"
                for sh in scene.get("shots") or []:  # shots made earlier aimed at the old spot
                    if float(sh.get("zoom", 1.0)) > 1.15 and isinstance(sh.get("focus_x"), (int, float)):
                        sh["focus_x"] = round(min(0.85, max(0.15, float(sh["focus_x"]) + dx)), 3)
    # Props parked on a figure (a badge on the face, a heart at the feet) read as clutter: move them beside it.
    figs = [float(c.get("x", 0.5)) for c in scene.get("characters", []) if c.get("visible", True)]
    side = 0
    for q in scene.get("props", []) or []:
        if q.get("held_by") or q.get("layer") == "background" or not figs or q.get("prop_id") in SHORTS_PROP_FIXTURES:
            continue
        qx = float(q.get("x", 0.5))
        near = min(figs, key=lambda fx: abs(fx - qx))
        if abs(near - qx) < SHORTS_PROP_CLEAR:
            right = (near <= 0.5) if side % 2 == 0 else (near > 0.5)
            q["x"] = round(near + SHORTS_PROP_OFFSET if right else near - SHORTS_PROP_OFFSET, 3)
            side += 1
    # Body language: models leave everyone in "stand"; give each scene a pose that matches the feeling, never the
    # same pose twice in a row, so frames do not look identical.
    if poses is not None:
        for c in scene.get("characters", []) or []:
            aimless = c.get("pose") in ("point", "wave") and not fitting_poses(scene, c, [c.get("pose")])
            if c.get("visible", True) and (c.get("pose", "stand") in ("stand", "idle") or aimless):
                options = [p for p in SHORTS_POSES.get(str(c.get("expression", "neutral")), SHORTS_POSES["neutral"]) if p in poses]
                options = fitting_poses(scene, c, options) or [p for p in ("talk", "shrug", "lean_in") if p in poses]
                options = [p for p in options if p != prev_pose] or options
                if options:
                    c["pose"] = options[index % len(options)]
                    prev_pose = c["pose"]
                break
    if fixed_camera:
        return scene  # no framing, so no close-up to clear texts for
    focus_y = round(min(0.6, max(0.36, ground_y - (SHORTS_GROUND_ON_SCREEN - 0.5) / SHORTS_ZOOM)), 3)
    shots = scene.get("shots") or []
    if shots:
        for sh in shots:
            z = float(sh.get("zoom", 1.0))
            if z < SHORTS_ZOOM:
                if z <= 1.05:
                    sh["focus_y"] = focus_y
                sh["zoom"] = SHORTS_ZOOM
            fit_group(sh, scene, ground_y)
        return scene
    # Framing lives in shots, not camera.zoom: the runtime keys camera.zoom at t=0, which turned push-ins into pull-outs.
    cam = scene.setdefault("camera", {})
    cam.pop("zoom", None)
    vis = [c for c in scene.get("characters", []) if c.get("visible", True)]
    xs = [float(c.get("x", 0.5)) for c in vis]
    xs += [float(q.get("x", 0.5)) for q in scene.get("props", []) if q.get("visible", True) and q.get("layer") != "background"]
    mid = (min(xs) + max(xs)) / 2 if xs else 0.5
    shots = [{"start": 0.0, "zoom": SHORTS_ZOOM, "focus_x": round(min(0.62, max(0.38, mid)), 3), "focus_y": focus_y, "label": "wide"}]
    fit_group(shots[0], scene, ground_y)
    dur = float(scene.get("duration") or 0)
    if vis and len(vis) == 1 and index % 4 == 2:  # waist-up: the same lead, a different picture
        c = vis[0]
        gy = float(c["y"]) if c.get("y") is not None else ground_y
        shots[0] = {"start": 0.0, "zoom": SHORTS_MEDIUM_ZOOM, "label": "medium",
                    "focus_x": round(min(0.75, max(0.25, float(c.get("x", 0.5)))), 3),
                    "focus_y": round(min(0.62, max(0.36, gy - SHORTS_FIGURE_H * float(c.get("scale", 1.0)) * 0.5)), 3)}
    if vis and index % 2 == 1 and dur >= SHORTS_CLOSE_MIN_DUR:
        c = vis[0]
        gy = float(c["y"]) if c.get("y") is not None else ground_y
        cut = round(dur * 0.5, 2)
        shots.append({"start": cut, "zoom": SHORTS_CLOSE_ZOOM, "label": "close",
                      "focus_x": round(min(0.85, max(0.15, float(c.get("x", 0.5)))), 3),
                      "focus_y": round(gy - SHORTS_FIGURE_H * float(c.get("scale", 1.0)) * 0.75, 3)})
        # keywords belong to the wide shot; in the close-up they would sit on the face
        late = []
        for t in scene.get("texts", []):
            if float(t.get("start", 0)) >= cut - 0.4:
                late.append(t)
            elif t.get("end") is None or float(t["end"]) > cut:
                t["end"] = cut
        scene["texts"] = [t for t in scene.get("texts", []) if t not in late]
    scene["shots"] = shots
    return scene


HOOK_PUSH = 0.12


def hook_opening(scene: dict, ground_y: float) -> None:
    """A Short's first second decides whether anyone stays. Judge on two Shorts 2026-12-13: "the hook is a static
    wide shot, too slow for a Short". The camera is already moving (the waist-up opening is in camera_rules)."""
    cam = scene.setdefault("camera", {})
    if str(cam.get("move", "static")) in ("static", "", "None") or cam.get("move") is None:
        cam["move"] = "push_in"
        cam["intensity"] = max(float(cam.get("intensity") or 0), HOOK_PUSH)


def drop_spoken_texts(scene: dict, narration: dict[str, str]) -> list[str]:
    """Remove the scene's on-screen texts that repeat its own narration. Returns the dropped texts."""
    spoken = " ".join(narration.get(sid, "") for sid in scene.get("narration_segment_ids") or [])
    if not spoken.strip():
        return []
    keep, dropped = [], []
    for t in scene.get("texts", []) or []:
        (dropped if repeats_narration(str(t.get("text", "")), spoken) else keep).append(t)
    scene["texts"] = keep
    if scene.get("opening") and dropped and not any(str(t.get("ref", "")).startswith("open_") for t in keep):
        scene.pop("opening")  # the poster title is gone: no scrim darkening an empty title area
    return [str(t.get("text", "")) for t in dropped]


_FIGURE = re.compile(r"[0-9$%\u20ac\u00a3]")


def keep_figure_texts(scene: dict) -> list[str]:
    """In a drawn scene, words on the picture are a number, an amount or the opening title, nothing else. The captions
    carry the sentence. Keyword labels ("Whisper", "Vibrate", "Flex") sat on the captions and inside painted windows
    and the reviewer rejected them in video after video (2026-12-12). Returns the dropped texts."""
    keep, dropped = [], []
    for t in scene.get("texts", []) or []:
        ok = str(t.get("ref", "")).startswith("open_") or t.get("predrawn") or _FIGURE.search(str(t.get("text", "")))
        (keep if ok else dropped).append(t)
    scene["texts"] = keep
    return [str(t.get("text", "")) for t in dropped]


def texts_once(scenes: list[dict]) -> list[str]:
    """The same words on the picture again in a later scene say nothing new: the Swing Set Short put "40 HR" over
    three of its first four scenes and the reviewer called it redundant (2026-12-13). A figure keeps its first
    showing. Returns the dropped texts."""
    seen: set[str] = set()
    dropped: list[str] = []
    for sc in scenes:
        keep = []
        for t in sc.get("texts", []) or []:
            key = re.sub(r"\W+", " ", str(t.get("text", "")).lower()).strip()
            if key and key in seen and not str(t.get("ref", "")).startswith("open_"):
                dropped.append(str(t.get("text", "")))
                continue
            seen.add(key)
            keep.append(t)
        sc["texts"] = keep
    return dropped


def hook_on_first_frame(scene: dict, style) -> None:
    """A Short's first frame is its preview in the feed (and the judge's first look): the opening question is already
    there, whole, instead of the first stroke of a pen. The answer line still writes on, so the opening still moves."""
    for t in scene.get("texts", []) or []:
        if t.get("ref") == "open_setup":
            if getattr(style.traits, "canvas_continuation", False):
                t["predrawn"] = True  # pen styles: ink already on the board
            else:
                t["reveal"] = "none"
            t["start"] = 0.0


LONG_MAX_TEXT_WORDS = 6  # a 16:9 keyword or label; a whole sentence on screen is the caption twice

LONG_WIDE_ZOOM = 1.4         # a 16:9 frame at 1.0 left the figure half the height of the picture under a wall of
                             # empty paper; a wide shot at 1.25 still shows the whole place
LONG_GROUND_ON_SCREEN = 0.9   # where the ground line sits on screen in a long wide shot
LONG_MID_ZOOM = 1.8          # every other long scene cuts to a medium shot of its lead half way through
LONG_FIGURE_H = 0.44         # standing long-format figure height in stage units at scale 1 (measured on B1 frames)
LONG_MID_HEAD_ON_SCREEN = 0.14
LONG_MID_MIN_DUR = 5.0
LONG_GROUP_MARGIN = 0.1


WALK_STOP_GAP = 0.1  # a walk "to" a thing stops about this far short of it (the runtime's stand-off, roughly)


def lead_x_at(scene: dict, ref: str, t: float) -> float | None:
    """Where a figure stands at time t after the walks, runs, entrances and steps back before t (stage x)."""
    c = next((c for c in scene.get("characters", []) or [] if c.get("ref") == ref), None)
    if c is None:
        return None
    x = float(c.get("x", 0.5) or 0.5)
    right = c.get("facing", "right") != "left"
    where = {str(o.get("ref")): float(o.get("x", 0.5) or 0.5)
             for o in (scene.get("props", []) or []) + (scene.get("characters", []) or []) if o.get("x") is not None}
    for e in sorted(scene.get("animation_events", []) or [], key=lambda e: float(e.get("start", 0) or 0)):
        t0 = float(e.get("start", 0) or 0)
        if e.get("target") != ref or t0 >= t:
            continue
        a, p = e.get("action"), e.get("params") or {}
        if a in ("walk_to", "run_to", "enter"):
            x0 = x
            if a != "enter" and p.get("to") in where:
                tx = where[p["to"]]
                x = tx - WALK_STOP_GAP * (1 if tx > x0 else -1)
            elif isinstance(p.get("x"), (int, float)):
                x = float(p["x"])
            if x != x0:
                right = x > x0
        elif a == "step_back":
            x -= float(p.get("distance", 0.045)) * (1 if right else -1)
        elif a == "turn" and p.get("facing") in ("left", "right"):
            right = p["facing"] == "right"
    return x


# Laundry token Short 2026-12-13, judge: "repetitive character poses, specifically the hand-to-chin thinking pose".
# Motion rules each pick a gesture scene by scene, so across a Short the same few came back: think in 4 scenes, shrug
# in 4, two step-backs in 5. A gesture appears in at most GESTURE_MAX_SCENES scenes and once per scene; the rest
# become the least used gesture that fits, or a look.
GESTURES = {"think", "shrug", "step_back", "cower", "slump", "nod", "shake_head", "lean_in", "freeze", "tremble"}
GESTURE_POOL = ["nod", "lean_in", "shake_head", "shrug", "think", "step_back"]
GESTURE_MAX_SCENES = 2


def vary_gestures(scenes: list[dict]) -> int:
    used: dict[str, int] = {}
    changed = 0
    for sc in scenes:
        cast = {c.get("ref"): c for c in sc.get("characters", []) or []}
        here: set[str] = {c.get("pose") for c in cast.values() if c.get("pose") in GESTURES}
        for e in sorted(sc.get("animation_events", []) or [], key=lambda e: float(e.get("start", 0) or 0)):
            a = e.get("action")
            if a not in GESTURES or e.get("target") not in cast:
                continue
            if a in here or used.get(a, 0) >= GESTURE_MAX_SCENES:
                fit = fitting_poses(sc, cast[e["target"]], [g for g in GESTURE_POOL if g not in here
                                                             and used.get(g, 0) < GESTURE_MAX_SCENES])
                new = min(fit, key=lambda g: (used.get(g, 0), GESTURE_POOL.index(g))) if fit else "look"
                e["action"] = new
                if new == "look":
                    e["params"] = {k: v for k, v in (e.get("params") or {}).items() if k in ("target_ref", "hold")}
                changed += 1
                a = new
            if a in GESTURES:
                here.add(a)
        for g in here:
            used[g] = used.get(g, 0) + 1
    return changed


# Judge 2026-12-12/13: "the same stiff pose (hand to head) in almost every frame", "repeats the same 2-3 poses".
# vary_gestures spreads the gestures events play; a person's resting pose is what the frame holds, so it is spread
# too: one resting pose for one person in at most BASE_POSE_MAX scenes, then a sibling pose that says the same thing.
BASE_POSE_MAX = 2
POSE_FAMILIES = [
    ["think", "lean_in", "shrug", "idle"],
    ["cautious", "freeze", "step_back", "cower", "crouch"],
    ["talk", "shrug", "lean_in", "idle", "point"],
    ["determined", "stand", "lean_in"],
    ["slump", "think", "idle"],
    ["stand", "idle", "lean_in", "shrug"],
]


def vary_base_poses(scenes: list[dict]) -> int:
    used: dict[tuple[str, str], int] = {}
    changed = 0
    for sc in scenes:
        for c in sc.get("characters", []) or []:
            pose, cid = str(c.get("pose") or ""), str(c.get("character_id") or "")
            fam = next((f for f in POSE_FAMILIES if f[0] == pose), None) \
                or next((f for f in POSE_FAMILIES if pose in f), None)
            if not fam or c.get("in_vehicle") or not c.get("visible", True):
                continue
            if used.get((cid, pose), 0) >= BASE_POSE_MAX:
                alts = fitting_poses(sc, c, [p for p in fam if p != pose and p != "crouch"])
                if alts:
                    pose = min(alts, key=lambda p: (used.get((cid, p), 0), fam.index(p)))
                    c["pose"] = pose
                    changed += 1
            used[(cid, pose)] = used.get((cid, pose), 0) + 1
    return changed


def camera_zoom_at(scene: dict, t: float) -> float:
    """The extra zoom the scene's camera move adds at time t (see SceneRuntime._compile_camera)."""
    cam = scene.get("camera") or {}
    mv, k = cam.get("move", "static"), float(cam.get("intensity", 0.06) or 0.06)
    u = min(1.0, max(0.0, t / max(1e-6, float(scene.get("duration", 1) or 1))))
    if mv == "push_in":
        return 1.0 + k * u
    if mv == "pull_out":
        return 1.0 + k * (1 - u)
    if mv in ("pan_left", "pan_right", "tilt_up", "tilt_down"):
        return 1.0 + k
    if mv == "drift":
        return 1.0 + k * 0.5
    return 1.03 if mv == "shake" else 1.0


# Tip Short 2026-12-13: "Next Friday, the place is packed" over an empty restaurant (the painter is told never to paint
# people, since painted people can't move). A public place the lines call full gets a few people of its own, further
# back than the cast, in that scene and the following scenes at the same place, until a line empties it.
CROWD = re.compile(r"\b(packed|crowded|crowds?|bustling|full house|queues?|lines? (?:of people|out the door)|diners|"
                   r"customers|shoppers|commuters|passengers|regulars|fans|spectators|the (?:whole )?room (?:turns|looks))\b", re.I)
EMPTIED = re.compile(r"\b(empty|deserted|quiet(?:ly)? (?:room|street|place)|alone|nobody|no one|closing time|closed)\b", re.I)
PRIVATE_PLACE = re.compile(r"\b(home|house|bedroom|bathroom|apartment|flat|living room|nursery|garage|attic|basement)\b", re.I)
CROWD_SLOTS = (0.12, 0.88, 0.27, 0.73)
CROWD_DEPTHS = (0.62, 0.55)
CROWD_POSES = ("talk", "stand", "hold")
CROWD_MAX_CAST = 2


def _place_word(sc: dict) -> str:
    bg = sc.get("background") or {}
    words = re.findall(r"[a-z]+", str(bg.get("location") or bg.get("template") or "").lower())
    return words[0] if words else ""


def populate_places(scenes: list[dict], narration: dict[str, str] | None) -> list[str]:
    narration = narration or {}
    notes, busy = [], set()
    for sc in scenes:
        text = " ".join(narration.get(sid, "") for sid in sc.get("narration_segment_ids") or [])
        place = _place_word(sc)
        loc = str((sc.get("background") or {}).get("location") or "")
        if EMPTIED.search(text):
            busy.discard(place)
        if CROWD.search(text) and place and not PRIVATE_PLACE.search(loc):
            busy.add(place)
        if place not in busy:
            continue
        cast = [c for c in sc.get("characters", []) or [] if c.get("visible", True)]
        if not cast or len(cast) > CROWD_MAX_CAST or any(c.get("in_vehicle") for c in cast) \
                or any(str(c.get("ref", "")).startswith("crowd_") for c in sc.get("characters", []) or []):
            continue
        taken = [float(c.get("x", 0.5)) for c in cast]
        n = 0
        for x in CROWD_SLOTS:
            if n == 2:
                break
            if min(abs(x - t) for t in taken) < 0.2:
                continue
            sc["characters"].append({"ref": f"crowd_{n + 1}", "character_id": f"crowd_{n + 1}", "x": x, "y": None,
                                     "scale": 1.0, "depth": CROWD_DEPTHS[n], "facing": "right" if x < 0.5 else "left",
                                     "pose": CROWD_POSES[(len(notes) + n) % len(CROWD_POSES)], "expression": "neutral",
                                     "visible": True, "layer": 0, "talking": False, "predrawn": False, "wears": "",
                                     "in_vehicle": None})
            taken.append(x)
            n += 1
        if n:
            notes.append(f"{sc.get('scene_id')}: {n} people at the {place}")
    return notes

def follow_walks(scene: dict) -> None:
    """2026-12-13 parking meter Short: a close shot framed where the woman stood when the scene began, after she had
    walked across the shop, so she was cut in half at the frame edge. Every closer shot is checked against where the
    lead is when it starts and when it ends: the face stays in, and an insert leaves the lead wholly in or out."""
    from ..styles.cartoon.camera_rules import keep_head_in_width, no_half_face
    lead = next((c for c in scene.get("characters", []) or [] if c.get("visible", True) and not c.get("in_vehicle")), None)
    shots = scene.get("shots") or []
    if lead is None or not shots:
        return
    dur = float(scene.get("duration", 0) or 0)
    for k, sh in enumerate(shots):
        if float(sh.get("zoom", 1.0) or 1.0) <= 1.05:
            continue
        t0 = float(sh.get("start", 0) or 0)
        t1 = float(shots[k + 1].get("start", dur)) if k + 1 < len(shots) else dur
        for t in (t0 + 0.05, max(t0 + 0.05, t1 - 0.05)):
            x = lead_x_at(scene, lead["ref"], t)
            if x is None:
                continue
            # the scene's own camera move zooms about the frame centre on top of the shot: check at the zoom seen
            z, kc = float(sh.get("zoom", 1.0) or 1.0), camera_zoom_at(scene, t)
            probe = dict(sh, zoom=z * kc)
            (no_half_face if sh.get("label") == "insert" else keep_head_in_width)(probe, x)
            half = 0.5 / z
            sh["focus_x"] = round(min(1 - half, max(half, float(probe["focus_x"]))), 3)
            if float(probe["zoom"]) < z * kc - 1e-6:  # it had to widen to fit
                sh["zoom"] = round(max(1.0, float(probe["zoom"]) / kc), 3)


def long_layout(scene: dict, ground_y: float, index: int = 0) -> dict:
    """Frame a long (16:9) scene that has no shots of its own: a wide shot that fits everyone and every prop in it,
    and, on alternate scenes long enough to hold it, a cut to a medium shot of the lead."""
    if scene.get("shots"):
        return scene
    vis = [c for c in scene.get("characters", []) or [] if c.get("visible", True)]
    xs = [float(c.get("x", 0.5)) for c in vis]
    xs += [float(q.get("x", 0.5)) for q in scene.get("props", []) or []
           if q.get("visible", True) and q.get("layer") != "background" and not q.get("held_by") and q.get("x") is not None]
    if not xs:
        return scene
    cam = scene.setdefault("camera", {})
    cam.pop("zoom", None)
    moving = str(cam.get("move", "static")) not in ("static", "shake", "")
    k = 1.0 + float(cam.get("intensity") or 0.04) if moving else 1.0
    lo, hi = min(xs) - LONG_GROUP_MARGIN, max(xs) + LONG_GROUP_MARGIN
    z = max(1.0, min(LONG_WIDE_ZOOM, int(1000 / (max(1e-6, hi - lo) * k)) / 1000))
    half = 0.5 / z
    mid = (lo + hi) / 2
    fx = round(min(1 - half, max(half, mid)), 3) if half < 0.5 else 0.5
    fy = round(min(0.6, max(0.36, ground_y - (LONG_GROUND_ON_SCREEN - 0.5) / z)), 3)
    shots = [{"start": 0.0, "zoom": z, "focus_x": fx, "focus_y": fy, "label": "wide"}]
    dur = float(scene.get("duration") or 0)
    if vis and index % 2 == 1 and dur >= LONG_MID_MIN_DUR:
        cam["move"] = "static"  # the cut is the movement; a drift across it reads as a wobble
        c = vis[0]
        gy = float(c["y"]) if c.get("y") is not None else ground_y
        cut = round(dur * 0.5, 2)
        shots.append({"start": cut, "zoom": LONG_MID_ZOOM, "label": "medium",
                      "focus_x": round(min(1 - 0.5 / LONG_MID_ZOOM, max(0.5 / LONG_MID_ZOOM, float(c.get("x", 0.5)) + 0.08)), 3),
                      "focus_y": round(gy - LONG_FIGURE_H * float(c.get("scale", 1.0)) + (0.5 - LONG_MID_HEAD_ON_SCREEN) / LONG_MID_ZOOM, 3)})
        # words placed for the wide frame would sit on the face or off the edge in the medium shot
        late = []
        for t in scene.get("texts", []) or []:
            if float(t.get("start", 0)) >= cut - 0.4:
                late.append(t)
            elif t.get("end") is None or float(t["end"]) > cut:
                t["end"] = cut
        scene["texts"] = [t for t in scene.get("texts", []) or [] if t not in late]
    scene["shots"] = shots
    return scene
SPLIT_MIN_SEGMENTS = 3   # a Shorts scene carrying this many narration lines is one picture held too long
SPLIT_MIN_WORDS = 22


def split_long_scenes(scenes: list[dict], narration: dict[str, str]) -> list[str]:
    """A scene the model gave three or more narration lines holds one staging for ten seconds or more (the judge's
    "last four frames are the same shot"). Cut it in two at a line break: the second half keeps the cast and the
    objects already shown, drops the on-screen text (the captions carry the words) and gets its own beat, framing
    and motion from the layout rules that run after. Scenes are renumbered."""
    out, notes, queue = [], [], list(scenes)
    while queue:
        sc = queue.pop(0)
        ids = list(sc.get("narration_segment_ids") or [])
        words = [len(str(narration.get(i, "")).split()) for i in ids]
        if len(ids) < SPLIT_MIN_SEGMENTS or sum(words) < SPLIT_MIN_WORDS or sc.get("opening") or sc.get("duration_locked"):
            out.append(sc)
            continue
        total, run, cut = sum(words), 0, 1
        for k in range(1, len(ids)):  # the line break nearest the middle of the spoken words
            run += words[k - 1]
            if abs(run - total / 2) < abs(sum(words[:cut]) - total / 2):
                cut = k
        frac = sum(words[:cut]) / total
        dur = float(sc.get("duration") or 6.0)
        d1 = max(1.0, round(dur * frac, 2))
        d2 = max(1.0, round(dur - d1, 2))
        a, b = copy.deepcopy(sc), copy.deepcopy(sc)
        a["narration_segment_ids"], a["duration"] = ids[:cut], d1
        b["narration_segment_ids"], b["duration"] = ids[cut:], d2
        evs = sc.get("animation_events") or []
        a["animation_events"] = [e for e in evs if float(e.get("start", 0)) < d1 - 0.1]
        shown = {e.get("target") for e in a["animation_events"] if e.get("action") in ("enter", "prop_reveal", "draw_on", "text_reveal")}
        reveals = ("enter", "prop_reveal", "draw_on", "text_reveal")
        # the motion rules give the second half its own beat; only reveals still due in it come along
        b["animation_events"] = [{**e, "start": round(max(0.2, float(e.get("start", 0)) - d1), 2)} for e in evs
                                 if e.get("action") in reveals and float(e.get("start", 0)) >= d1 - 0.1
                                 and e.get("target") not in {t.get("ref") for t in sc.get("texts", [])}]
        for el in b.get("characters", []) + b.get("props", []):
            if el.get("ref") in shown:
                el["visible"] = True
        b["texts"] = []
        b["shots"] = []
        b.pop("transition", None)
        b["summary"] = (str(sc.get("summary") or "") + " (continued)").strip()
        queue[:0] = [a, b]  # a half can still be long (five or more lines)
        notes.append(f"{sc.get('scene_id')}: {len(ids)} narration lines held one picture; split after line {cut}")
    if notes:
        for i, sc in enumerate(out, 1):
            sc["sequence"], sc["scene_id"] = i, f"scene_{i:03d}"
        scenes[:] = out
    return notes


SHORT_MAX_PLACES = 4


def follow_unnamed_places(scenes: list[dict], narration: dict[str, str] | None, templates: list[str]) -> list[str]:
    """Sandcastle Short 2026-12-13: scenes 1-18 stayed on the beach, then the model left the place's name empty for
    the last ten and picked a living room, a street, a classroom, a shop and a bedroom while the lines were still
    about the castle on the sand. A scene whose place has no name is where the story already is, unless its own line
    names a place."""
    narration = narration or {}
    notes = []
    named = [bool(str((sc.get("background") or {}).get("location") or "").strip()) for sc in scenes]
    if not any(named):
        return notes
    for i, sc in enumerate(scenes):
        if named[i]:
            continue
        bg = sc.setdefault("background", {})
        text = " ".join(narration.get(sid, "") for sid in sc.get("narration_segment_ids") or [])
        hit = narration_place(text, templates)
        if hit:
            bg["template"], bg["location"] = hit
            notes.append(f"{sc.get('scene_id')}: unnamed place -> the line's {hit[0]}")
        else:
            j = next((j for j in range(i - 1, -1, -1) if named[j]), None)
            if j is None:
                j = next(j for j in range(i + 1, len(scenes)) if named[j])
            src = scenes[j].get("background") or {}
            for k in ("template", "location", "view", "time_of_day", "weather"):
                if k in src:
                    bg[k] = src[k]
            notes.append(f"{sc.get('scene_id')}: unnamed place -> stays at '{bg.get('location')}'")
        named[i] = True
    return notes


HOUSE_ONLY = {"tv", "bed", "washing_machine", "printer", "presentation_board", "elevator_panel"}
INDOOR_TEMPLATES = {"blank", "room", "bedroom", "kitchen", "office", "classroom", "hallway", "lab", "store", "basement",
                    "elevator", "stairwell", "parking", "cafe", "restaurant", "gym", "hospital", "library"}


def indoor_things_inside(scenes: list[dict]) -> list[str]:
    """Sandcastle Short 2026-12-13: "follow for more money basics" stood a television on the grass. Things that only
    live indoors (a TV, a bed, a washing machine) are dropped from outdoor places."""
    notes = []
    for sc in scenes:
        tmpl = str((sc.get("background") or {}).get("template") or "")
        if not tmpl or tmpl in INDOOR_TEMPLATES:
            continue
        gone = {p.get("ref") for p in sc.get("props", []) or [] if p.get("prop_id") in HOUSE_ONLY and not p.get("held_by")}
        if gone:
            sc["props"] = [p for p in sc["props"] if p.get("ref") not in gone]
            sc["animation_events"] = [e for e in sc.get("animation_events", []) or [] if e.get("target") not in gone]
            notes.append(f"{sc.get('scene_id')}: indoor thing dropped from {tmpl}")
    return notes


CALM_DROP = {"shadow_figure", "eye"}


def calm_threats(scenes: list[dict]) -> list[str]:
    """Sandcastle Short 2026-12-13: "a gull cries overhead, shadow crossing walls" put a tall dark figure next to the
    girl in a money story. A thriller's lurking figure and watching eye belong only to tense stories."""
    notes = []
    for sc in scenes:
        keep = [p for p in sc.get("props", []) or [] if p.get("prop_id") not in CALM_DROP]
        if len(keep) != len(sc.get("props", []) or []):
            gone = {p.get("ref") for p in sc["props"]} - {p.get("ref") for p in keep}
            sc["props"] = keep
            sc["animation_events"] = [e for e in sc.get("animation_events", []) or [] if e.get("target") not in gone]
            notes.append(f"{sc.get('scene_id')}: threat figure dropped from a calm story")
    return notes


MOVES = re.compile(r"\b(walk\w*|run\w*|ran|driv\w*|drove|head(?:s|ed|ing)? (?:to|for|home|out|back)|go(?:es|ing)? (?:to|home|out|back)|"
                   r"went|arriv\w*|leav\w*|left|enter\w*|step(?:s|ped)? (?:out|outside|inside|in)|back home|get(?:s)? home|"
                   r"later|next (?:day|morning|week|night)|that (?:night|evening)|tomorrow|morning|meanwhile|across town)\b", re.I)


def stay_unless_moved(scenes: list[dict], narration: dict[str, str] | None, templates: list[str]) -> list[str]:
    """Swing Set Short 2026-12-13: the lines never left the swing set, but the model moved the story to "the edge of
    the forest" and then "the road beside the field", and she stood in the middle of a road. In a Short the story
    stays where it is unless the line names a new place or says someone goes somewhere or time moves on."""
    narration = narration or {}
    notes = []
    for i in range(1, len(scenes)):
        prev, bg = scenes[i - 1].get("background") or {}, scenes[i].setdefault("background", {})
        if bg.get("template") == prev.get("template"):
            continue  # another view of the same kind of place (the bed, the window) is variety, not a jump
        text = " ".join(narration.get(sid, "") for sid in scenes[i].get("narration_segment_ids") or [])
        if not text or narration_place(text, templates) or MOVES.search(text):
            continue
        old = bg.get("location")
        for k in ("template", "location", "view", "time_of_day", "weather"):
            if k in prev:
                bg[k] = prev[k]
            else:
                bg.pop(k, None)
        notes.append(f"{scenes[i].get('scene_id')}: stays at '{bg.get('location')}' (the line goes nowhere; was '{old}')")
    return notes


def fold_stray_places(scenes: list[dict], max_places: int = SHORT_MAX_PLACES) -> list[str]:
    """A Short stays in a few places. Judge 2026-12-12 on "The Rooftop Water Tank Rule": the story jumped from a
    balcony to a hallway, a lobby, back to the balcony and out to a street, eight places in twelve scenes, and
    read as disjointed (and every place is one more painting). While a Short has more than `max_places` places,
    a place seen in only one scene is folded into the place of the scene before it (the first scene: the one after)."""
    def key(sc: dict) -> str:
        return str((sc.get("background") or {}).get("location") or "").strip().lower()

    notes: list[str] = []
    for _ in range(len(scenes)):
        counts: dict[str, int] = {}
        for sc in scenes:
            counts[key(sc)] = counts.get(key(sc), 0) + 1
        if len(counts) <= max_places:
            break
        i = next((i for i, sc in enumerate(scenes) if counts[key(sc)] == 1 and len(scenes) > 1), None)
        if i is None:
            break
        src = scenes[i - 1] if i > 0 else scenes[1]
        old = key(scenes[i])
        bg = dict(scenes[i].get("background") or {})
        for k in ("template", "location", "view", "time_of_day", "weather"):
            if k in (src.get("background") or {}):
                bg[k] = src["background"][k]
        scenes[i]["background"] = bg
        notes.append(f"{scenes[i].get('scene_id')}: '{old}' folded into '{key(scenes[i])}'")
    return notes


def finish(storyboard: dict, style_id: str, fmt: str, setup: str | None = None, payoff: str | None = None,
           narration: dict[str, str] | None = None) -> dict:
    """Apply opening + motion density + shot planning; validate; measure motion. Returns new dict + report.
    `narration` (segment id -> text) lets styles with `drop_spoken_text` remove texts the captions already show."""
    st = get_style(style_id)
    sb = copy.deepcopy(storyboard)
    scenes = sb["scenes"]
    if narration and fmt == "short" and not getattr(st.traits, "canvas_continuation", False):
        split_long_scenes(scenes, narration)
    if scenes and (setup or payoff):
        st.build_opening(scenes[0], fmt, setup or "", payoff or "")
    # long videos burn captions too: a text that repeats the spoken line is noise in either format
    if narration and getattr(st.traits, "drop_spoken_text", False):
        for sc in scenes:
            drop_spoken_texts(sc, narration)
    if fmt == "long" and not getattr(st.traits, "canvas_continuation", False):
        # captions carry the sentence; a headline that is the sentence again stacked a second copy on the picture
        for sc in scenes:
            sc["texts"] = [t for t in sc.get("texts", []) or [] if str(t.get("ref", "")).startswith("open_")
                           or (len(str(t.get("text", "")).split()) <= LONG_MAX_TEXT_WORDS
                               and not str(t.get("text", "")).rstrip().endswith(("...", "\u2026")))]
    if not getattr(st.traits, "canvas_continuation", False):
        for sc in scenes:
            keep_figure_texts(sc)
        texts_once(scenes)
        fill_void_places(scenes, narration, [t for t in st.background_templates() if t != "blank"])
        follow_unnamed_places(scenes, narration, [t for t in st.background_templates() if t != "blank"])
        if fmt == "short":
            stay_unless_moved(scenes, narration, [t for t in st.background_templates() if t != "blank"])
            fold_stray_places(scenes)
        tense = bool(narration) and story_tone(narration) == "tense"
        if not tense:
            calm_threats(scenes)
        indoor_things_inside(scenes)
        no_clones(scenes, tense)
        people_in_every_scene(scenes, tense)
        cap_repeated_props(scenes, narration)
        own_outfits(scenes, narration)
        hand_loose_props(scenes)  # the model's own props first: they get the free hand
        show_named_props(scenes, narration, st.ground_y(fmt))
        place_landmarks(scenes, narration, st.ground_y(fmt))
        no_litter(scenes, st.ground_y(fmt))
        lay_tools_down(scenes)
    cap_prop_sizes(scenes)
    hang_wall_props(scenes, st.ground_y(fmt))
    st.link_scenes(scenes, fmt)
    if scenes and fmt == "short":
        hook_on_first_frame(scenes[0], st)  # after linking: a fresh canvas resets kept ink
    poses = getattr(st, "poses", None)
    poses = poses() if callable(poses) else poses
    poses = set(poses) if isinstance(poses, (dict, list, set)) else None
    profile = getattr(st.traits, "rule_profile", "")
    if narration and (profile == "thriller" or (profile == "auto" and story_tone(narration) == "tense")):
        lay_down_leads(scenes, narration, poses)
        tense_leads(scenes, narration, poses)
    if narration and profile in ("thriller", "auto"):
        atmosphere_beats(scenes, narration)  # a room that shudders shakes in any story
    if narration and getattr(st.traits, "weather", True):
        weather_beats(scenes, narration)
    if narration:
        expression_beats(scenes, narration, set(st.expressions()) if hasattr(st, "expressions") else set())
    prev_pose = None
    for i, sc in enumerate(scenes):
        if fmt == "short":
            # layout first: dropped texts open still windows that motion density must then fill
            shorts_layout(sc, st.ground_y(fmt), index=i, poses=poses, prev_pose=prev_pose,
                          text_top=getattr(st.traits, "shorts_text_top", SHORTS_TEXT_MIN_Y),
                          fixed_camera=getattr(st.traits, "fixed_camera", False))
            if i == 0 and not getattr(st.traits, "fixed_camera", False):
                hook_opening(sc, st.ground_y(fmt))
            first = next((c for c in sc.get("characters", []) if c.get("visible", True)), None)
            prev_pose = first.get("pose") if first else prev_pose
            second_beat(sc, poses, index=i)
        if not getattr(st.traits, "canvas_continuation", False) and (poses is None or "drive" in poses):
            seat_drivers([sc], narration, fmt, st.ground_y(fmt))  # last of the layout rules: the car and its seat win
        st.ensure_motion_density(sc, fmt)
        if fmt == "short" and not getattr(st.traits, "fixed_camera", False) \
                and not getattr(st.traits, "canvas_continuation", False):
            follow_walks(sc)
    if fmt == "short" and not getattr(st.traits, "canvas_continuation", False):
        vary_gestures(scenes)
    if not getattr(st.traits, "canvas_continuation", False):
        vary_base_poses(scenes)
    if not getattr(st.traits, "canvas_continuation", False) and (poses is None or "talk" in poses):
        populate_places(scenes, narration)  # after spacing and seating: the crowd stands clear of the cast
    st.finish_film(scenes, fmt)
    if fmt == "long" and not getattr(st.traits, "fixed_camera", False) \
            and not getattr(st.traits, "canvas_continuation", False):
        for i, sc in enumerate(scenes):
            long_layout(sc, st.ground_y(fmt), index=i)
    for sc in scenes:
        prune_dangling_events(sc)  # layout or spoken-text rules may have removed what an event pointed at
    model = validate(sb)
    sb = model.model_dump()
    report = {"scenes": []}
    for sc in sb["scenes"]:
        issues = st.validate_scene(sc, fmt)
        mr = motion_report(sc, st.count_text_as_motion, st.max_static_seconds)
        report["scenes"].append({"scene_id": sc["scene_id"], "issues": issues, "motion": mr})
    report["ok"] = all(not any(i["level"] == "error" for i in s["issues"]) for s in report["scenes"])
    return {"storyboard": sb, "report": report}
