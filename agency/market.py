"""What ADHD viewers are watching on YouTube right now, ranked by topic.

Owner 2026-12-15: "Don't ever do what you think your audience will like to watch. Let's do the topic that your
audience are really finding to watch on the Youtube at the moment. You need to analyze the market first. 'Selling a
book and writing a book are different business.' Build and make the agency follow this always."

So a video's topic is never the writer's guess. Once a day the agency searches YouTube for recent ADHD videos, reads
their views, age and channel size, and sorts every title into one of the ADHD topics below. A topic counts as wanted
when its videos earn views fast and beyond what their channel's size explains (a small channel's video with many
views was found by viewers, not pushed to subscribers). Each new video is given the most wanted topic it hasn't just
covered, with the videos that prove the demand; the script is our own story about that viewer need, never a copy.
"""
from __future__ import annotations

import calendar
import html
import math
import re
import time

from . import db, playbook, youtube

KEY = "market"
DAY_KEY = "market_day"
DAYS = 30            # how far back a video counts as "watched right now"
MIN_BREAKOUT = 2.0   # views per subscriber (channels under 1,000 count as 1,000) for a video to prove demand
FRESH = 4            # a topic just covered by one of our last FRESH videos waits its turn
MAX_PROOF = 4
MIN_CHANNELS = 2     # a topic one channel's video carries is that video's luck, not demand

# The same number of searches the old per-series scan made (12 a day at 100 units each), so the daily YouTube quota
# that uploads share is not touched. Broad viewer searches, not our own series names.
QUERIES = ["adhd", "adhd relatable", "adhd adults", "adhd women", "adhd brain", "adhd time blindness",
           "adhd hyperfocus", "adhd paralysis", "adhd procrastination", "adhd relationship", "adhd at work",
           "adhd explained"]

# Topics an ADHD Riot video may take. Keywords are matched at word starts ("forget" finds "forgetting").
TOPICS = [
    {"id": "time", "name": "time blindness and deadlines",
     "keys": ["time blind", "late", "deadline", "due", "clock", "minute", "hour", "on time", "early", "airport"]},
    {"id": "start", "name": "not being able to start a task (ADHD paralysis)",
     "keys": ["paralysis", "frozen", "freeze", "can't start", "cant start", "stuck", "executive dysfunction",
              "motivation", "task"]},
    {"id": "hyperfocus", "name": "hyperfocus", "keys": ["hyperfocus", "hyper focus", "hyperflow", "rabbit hole"]},
    {"id": "procrastination", "name": "procrastination", "keys": ["procrastinat", "last minute", "putting off"]},
    {"id": "forget", "name": "forgetting things and losing things",
     "keys": ["forget", "forgot", "lost", "keys", "wallet", "where did", "misplace"]},
    {"id": "thoughts", "name": "a busy mind: racing thoughts, open tabs, trying to sleep",
     "keys": ["tabs", "thought", "racing", "sleep", "night", "midnight", "3am", "3 am", "overthink"]},
    {"id": "focus", "name": "focus, distraction and multitasking",
     "keys": ["focus", "distract", "multitask", "squirrel", "attention", "sit still", "stillsitzen"]},
    {"id": "feelings", "name": "big feelings: rejection, overwhelm, being called lazy or weird",
     "keys": ["rejection", "rsd", "overwhelm", "meltdown", "lazy", "weird", "hurt", "cry", "emotion", "shame"]},
    {"id": "people", "name": "ADHD with partners, friends and family",
     "keys": ["partner", "wife", "husband", "spouse", "boyfriend", "girlfriend", "friend", "text back",
              "relationship", "married", "couple", "date"]},
    {"id": "work", "name": "ADHD at work and school",
     "keys": ["work", "job", "boss", "interview", "office", "meeting", "email", "school", "study", "exam", "homework"]},
    {"id": "home", "name": "chores, mess and the doom pile",
     "keys": ["clean", "laundry", "dish", "doom pile", "mess", "chore", "room", "house"]},
    {"id": "money", "name": "impulse buys and money",
     "keys": ["impulse", "buy", "bought", "money", "shopping", "spend", "amazon", "cart"]},
    {"id": "talk", "name": "talking, interrupting and conversations",
     "keys": ["interrupt", "talk", "conversation", "blurt", "listen"]},
    {"id": "senses", "name": "noise and senses", "keys": ["noise", "loud", "sound", "sensory", "asmr"]},
    {"id": "women", "name": "ADHD in women", "keys": ["women", "woman", "girl", "female", "mom"]},
    # "brain" and "why" alone named nearly every title ("My ADHD brain when the task is due"), so this topic swallowed
    # the scan on 2026-12-15; it takes only titles that set out to explain
    {"id": "why", "name": "why the ADHD brain works this way",
     "keys": ["explained", "explain", "dopamine", "how adhd", "what adhd", "feels like", "inside adhd", "inside an adhd",
              "inside my adhd", "science"]},
]

# The channel's line (playbook.ADHD_CARE): no diagnosis, self-tests, medication or cures. A title about those never
# proves a topic, and never reaches the writer.
OFF_LIMITS = re.compile(r"\b(signs?|symptoms?|test|quiz|diagnos\w*|medicat\w*|meds|adderall|ritalin|vyvanse|"
                        r"concerta|cure\w*|treatment|medical|doctor|psychiatrist|therapist|do you have|types of adhd|autism|autistic|kid|kids|child\w*|"
                        r"son|daughter|toddler|parent\w*)\b", re.I)
# Not a story or an explainer, so not a topic for us: the 2026-12-15 scan ranked two-hour focus-music timers and a
# marble run as the long videos ADHD viewers watch, and shop posts ("Preorder link in bio") among the Shorts.
NOT_OUR_KIND = re.compile(r"\b(music|asmr|timer|pomodoro|study with me|work with me|lofi|lo-fi|marbles?|satisfying|"
                          r"brain break|white noise|binaural|hoodie|merch|preorder|link in bio|giveaway|comment \w+ if)\b",
                          re.I)
NOT_ENGLISH = re.compile(r"\b(tdah|warum|ich|nicht|und|para|como|cómo|que|el|la|los|apo|kaise|kya|hai|nahi|mein|"
                         r"und|der|die|das|est|les|une|pour|dan|yang)\b", re.I)


def _iso(ts: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def _ts(iso: str) -> float:
    try:
        return float(calendar.timegm(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S")))
    except (TypeError, ValueError):
        return time.time()


def clean_title(t: str) -> str:
    """Titles come HTML-escaped ("I&#39;m lazy") and hung with hashtags; keep the words a viewer reads."""
    t = html.unescape(t or "")
    t = re.sub(r"#\S+", "", t)
    t = re.sub(r"[^\w\s'\",.!?:;()\-&%$/+]", "", t)
    return " ".join(t.split()).strip(" |-")


def english(title: str, lang: str | None = None) -> bool:
    if lang and not lang.lower().startswith("en"):
        return False
    letters = [c for c in title if c.isalpha()]
    if not letters or sum(c.isascii() for c in letters) / len(letters) < 0.95:
        return False
    return not NOT_ENGLISH.search(title)


def topic_of(title: str) -> str | None:
    """The topic whose keywords the title names most (the first listed on a tie); None when it names none. Only the
    title counts: what a viewer clicked on. Tags and descriptions tried on 2026-12-15 filed a song, a stand-up set and
    a crime sketch under ADHD topics."""
    low = title.lower()
    best, hits = None, 0
    for t in TOPICS:
        n = sum(1 for k in t["keys"] if re.search(r"(?<![a-z])" + re.escape(k), low))
        if n > hits:
            best, hits = t["id"], n
    return best


def rank(videos: list[dict], now: float | None = None) -> list[dict]:
    """Topics by demand. A video proves demand when it earned views beyond its channel's size (MIN_BREAKOUT); its
    weight is the log of its views per day (1,000 a day counts 3, 100,000 counts 5), so many proven videos beat one
    viral hit, and a topic needs proven videos from MIN_CHANNELS channels. On 2026-12-15 square-root weights put a
    topic with two videos about one viral product ahead of one with fifteen.
    Returns [{id, name, score, proof: [{title, views, days, subs, vpd}], count}] best first."""
    now = now or time.time()
    by: dict[str, dict] = {}
    for v in videos:
        tid = topic_of(v["title"])
        if not tid or OFF_LIMITS.search(v["title"]) or NOT_OUR_KIND.search(v["title"]):
            continue
        days = max((now - v["t"]) / 86400, 0.5)
        breakout = v["views"] / max(v.get("subs") or 0, 1000)
        if breakout < MIN_BREAKOUT:
            continue
        vpd = v["views"] / days
        t = by.setdefault(tid, {"id": tid, "score": 0.0, "proof": [], "count": 0, "channels": set()})
        t["score"] += math.log10(1 + vpd)
        t["count"] += 1
        t["channels"].add(v.get("channel") or v["title"])
        t["proof"].append({"title": v["title"], "views": v["views"], "days": round(days, 1), "subs": v.get("subs", 0),
                           "vpd": round(vpd)})
    names = {t["id"]: t["name"] for t in TOPICS}
    out = []
    for t in by.values():
        if len(t.pop("channels")) < MIN_CHANNELS:
            continue
        t["proof"].sort(key=lambda p: p["vpd"], reverse=True)
        t["proof"] = t["proof"][:MAX_PROOF]
        t["score"] = round(t["score"], 1)
        out.append({**t, "name": names[t["id"]]})
    out.sort(key=lambda t: t["score"], reverse=True)
    return out


def scan(days: int = DAYS) -> list[dict]:
    """Recent English ADHD videos with views, age and channel size: [{id, title, views, t, subs, short}]."""
    seen: dict[str, dict] = {}
    for q in QUERIES:
        try:
            r = youtube.public("search", {"part": "snippet", "q": q, "type": "video", "order": "viewCount",
                                          "publishedAfter": _iso(time.time() - days * 86400),
                                          "relevanceLanguage": "en", "regionCode": playbook.RESEARCH_REGION,
                                          "maxResults": 50})
        except youtube.YouTubeError as e:
            db.log("market", f"search '{q}' failed: {str(e)[:200]}")
            continue
        for it in r.get("items", []):
            vid = (it.get("id") or {}).get("videoId")
            if vid:
                seen[vid] = {"id": vid, "channel": it["snippet"]["channelId"]}
    if not seen:
        return []
    ids = list(seen)
    for i in range(0, len(ids), 50):
        r = youtube.public("videos", {"part": "snippet,statistics,contentDetails", "id": ",".join(ids[i:i + 50])})
        for it in r.get("items", []):
            sn = it.get("snippet") or {}
            title = clean_title(sn.get("title", ""))
            lang = sn.get("defaultAudioLanguage") or sn.get("defaultLanguage")
            if not title or not english(title, lang):
                seen.pop(it["id"], None)
                continue
            dur = (it.get("contentDetails") or {}).get("duration", "")
            seen[it["id"]].update(title=title, views=int((it.get("statistics") or {}).get("viewCount", 0) or 0),
                                  t=_ts(sn.get("publishedAt", "")),
                                  short=not re.search(r"\d+H|([4-9]|\d\d)M", dur))
    vids = [v for v in seen.values() if "title" in v]
    chans = list({v["channel"] for v in vids})
    subs: dict[str, int] = {}
    for i in range(0, len(chans), 50):
        r = youtube.public("channels", {"part": "statistics", "id": ",".join(chans[i:i + 50])})
        for it in r.get("items", []):
            subs[it["id"]] = int((it.get("statistics") or {}).get("subscriberCount", 0) or 0)
    for v in vids:
        v["subs"] = subs.get(v["channel"], 0)
    return vids


def run_daily() -> dict:
    """Once a day: scan, rank and keep the result (kv 'market'). Shorts and long videos are ranked apart, since what
    viewers search for in a minute differs from what they sit down for."""
    today = time.strftime("%Y-%m-%d")
    if db.kv_get(DAY_KEY) == today and db.kv_get(KEY):
        return db.kv_get(KEY)
    vids = scan()
    if not vids:
        return db.kv_get(KEY, {}) or {}     # a failed scan keeps yesterday's map rather than none
    res = {"day": today, "videos": len(vids), "short": rank([v for v in vids if v["short"]]),
           "long": rank([v for v in vids if not v["short"]])}
    db.kv_set(KEY, res)
    db.kv_set(DAY_KEY, today)
    top = res["short"][:3]
    db.log("market", f"{len(vids)} recent ADHD videos; most wanted in Shorts: " +
           "; ".join(f"{t['name']} ({t['count']} proven, top '{t['proof'][0]['title'][:50]}' "
                     f"{t['proof'][0]['views']:,} views)" for t in top))
    return res


MAX_AGE_DAYS = 3


def ready() -> bool:
    """A map no older than MAX_AGE_DAYS: without one no new video starts, since its topic would be a guess."""
    m = db.kv_get(KEY, {}) or {}
    try:
        age = (time.time() - calendar.timegm(time.strptime(m.get("day", ""), "%Y-%m-%d"))) / 86400
    except ValueError:
        return False
    return age <= MAX_AGE_DAYS and bool(m.get("short"))


def topics(fmt: str = "short") -> list[dict]:
    """The ranked topics for this format. Few long ADHD stories or explainers are made, so when fewer than three topics
    are proven among long videos, a long video follows what Shorts viewers want."""
    m = db.kv_get(KEY, {}) or {}
    own = m.get(fmt) or []
    return own if len(own) >= 3 else (m.get("short") or own)


def pick(fmt: str, recent: list[str]) -> dict | None:
    """The most wanted topic none of our last FRESH videos covered (the most wanted one when all were)."""
    ranked = topics(fmt)
    if not ranked:
        return None
    used = set(recent[:FRESH])
    return next((t for t in ranked if t["id"] not in used), ranked[0])


def brief(t: dict, fmt: str = "short") -> str:
    """The topic as the writer reads it: first in its notes, ahead of every other rule."""
    lines = [f"- \"{p['title'][:90]}\": {p['views']:,} views in {p['days']:g} days on a channel of "
             f"{p['subs']:,} subscribers" for p in t["proof"]]
    return (f"TOPIC FROM THE MARKET (follow it): ADHD viewers on YouTube are watching videos about {t['name']} right "
            f"now. These recent videos prove it:\n" + "\n".join(lines) + "\nMake this video about that same viewer "
            "need: what they recognise and feel in it. Tell it our own way, in our own story and words; never copy "
            "a title, a joke or an idea from these videos.")


def titles(fmt: str = "short", topic_id: str | None = None, n: int = 8) -> list[str]:
    """Titles that earned their views now, the given topic's first: packaging reads them for how titles are said."""
    ranked = topics(fmt)
    first = [p["title"] for t in ranked if t["id"] == topic_id for p in t["proof"]]
    rest = [p["title"] for t in ranked if t["id"] != topic_id for p in t["proof"][:1]]
    return (first + rest)[:n]


def report_line(fmt: str = "short", n: int = 3) -> str:
    ranked = topics(fmt)[:n]
    return "; ".join(f"{t['name']} ({t['count']} videos)" for t in ranked)
