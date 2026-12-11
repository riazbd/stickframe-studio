"""Trend research: what is getting views right now in each niche (YouTube search), and which videos are
outliers (far more views than their channel's size explains). Outlier titles feed idea generation as
inspiration for angles; scripts are always written fresh and never copied."""
from __future__ import annotations

import re
import time

from . import db, playbook, youtube


def _iso(ts: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def is_english(title: str) -> bool:
    """Drops titles written mostly in other scripts (Devanagari, Arabic...) or with Hinglish markers."""
    letters = [c for c in title if c.isalpha()]
    if not letters or sum(c.isascii() for c in letters) / len(letters) < 0.9:
        return False
    return not re.search(r"\b(hindi|kaise|kya|hai|nahi|kabhi|bhi|ki|ko|mein|ka)\b", title, re.I)


def scan_niche(niche: dict, days: int = 14) -> list[dict]:
    seen: dict[str, dict] = {}
    for q in niche["queries"]:
        try:
            r = youtube.public("search", {"part": "snippet", "q": q, "type": "video", "videoDuration": "short",
                                          "order": "viewCount", "publishedAfter": _iso(time.time() - days * 86400),
                                          "relevanceLanguage": "en", "regionCode": playbook.RESEARCH_REGION,
                                          "maxResults": 25})
        except youtube.YouTubeError as e:
            db.log("research", f"{niche['id']} search failed: {e}")
            continue
        for it in r.get("items", []):
            vid = it["id"].get("videoId")
            if vid and is_english(it["snippet"]["title"]):
                seen[vid] = {"id": vid, "title": it["snippet"]["title"], "channel": it["snippet"]["channelId"],
                             "published": it["snippet"]["publishedAt"]}
    if not seen:
        return []
    ids = list(seen)
    for i in range(0, len(ids), 50):
        r = youtube.public("videos", {"part": "statistics", "id": ",".join(ids[i:i + 50])})
        for it in r.get("items", []):
            seen[it["id"]]["views"] = int(it["statistics"].get("viewCount", 0))
    chans = list({v["channel"] for v in seen.values()})
    subs = {}
    for i in range(0, len(chans), 50):
        r = youtube.public("channels", {"part": "statistics", "id": ",".join(chans[i:i + 50])})
        for it in r.get("items", []):
            subs[it["id"]] = int(it["statistics"].get("subscriberCount", 0) or 0)
    out = []
    for v in seen.values():
        v["subs"] = subs.get(v["channel"], 0)
        v["outlier"] = round(v.get("views", 0) / max(v["subs"], 1000), 1)
        out.append(v)
    out.sort(key=lambda v: (v["outlier"], v.get("views", 0)), reverse=True)
    return out[:20]


def run_daily(niches: list[dict]) -> dict:
    today = time.strftime("%Y-%m-%d")
    if db.kv_get("research_day_us") == today:
        return db.kv_get("research", {})
    res = {}
    for n in niches:
        if n["status"] == "killed":
            continue
        res[n["id"]] = scan_niche(n)
        top = res[n["id"]][:3]
        db.log("research", f"{n['id']}: {len(res[n['id']])} hot videos; top: " +
               "; ".join(f"{t['title'][:50]} ({t.get('views', 0):,} views, x{t['outlier']})" for t in top))
    db.kv_set("research", res)
    db.kv_set("research_day_us", today)
    return res


def inspiration(niche_id: str, n: int = 8) -> list[str]:
    return [v["title"] for v in (db.kv_get("research", {}) or {}).get(niche_id, [])[:n]]
