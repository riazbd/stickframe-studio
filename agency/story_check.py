"""Story check: a free model reads the finished script as a viewer would hear it, before any picture is made.

The visual judge only sees frames. A script with a physics lecture in the middle of a ghost story, lines that sound
deep and say nothing, and a twist with no set-up ("mirror reflects an older you") went out on 2026-12-12 and the owner
called it unwatchable. Nothing checked whether the story made sense. Now every script must pass this first.
The model's answer is untrusted data: parsed as JSON and clamped, never followed.
"""
from __future__ import annotations

PASS_AVG = 7.0   # the average must reach this
PASS_EACH = 6.0  # and no single score may fall below this (measured 2026-12-12: the vent script scored 4.2, the
                 # channel's two best published Shorts 7.5 with a lowest score of 6)
KEYS = ("sense", "plain", "one_story", "payoff", "hook", "believable")

PROMPT = """You are a tough head writer for a YouTube channel that makes animated {kind}. Read this narration the way a
normal viewer hears it once, at normal speed, with no chance to rewind. Channel topic: {topic}.

NARRATION:
\"\"\"{text}\"\"\"

Score each 1-10, strictly. 10 = a story people retell to friends. 5 = forgettable. 3 = confusing or embarrassing.
- sense: does every line follow from the one before? Could a viewer retell what happened in two sentences? Twists must
  be set up earlier, not appear from nowhere.
- plain: is it said in plain spoken words a 12-year-old understands? Lines that sound poetic but say nothing
  ("your breath rides invisible ripples into darkness"), jargon, or numbers nobody needs score low. A Short that
  makes the viewer follow arithmetic (fractions of a cent, per-second rates, running totals) scores 5 at most.
- one_story: does it stay one story in one tone? A science lecture or fact dump dropped into a story, or a jump to an
  unrelated place or idea, scores low.
- payoff: does the ending land: a clear result, lesson or twist that pays off the opening? When the ending gives
  advice, the advice must really fix the problem the story showed: a tip that only notices a cost ("spot the fee"
  when the fee is still paid) does not save anything, so payoff is 4 at most and it is named as a problem.
- hook: would the first line make someone stop scrolling?
- believable: are the facts and rules real and fairly stated? Made-up science, fake numbers or claims dressed up as
  fact score low. A story that is openly fiction is fine if it does not pretend to be science. Check every price,
  amount and comparison against everyday life (what things really cost, how long things take): one that a viewer
  would laugh at ("60 cents is a cheap dinner for two") makes believable 4 at most, and name it as a problem.
Then list the biggest problems (max 4, each naming the line) and how to fix them (max 4).
Return JSON only: {{"sense":n,"plain":n,"one_story":n,"payoff":n,"hook":n,"believable":n,"problems":["..."],"fixes":["..."]}}"""


def _clamp(d: dict) -> dict:
    out = {}
    for k in KEYS:
        try:
            out[k] = max(1.0, min(10.0, float(d.get(k, 0))))
        except (TypeError, ValueError):
            out[k] = 1.0
    out["problems"] = [str(p)[:240] for p in (d.get("problems") or []) if str(p).strip()][:4]
    out["fixes"] = [str(p)[:240] for p in (d.get("fixes") or []) if str(p).strip()][:4]
    return out


def script_text(doc: dict) -> str:
    return " ".join(str(s.get("text", "")).strip() for s in doc.get("segments") or [])


def review(ask_json, doc: dict, topic: str, fmt: str = "short") -> dict:
    """{"verdict": "pass"|"fail"|"unchecked", scores..., "problems", "fixes"}. ask_json(prompt, max_tokens) -> dict."""
    text = script_text(doc)
    if len(text) > 12000:  # long videos: the opening, a middle stretch and the ending carry the story's shape
        text = text[:5000] + " [...] " + text[len(text) // 2 - 1500:len(text) // 2 + 1500] + " [...] " + text[-3500:]
    kind = "long-form videos" if fmt == "long" else "Shorts"
    try:
        d = ask_json(PROMPT.format(kind=kind, topic=str(topic)[:200], text=text), 1500)
    except Exception as e:  # noqa: BLE001 - no free model answered
        return {"verdict": "unchecked", "reason": str(e)[:200]}
    if not isinstance(d, dict):
        return {"verdict": "unchecked", "reason": "no JSON"}
    s = _clamp(d)
    s["score"] = round(sum(s[k] for k in KEYS) / len(KEYS), 2)
    s["verdict"] = "pass" if s["score"] >= PASS_AVG and min(s[k] for k in KEYS) >= PASS_EACH else "fail"
    return s


REJECT_MARK = "\n\nA HEAD WRITER REJECTED THE LAST DRAFT OF THIS EPISODE."
NOTES_MAX = 4000


def notes_for_rewrite(prev_notes: str, verdict: dict) -> str:
    """The next draft hears why the last one failed (in our words around the model's list, which stays data).
    2026-12-13: each failure was appended and the notes cut to their last 4000 characters, so by the third draft
    the channel's own brief at the top was gone and three old rejections disagreed with each other; two long videos
    and three Shorts failed all four drafts that day. Now the brief stays whole and only the latest rejection
    follows it."""
    probs = "; ".join(verdict.get("problems") or [])[:900]
    fixes = "; ".join(verdict.get("fixes") or [])[:900]
    add = (REJECT_MARK + " Write a new one in plain spoken words, one clear "
           "story in one tone, every line following from the one before, real facts only, an ending that pays off "
           f"the opening. Their notes on the old draft: {probs}. Their suggestions: {fixes}.")
    base = str(prev_notes or "").split(REJECT_MARK)[0]
    return base[: max(0, NOTES_MAX - len(add))] + add


PATCH_MIN = 5.5   # a draft this close gets its flagged lines rewritten in place instead of being thrown away
PATCH_MAX_EDITS = 8

PATCH_PROMPT = """You are the head writer fixing a narration for an animated {kind}. Channel topic: {topic}.
Below are its numbered lines. A reviewer found these problems: {probs}
Their suggestions: {fixes}

Fix the problems by rewriting only the lines that cause them (at most {n} lines). Keep every other line as it is,
keep the same story, characters and ending, and keep each new line about as long as the old one. Each new line is
something the narrator SAYS out loud in plain words, never a description of what is on screen, and never
mentions cameras, cuts, shots, edits or the word metaphor. Use only real facts
and believable everyday prices.

LINES:
{lines}

Return JSON only: {{"edits":[{{"line":number,"text":"new line"}}]}}"""


def patch_lines(ask_json, doc: dict, verdict: dict, topic: str, fmt: str = "short", is_stage=None) -> dict | None:
    """A copy of doc with the lines the reviewer flagged rewritten, or None when the model gave nothing usable.
    2026-12-13: drafts scoring 7.17 and 7.33 were thrown away for one or two bad lines and the next fresh draft
    scored lower, so whole videos were lost. The model's edits are untrusted text: only line numbers that exist are
    used, each new line is clamped, and a line that reads as a stage direction is ignored."""
    segs = doc.get("segments") or []
    if not segs:
        return None
    numbered = "\n".join(f"{i + 1}. {str(s.get('text', '')).strip()}" for i, s in enumerate(segs))
    if len(numbered) > 14000:
        return None
    kind = "long-form video" if fmt == "long" else "Short"
    try:
        d = ask_json(PATCH_PROMPT.format(kind=kind, topic=str(topic)[:200], n=PATCH_MAX_EDITS, lines=numbered,
                                         probs="; ".join(verdict.get("problems") or [])[:1200],
                                         fixes="; ".join(verdict.get("fixes") or [])[:1200]), 2500)
    except Exception:  # noqa: BLE001 - no free model answered
        return None
    edits = d.get("edits") if isinstance(d, dict) else None
    if not isinstance(edits, list):
        return None
    import copy
    out = copy.deepcopy(doc)
    done = 0
    for e in edits[:PATCH_MAX_EDITS]:
        if not isinstance(e, dict):
            continue
        try:
            i = int(e.get("line")) - 1
        except (TypeError, ValueError):
            continue
        new = " ".join(str(e.get("text") or "").split())[:400]
        if not (0 <= i < len(segs)) or not new or (is_stage and is_stage(new)):
            continue
        old = str(out["segments"][i].get("text", ""))
        if new == old.strip() or len(new.split()) > 3 * max(4, len(old.split())):
            continue
        out["segments"][i]["text"] = new
        done += 1
    return out if done else None
