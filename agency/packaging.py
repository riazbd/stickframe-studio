"""Packaging: the title, description, tags, hashtags and pinned comment that decide whether a Short gets clicked.

StickFrame's built-in metadata is keyword-extracted and weak (tags like "all", "alive"). The agency writes its own
with the free LLM, then validates and clamps every field: model output is untrusted data, never executed.
"""
from __future__ import annotations

import re

from . import playbook

PROMPT = """You package a YouTube Short (also posted as a Reel/TikTok) for maximum clicks AND honesty.

Channel niche: {niche} ({pillar}). Audience: {audience}, mainly in the United States; write American English.
Video idea: {idea_title} - {premise}
Full narration:
\"\"\"{script}\"\"\"

Titles that are getting views in this niche right now (for style only, never copy):
{hot}

{title_rules}

Return JSON only:
{{
 "title": "under 50 characters: curiosity gap + one searchable keyword people actually type (e.g. the effect's name, 'psychology', 'money')",
 "alt_titles": ["2 other strong options"],
 "description": "2-3 short lines: first line restates the hook as a question/claim with the main keyword, second gives a reason to watch to the end, third a soft follow line. No hashtags here, no links, no emojis spam.",
 "keywords": ["8-14 search phrases a viewer would type, lowercase, 1-4 words each, specific to THIS video (no generic words like 'video', 'all', 'alive')"],
 "hashtags": ["3 hashtags without '#', specific to the topic"],
 "pinned_comment": "one short question that makes viewers comment their own answer/experience (under 90 characters)",
 "thumb_text": "2-4 punchy words for the cover frame"
}}"""

_WORD = re.compile(r"[^a-z0-9 '\-]")
_BANNED_TAGS = {"video", "videos", "shorts", "short", "all", "alive", "the", "this", "that", "viral", "fyp", "trending"}


def _clean_title(t: str) -> str:
    t = re.sub(r"\s+", " ", str(t or "")).strip().strip('"').strip()
    t = re.sub(r"#\w+", "", t).strip()
    if t.isupper():
        t = t.title()
    return t[:70].rstrip(" -,:")


def _tags(items) -> list[str]:
    out: list[str] = []
    for k in items or []:
        k = _WORD.sub("", str(k).lower()).strip(" -'")
        k = re.sub(r"\s+", " ", k)
        if 2 < len(k) <= 40 and k not in _BANNED_TAGS and k not in out and len(k.split()) <= 5:
            out.append(k)
    return out[:15]


def _hashtags(items) -> list[str]:
    out: list[str] = []
    for h in items or []:
        h = re.sub(r"[^A-Za-z0-9]", "", str(h))
        if 2 < len(h) <= 30 and h.lower() not in {x.lower() for x in out} and h.lower() not in _BANNED_TAGS:
            out.append(h)
    return out[:3]


def build(ask_json, niche: dict, idea: dict, script_doc: dict, hot_titles: list[str], fallback: dict,
          series: dict | None = None, fmt: str = "short") -> dict:
    """Returns {title, alt_titles, description, tags, hashtags, pinned_comment, thumb_text}. Never raises."""
    script = " ".join(re.sub(r"\[[^\]]*\]", "", s.get("text", "")) for s in (script_doc.get("segments") or []))
    prompt = PROMPT.format(niche=niche.get("name", ""), pillar=niche.get("pillar", ""), audience=niche.get("audience", ""),
                           idea_title=idea.get("title", ""), premise=str(idea.get("premise") or idea.get("hook") or "")[:400],
                           script=script[:2500], hot="\n".join(f"- {t}" for t in hot_titles[:8]) or "- (none yet)",
                           title_rules=playbook.TITLE_RULES)
    d: dict = {}
    try:
        d = ask_json(prompt, 900) or {}
    except Exception:  # LLM down or bad JSON: fall back to StickFrame's metadata
        d = {}
    title = _clean_title(d.get("title")) or _clean_title((fallback.get("titles") or [idea.get("title")])[0])
    cap = 70 if fmt == "long" else 60  # Shorts titles get cut on phones; long-video titles show up to ~70
    if len(title) > cap:
        title = title[:cap - 3].rsplit(" ", 1)[0] + "..."
    alts = [_clean_title(t) for t in (d.get("alt_titles") or []) if _clean_title(t)][:2]
    tags = _tags(d.get("keywords")) or _tags(fallback.get("tags"))
    hashtags = _hashtags(d.get("hashtags")) or _hashtags([niche.get("pillar", "").replace(" ", "")])
    desc = re.sub(r"#\w+", "", str(d.get("description") or "")).strip()[:600]
    if len(desc) < 30:
        desc = (str(idea.get("premise") or idea.get("hook") or title)).strip()[:300]
    comment = re.sub(r"\s+", " ", str(d.get("pinned_comment") or "")).strip()[:120] or playbook.PINNED_COMMENTS["default"]
    thumb = re.sub(r"\s+", " ", str(d.get("thumb_text") or "")).strip()[:40]
    head = ""
    if series and series.get("name"):
        head = f"{series['name']} #{int(series.get('episode') or 1)}\n"
        tag = re.sub(r"[^A-Za-z0-9]", "", series["name"])
        if tag.lower() not in {h.lower() for h in hashtags}:
            hashtags = hashtags + [tag]
    tag_line = " ".join(f"#{h}" for h in hashtags + ([] if fmt == "long" else ["shorts"]))
    description = f"{head}{desc}\n\n{tag_line}\n\nAnimated with AI assistance."
    return {"title": title, "alt_titles": alts, "description": description, "tags": tags, "hashtags": hashtags,
            "pinned_comment": comment, "thumb_text": thumb, "llm": bool(d)}
