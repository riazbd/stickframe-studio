"""Content engine: topic ideas (scored) and scripts, generated through the free-only router.

Model output is untrusted: it is parsed with bounded repair, validated with pydantic and
checked locally. If no provider can produce valid output the call fails with the reasons -
nothing is invented to fill the gap.
"""
from __future__ import annotations

import contextvars
import json
import re
from pathlib import Path

from pydantic import ValidationError

from ..audio.narration import strip_tags
from ..config.settings import FORMATS
from ..core.paths import PROMPTS_DIR
from ..providers.base import ChatRequest
from ..providers.model_catalog import GEMINI_AUDIO_TAGS
from ..providers.service import complete
from ..styles.registry import get_style
from .jsonfix import JSONRepairError, extract_json
from .script_model import CLICHES, ScriptDoc, check_script, overlap_ratio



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
        raise GenerationFailed(f"The model's output was not valid after one repair pass: {str(e)[:400]}",
                               res.attempts + res2.attempts, res2.text[:2000]) from e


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
    doc, res = _ask_json(prompt, "script", 7000 if fmt == "long" else 1600, validate=lambda d: ScriptDoc.model_validate(d),
                         use_cache=False)
    attempts = list(res.attempts)
    want = int(min_s * 2.4)
    for _ in range(LONG_EXPAND_PASSES if fmt == "long" else SHORT_EXPAND_PASSES):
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


# Free models write a long-form script at a third to a half of the asked length (2026-12-12: 200-470 words for a 650-
# word ask, four tries in a row). Asking again gives the same; asking to grow the draft they already wrote works.
LONG_EXPAND_PASSES = 3
# Shorts land short too (57-65 words, about 25 seconds, for a 110-word ask): one pass grows them to full length.
SHORT_EXPAND_PASSES = 1


def expand_script(doc, min_words: int, max_words: int, direction: str, kind: str = "long-form explainer video"):
    """Grow a long script toward `min_words` by adding new lines between the existing ones. Every existing line is
    kept word for word; lines are renumbered seg_001.. in order. Returns (ScriptDoc, ChatResult)."""
    have = sum(len(strip_tags(x.text).split()) for x in doc.segments)
    src = doc.model_dump()
    prompt = (
        f"This narration script for a {kind} is {have} words; it must be {min_words}-{max_words} words.\n"
        f"Narration style: {direction}.\n"
        "Grow it by ADDING new segments in between the existing ones: a worked example with numbers or a scene from "
        "everyday life, the common mistake people make, a surprising detail, a short recap before the ending. "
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
