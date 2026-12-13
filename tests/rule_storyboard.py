"""A plain, deterministic storyboard drawn from a script, for tests only.

The software has no offline storyboard: the agency's AI storyboard is asked twice and a video stops when it fails
(owner, 2026-12-13). Tests still need storyboards with no model behind them, so the old rule draft lives here."""
from __future__ import annotations

import hashlib

from backend.audio.narration import estimate_duration, strip_tags
from backend.assets.prop_geometry import PROPS
from backend.rendering.mood import story_tone
import re

from backend.storyboard.builder import (NEGATED_SWAP, NEGATION, SHORTS_POSES, VERB_ACTIONS, _pick, _verb_re,
                                        _word_re, explainer_scale, ground_places, sanitize, validate, vary_places)
from backend.storyboard.places import PLACE_NOUNS
from backend.storyboard.schema import SCHEMA_VERSION
from backend.styles.registry import get_style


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


# a neutral line still gets its own body language, never the last scene's
EXPLAINER_NEUTRAL_POSES = ["talk", "think", "point", "lean_in", "shrug"]


def explainer_mood(text: str, avail, prev: str | None = None) -> str:
    """The feeling a teaching line plays, from its words. A second hit replaces a repeat of the last scene's feeling."""
    low = text.lower()
    hits = [m for m, rx in EXPLAINER_MOODS if m in avail and rx.search(low)]
    if not hits:
        return "neutral"
    return next((m for m in hits if m != prev), hits[0])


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


THREATS = ["shadow_figure", "footprints", "eye"]  # thriller profile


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
    thriller = story_tone([s.get("text", "") for s in script["segments"]]) == "tense"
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
        tod = "night" if thriller else st.traits.default_time_of_day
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
