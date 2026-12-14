"""Content engine: topic ideas (scored) and scripts, generated through the free-only router.

Model output is untrusted: it is parsed with bounded repair, validated with pydantic and
checked locally. If no provider can produce valid output the call fails with the reasons -
nothing is invented to fill the gap.
"""
from __future__ import annotations

import contextvars
import json
import re

from pydantic import ValidationError

from ..audio.narration import strip_tags
from ..config.settings import FORMATS
from ..core.paths import PROMPTS_DIR
from ..providers.base import ChatRequest
from ..providers.model_catalog import GEMINI_AUDIO_TAGS
from ..providers.service import AllProvidersFailed, complete
from ..styles.registry import get_style
from .jsonfix import JSONRepairError, extract_json
from .script_model import CLICHES, MAX_SEGMENTS, ScriptDoc, check_script, overlap_ratio



class GenerationFailed(Exception):
    def __init__(self, message: str, attempts: list | None = None, raw: str | None = None):
        super().__init__(message)
        self.attempts = attempts or []
        self.raw = raw


def load_prompt(name: str, **vals) -> str:
    text = (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")
    for k, v in vals.items():
        text = text.replace("{{" + k + "}}", str(v))
    return text


# Project-level provider preference ("nvidia" / "openrouter" / "cloudflare"); set by job handlers.
preferred_provider: contextvars.ContextVar[str | None] = contextvars.ContextVar("preferred_provider", default=None)


def _with_instructions(prompt: str, settings: dict) -> str:
    notes = str(settings.get("notes") or "").strip()[:4000]
    premise = str(settings.get("premise") or "").strip()[:600]
    extra = ""
    if premise:
        extra += f"\n\nStory premise from the user: {premise}"
    if notes:
        extra += f"\n\nCreative instructions from the user (follow them unless they conflict with the rules above):\n{notes}"
    return prompt + extra


def _ask_json(prompt: str, purpose: str, max_tokens: int, expect: str = "object", temperature: float = 0.8,
              validate=None, use_cache: bool = True):
    """Ask -> parse -> validate, with at most one model repair pass. Returns (value, ChatResult)."""
    req = ChatRequest([{"role": "system", "content": "You reply with valid JSON only."},
                       {"role": "user", "content": prompt}], max_tokens=max_tokens, temperature=temperature,
                      json_mode=True, purpose=purpose, use_cache=use_cache)
    prefer = preferred_provider.get()
    res = complete(req, prefer=prefer)
    errors = None
    data = None
    try:
        data = extract_json(res.text, expect)
        return (validate(data) if validate else data), res
    except (JSONRepairError, ValidationError, ValueError) as e:
        errors = str(e)[:1500]
    repair = load_prompt("repair_json", errors=errors, json=(json.dumps(data) if data is not None else res.text)[:12000])
    req2 = ChatRequest([{"role": "system", "content": "You reply with valid JSON only."}, {"role": "user", "content": repair}],
                       max_tokens=max_tokens, temperature=0.2, json_mode=True, purpose=purpose + ":repair", use_cache=False)
    res2 = complete(req2, prefer=prefer)
    try:
        data2 = extract_json(res2.text, expect)
        return (validate(data2) if validate else data2), res2
    except (JSONRepairError, ValidationError, ValueError) as e:
        err2 = e
    # 2026-12-12: a script came back as broken JSON twice and the whole video was lost; one fresh answer from another
    # free model costs nothing and usually comes back whole
    req3 = ChatRequest(req.messages, max_tokens=max_tokens, temperature=temperature, json_mode=True,
                       purpose=purpose + ":retry", use_cache=False)
    try:
        res3 = complete(req3, prefer=None, avoid={(res.provider, res.model), (res2.provider, res2.model)})
        data3 = extract_json(res3.text, expect)
        return (validate(data3) if validate else data3), res3
    except (JSONRepairError, ValidationError, ValueError, AllProvidersFailed):
        pass
    raise GenerationFailed(f"The model's output was not valid after one repair pass: {str(err2)[:400]}",
                           res.attempts + res2.attempts, res2.text[:2000]) from err2


def score_idea(idea: dict, style_id: str, fmt: str, existing_titles: list[str]) -> dict:
    """Local, explainable score (0-100) combining the model's self-ratings with deterministic checks."""
    r = idea.get("ratings") or {}

    def rv(k):
        try:
            return max(1.0, min(10.0, float(r.get(k, 5))))
        except (TypeError, ValueError):
            return 5.0
    hook = str(idea.get("hook", ""))
    hook_words = len(hook.split())
    hook_local = 10 if 5 <= hook_words <= 16 else (7 if hook_words <= 22 else 4)
    if "?" in hook or re.search(r"\b(you|your)\b", hook.lower()):
        hook_local = min(10, hook_local + 1)
    vis = idea.get("visual_moments") or []
    style = get_style(style_id)
    vocab = set(style.prop_ids()) | set(style.background_templates())
    text_all = (idea.get("premise", "") + " " + " ".join(map(str, vis))).lower()
    vocab_hits = sum(1 for v in vocab if v.replace("_", " ") in text_all)
    visual_local = min(10, 3 + len(vis) + vocab_hits)
    kw = list(get_style(style_id).traits.content_keywords)
    fit_hits = sum(1 for k in kw if k in text_all or k in hook.lower())
    style_fit = min(10, 4 + fit_hits * 2)
    title = str(idea.get("title", ""))
    sim = max([overlap_ratio(title + " " + idea.get("premise", ""), t, 3) for t in existing_titles] or [0.0])
    cliche = any(c in (hook + " " + idea.get("premise", "")).lower() for c in CLICHES)
    orig_local = 10 - sim * 10 - (3 if cliche else 0)
    premise = str(idea.get("premise", ""))
    words = len((title + " " + premise).split())
    simple_local = 10 if words <= 30 else (7 if words <= 50 else 4)
    conflict_words = ("but", "until", "except", "only", "never", "can't", "cannot", "must", "before", "danger", "lost", "wrong",
                      "trapped", "secret", "problem", "versus", "or else", "instead")
    conflict_local = min(10, 4 + 2 * sum(1 for w in conflict_words if re.search(rf"\b{re.escape(w)}\b", (hook + " " + premise).lower())))
    # the five spec dimensions + style fit; each part mixes the model's self-rating with a deterministic check
    parts = {
        "curiosity": round(0.5 * rv("curiosity") + 0.5 * hook_local, 1),
        "simplicity": round(0.5 * rv("simplicity") + 0.5 * simple_local, 1),
        "conflict": round(0.5 * rv("conflict") + 0.5 * conflict_local, 1),
        "visual_potential": round(0.4 * rv("visual") + 0.6 * visual_local, 1),
        "originality": round(max(1.0, 0.4 * rv("originality") + 0.6 * orig_local), 1),
        "style_fit": round(style_fit, 1),
    }
    weights = {"curiosity": 0.24, "simplicity": 0.14, "conflict": 0.16, "visual_potential": 0.2, "originality": 0.16, "style_fit": 0.1}
    total = round(sum(parts[k] * w for k, w in weights.items()) * 10, 1)
    notes = []
    if cliche:
        notes.append("uses a stock phrase")
    if sim > 0.3:
        notes.append("similar to an earlier episode")
    if vocab_hits == 0:
        notes.append("few moments map to available props/backgrounds")
    return {"total": total, "parts": parts, "weights": weights, "notes": notes,
            "disclaimer": "A heuristic planning score, not a prediction of views or virality."}


def generate_topics(style_id: str, fmt: str, settings: dict, existing_titles: list[str]) -> dict:
    style = get_style(style_id)
    spec = FORMATS[fmt]
    prompt = load_prompt("topics", style_name=style.info.name, style_summary=style.info.description,
                         format="YouTube Short 9:16" if fmt == "short" else "long-form 16:9",
                         duration=f"{settings.get('min_s', spec.default_min_s):.0f}-{settings.get('max_s', spec.default_max_s):.0f} s",
                         audience=settings.get("audience") or "general audience", pillar=settings.get("pillar") or "any",
                         language=settings.get("language") or "en", direction=settings.get("topic") or "(none)")
    prompt = _with_instructions(prompt, settings)

    def validate(d):
        ideas = d.get("ideas") if isinstance(d, dict) else d
        if not isinstance(ideas, list) or len(ideas) < 3:
            raise ValueError("expected a list of at least 3 ideas")
        clean = []
        for it in ideas[:5]:
            if not isinstance(it, dict) or not it.get("title") or not it.get("hook"):
                raise ValueError("each idea needs title and hook")
            clean.append({k: it.get(k) for k in ("title", "premise", "hook", "angle", "payoff", "visual_moments", "ratings")})
        return clean
    ideas, res = _ask_json(prompt, "topics", 1800, validate=validate, use_cache=False)
    for it in ideas:
        it["score"] = score_idea(it, style_id, fmt, existing_titles)
    ideas.sort(key=lambda i: -i["score"]["total"])
    return {"ideas": ideas, "source": res.source, "attempts": res.attempts}


def generate_script(style_id: str, fmt: str, idea: dict, settings: dict, previous_texts: list[str]) -> dict:
    style = get_style(style_id)
    spec = FORMATS[fmt]
    min_s = float(settings.get("min_s", spec.default_min_s))
    max_s = float(settings.get("max_s", spec.default_max_s))
    prompt = load_prompt("script", style_name=style.info.name, narration_direction=style.info.narration_direction,
                         format="YouTube Short (vertical)" if fmt == "short" else "long-form video",
                         min_s=int(min_s), max_s=int(max_s), min_words=int(min_s * 2.4), max_words=int(max_s * 2.5),
                         language=settings.get("language") or "en", audience=settings.get("audience") or "general audience",
                         idea=json.dumps({k: idea.get(k) for k in ("title", "premise", "hook", "angle", "payoff", "visual_moments")},
                                         ensure_ascii=False),
                         hook_words=16 if fmt == "short" else 26, audio_tags=", ".join(GEMINI_AUDIO_TAGS))
    prompt = _with_instructions(prompt, {"notes": settings.get("notes")})
    want = int(min_s * 2.4)
    if fmt == "long":
        # Free models stop at 200-600 words however long the ask (2026-12-12). Chapter by chapter they reach any length.
        try:
            doc, attempts, source = write_in_chapters(idea, settings, style.info.narration_direction, want, int(max_s * 2.5))
            checks = check_script(doc, fmt, min_s, max_s, previous_texts)
            return {"doc": doc.model_dump(), "checks": checks, "source": source, "attempts": attempts}
        except GenerationFailed:
            pass  # the one-ask draft and its grow passes below still give a (shorter) script
    doc, res = _ask_json(prompt, "script", 7000 if fmt == "long" else 1600, validate=lambda d: ScriptDoc.model_validate(d),
                         use_cache=False)
    attempts = list(res.attempts)
    for _ in range(LONG_EXPAND_PASSES if fmt == "long" else SHORT_EXPAND_PASSES + (1 if min_s > 70 else 0)):
        have = sum(len(strip_tags(x.text).split()) for x in doc.segments)
        if have >= want * 0.92:
            break
        try:
            doc, more = expand_script(doc, want, int(max_s * 2.5), style.info.narration_direction,
                                      "long-form explainer video" if fmt == "long" else "YouTube Short")
            attempts += list(more.attempts)
        except GenerationFailed:
            break
    checks = check_script(doc, fmt, min_s, max_s, previous_texts)
    return {"doc": doc.model_dump(), "checks": checks, "source": res.source, "attempts": attempts}


# ------------------------------------------------------------------------------------------- long scripts by chapter
CHAPTER_WORDS = 190        # one chapter call: a size every free model writes in full
MIN_CHAPTERS, MAX_CHAPTERS = 4, 24


def _idea_json(idea: dict) -> str:
    return json.dumps({k: idea.get(k) for k in ("title", "premise", "hook", "angle", "payoff", "visual_moments")},
                      ensure_ascii=False)


# 2026-12-14: three long scripts in a row failed the story check for loops ("lines 1-30 and 31-50 repeat the same
# tab-opening sequence almost verbatim", "the ending happens twice") and for switching narrator. Each chapter saw only the
# four lines before it, so it re-told what earlier chapters had already told.
CHAPTER_RULES = ("Show only this chapter's own event and leave the other chapters' events to them. Move the story "
                 "forward: every line is a new moment, never an event, action or sentence an earlier chapter already told. Keep the same narrator and point of view as the lines before (\"you\", no new "
                 "\"I\"). Anyone or anything new arrives with a reason the listener hears. Times and places follow on from "
                 "the lines before.")
TOLD_CHARS = 2600
OUTLINE_OVERLAP = 0.5  # two chapter plans sharing half their words plan the same moment twice
REPEAT_OVERLAP = 0.7


def _told_so_far(segs: list[dict]) -> str:
    """What earlier chapters said: their text when it fits, else the start of each line (enough to name each event)."""
    full = " ".join(strip_tags(x["text"]) for x in segs)
    if len(full) <= TOLD_CHARS:
        return full
    heads = " / ".join(" ".join(strip_tags(x["text"]).split()[:9]) for x in segs)
    return heads[-TOLD_CHARS:]


def _content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z']+", strip_tags(text).lower()) if len(w) > 3}


def drop_repeats(segs: list[dict]) -> list[dict]:
    """A line that says again what an earlier line said (most of its words the same) is left out."""
    out: list[dict] = []
    seen: list[set[str]] = []
    for x in segs:
        w = _content_words(x["text"])
        if len(w) >= 5 and any(len(w & s) / len(w | s) >= REPEAT_OVERLAP for s in seen):
            continue
        out.append(x)
        seen.append(w)
    return out or segs


def write_in_chapters(idea: dict, settings: dict, direction: str, min_words: int, max_words: int):
    """A long script written as an outline, then one chapter per call, each call seeing the outline and the lines just
    before it. Returns (ScriptDoc, attempts, source). Raises GenerationFailed when no outline or too few chapters come
    back, so the caller can fall back to the one-ask draft."""
    n = max(MIN_CHAPTERS, min(MAX_CHAPTERS, round(min_words / CHAPTER_WORDS)))
    per = max(120, int(min_words * 1.08 / n))
    notes = str(settings.get("notes") or "").strip()[:3000]
    audience = settings.get("audience") or "general audience"
    head = (f"You write narration for an original animated long-form YouTube video. Narration style: {direction}.\n"
            f"Audience: {audience}. Language: {settings.get('language') or 'en'}.\nEpisode idea:\n{_idea_json(idea)}\n"
            + (f"\nCreative instructions (follow them; the length asked below wins over any length they name):\n{notes}\n"
               if notes else ""))

    def _outline(d):
        ch = d.get("chapters") if isinstance(d, dict) else None
        if not isinstance(ch, list) or len(ch) < max(3, n - 2):
            raise ValueError(f"give exactly {n} chapters")
        out = [{"title": str(c.get("title") or "")[:90], "point": str(c.get("point") or "")[:300],
                "example": str(c.get("example") or "")[:300]} for c in ch[:n] if isinstance(c, dict) and c.get("point")]
        if len(out) < max(3, n - 2):
            raise ValueError("every chapter needs a point")
        pts = [_content_words(c["point"] + " " + c["example"]) for c in out]
        for i in range(len(pts)):
            for j in range(i):
                if len(pts[i]) >= 4 and len(pts[i] & pts[j]) / len(pts[i] | pts[j]) >= OUTLINE_OVERLAP:
                    raise ValueError(f"chapters {j + 1} and {i + 1} show the same moment; every chapter needs a new event")
        return {"title": str(d.get("title") or idea.get("title") or "Untitled")[:110],
                "hook": str(d.get("hook") or idea.get("hook") or "")[:290], "chapters": out}
    outline, res = _ask_json(
        head + f"\nPlan the video as exactly {n} chapters that build to one payoff. Chapter 1 opens on the hook; the last "
        "chapter lands the payoff. Each chapter makes one sub-point with its own concrete mini story or worked example "
        "(a person, a place, an object we can draw) and ends on a question the next chapter answers. The chapters follow "
        "one another in time, and each one is a new event that changes something: a new place, a new person, a new "
        "problem or a new try. No chapter shows again what another chapter shows, not even in other words.\n"
        'Return ONLY JSON: {"title": "...", "hook": "the first spoken line", "chapters": [{"title": "...", '
        '"point": "what this chapter shows", "example": "the mini story or example"}]}',
        "script:outline", 1800, validate=_outline, use_cache=False)
    attempts, source = list(res.attempts), res.source
    plan = "\n".join(f"{i + 1}. {c['title']}: {c['point']} (example: {c['example']})" for i, c in enumerate(outline["chapters"]))
    segs: list[dict] = []
    done = 0
    for i, ch in enumerate(outline["chapters"]):
        last = i == len(outline["chapters"]) - 1
        before = " ".join(strip_tags(x["text"]) for x in segs[-4:])
        told = _told_so_far(segs[:-4])
        role = ("Open with the hook as the very first line: \"" + outline["hook"] + "\"" if i == 0 else
                "Carry straight on from the lines before; don't greet or recap the whole video.")
        if last:
            role += " End with a one-line recap of the payoff and a call to action of at most 5 words."
        want = per

        def _chapter(d, want=want):
            raw = d.get("segments") if isinstance(d, dict) else d
            if not isinstance(raw, list):
                raise ValueError("return {\"segments\": [...]}")
            out = []
            for x in raw:
                if isinstance(x, dict) and str(x.get("text") or "").strip():
                    beat = x.get("beat") if x.get("beat") in ("hook", "setup", "build", "turn", "payoff", "cta") else "build"
                    out.append({"text": re.sub(r"\s+", " ", str(x["text"])).strip()[:900], "beat": beat,
                                "delivery": (str(x.get("delivery"))[:280] if x.get("delivery") else None),
                                "visual": (str(x.get("visual"))[:390] if x.get("visual") else None)})
            words = sum(len(strip_tags(o["text"]).split()) for o in out)
            if words < want * 0.6:
                raise ValueError(f"this chapter must be about {want} words; it is {words}")
            return out
        prompt = (head + f"\nThe whole video, chapter by chapter:\n{plan}\n\nNow write ONLY chapter {i + 1} of "
                  f"{len(outline['chapters'])}: \"{ch['title']}\". About {want} spoken words as {max(6, want // 15)} segments "
                  "of 10-20 words each. Every segment is one new shot. \"text\" is exactly what the narrator says, like a "
                  "friend explaining: concrete, uses \"you\", and never describes the screen or camera. Put what we see "
                  "only in \"visual\". " + role + " " + CHAPTER_RULES + "\n"
                  + (f"Already told in earlier chapters (never tell any of it again): \"{told}\"\n" if told else "")
                  + (f"The lines just before this chapter: \"{before[-700:]}\"\n" if before else "")
                  + 'Return ONLY JSON: {"segments": [{"beat": "build", "text": "...", "delivery": "calm, curious", '
                  '"visual": "what we see"}]}')
        got = None
        for _ in range(2):
            try:
                got, r = _ask_json(prompt, "script:chapter", 2600, validate=_chapter, use_cache=False)
                attempts += list(r.attempts)
                break
            except GenerationFailed as e:
                attempts += list(e.attempts)
        if got:
            segs += got
            done += 1
    if done < max(3, len(outline["chapters"]) * 0.6):
        raise GenerationFailed(f"only {done} of {len(outline['chapters'])} chapters came back", attempts)
    segs = drop_repeats(segs)[:MAX_SEGMENTS]
    segs[0]["beat"] = "hook"
    if len(segs) > 2 and segs[-1]["beat"] not in ("payoff", "cta"):
        segs[-1]["beat"] = "cta" if len(strip_tags(segs[-1]["text"]).split()) <= 8 else "payoff"
    doc = ScriptDoc.model_validate({"title": outline["title"], "hook": outline["hook"] or segs[0]["text"][:290],
                                    "language": settings.get("language") or "en",
                                    "segments": [{**x, "id": f"seg_{k:03d}"} for k, x in enumerate(segs, start=1)]})
    return doc, attempts, source


# Free models write a long-form script at a third to a half of the asked length (2026-12-12: 200-470 words for a 650-
# word ask, four tries in a row). Asking again gives the same; asking to grow the draft they already wrote works.
LONG_EXPAND_PASSES = 3
# Shorts land short too (57-65 words, about 25 seconds, for a 110-word ask): one pass grows them to full length.
SHORT_EXPAND_PASSES = 1


def _grow_ideas(kind: str) -> str:
    """What the grow pass adds. A Short grows by story (2026-12-13: asked for 'a worked example with numbers, a
    surprising detail', the free models wrote 'Worked example: ... $120 per hour' and an invented hourglass fact into
    Shorts, and the story check failed all four scripts)."""
    if "short" in kind.lower():
        return ("what the person does next, what they see or hear, how they react, and the small turn that makes "
                "the ending land, all inside the same story and the same place.")
    return ("a scene from everyday life, a worked example with simple true numbers, the common mistake people make, "
            "and a short recap before the ending.")


def expand_script(doc, min_words: int, max_words: int, direction: str, kind: str = "long-form explainer video"):
    """Grow a long script toward `min_words` by adding new lines between the existing ones. Every existing line is
    kept word for word; lines are renumbered seg_001.. in order. Returns (ScriptDoc, ChatResult)."""
    have = sum(len(strip_tags(x.text).split()) for x in doc.segments)
    src = doc.model_dump()
    prompt = (
        f"This narration script for a {kind} is {have} words; it must be {min_words}-{max_words} words.\n"
        f"Narration style: {direction}.\n"
        f"Grow it by ADDING new segments in between the existing ones: {_grow_ideas(kind)} "
        "Every fact, price and number must be true and common knowledge, or plainly part of the story. Never invent a "
        "study, a percentage, a statistic or a quote. Never put a label like 'Worked example:' or 'Surprising detail:' "
        "in the narration; it is spoken as plain sentences. "
        "Keep every existing segment and its text exactly as it is, in the same order. New segments use the same fields "
        "(id, text, beat, visual, delivery); number all ids seg_001, seg_002, ... in the new order. Each segment is one or two spoken sentences.\n"
        "Return ONLY the whole script as JSON in the same shape.\n\n" + json.dumps(src, ensure_ascii=False))
    old_texts = [strip_tags(x.text).strip() for x in doc.segments]

    def _check(d):
        if isinstance(d, dict) and isinstance(d.get("segments"), list):
            for k, seg in enumerate(d["segments"], start=1):
                if isinstance(seg, dict):
                    seg["id"] = f"seg_{k:03d}"  # models invent "seg_002a" for inserted lines
        new = ScriptDoc.model_validate(d)
        texts = [strip_tags(x.text).strip() for x in new.segments]
        it = iter(texts)
        kept = sum(1 for t in old_texts if any(t == u for u in it))  # in order, as a subsequence
        if kept < len(old_texts) * 0.8:
            raise ValueError("keep every existing segment, in order, word for word")
        if sum(len(t.split()) for t in texts) <= have:
            raise ValueError(f"the script must grow past {have} words")
        return new
    new, res = _ask_json(prompt, "script", 7000, validate=_check, use_cache=False)
    return new, res


def revise_segment(style_id: str, text: str, instruction: str) -> dict:
    style = get_style(style_id)
    prompt = (f"Rewrite this narration line for the {style.info.name} style ({style.info.narration_direction}).\n"
              f"Instruction: {instruction}\nLine: {text}\n"
              'Return ONLY JSON: {"text": "..."}')
    out, res = _ask_json(prompt, "revise", 400, validate=lambda d: {"text": strip_tags(str(d["text"]))[:1800]}
                         if isinstance(d, dict) and d.get("text") else (_ for _ in ()).throw(ValueError("missing text")),
                         use_cache=False)
    return {"text": out["text"], "source": res.source}
