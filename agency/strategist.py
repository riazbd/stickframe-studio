"""Decides what to make next and learns from the numbers.

- pick_niche: explore every testing niche until it has a fair sample, then exploit by weight.
- score: one number per video from views, retention and subscribers, measured at a comparable age.
- review (weekly): re-weights niches, kills clear losers, asks the free LLM for concrete lessons from the best and
  worst videos, and may open a new niche to test. Lessons go into every future script.
"""
from __future__ import annotations

import json
import math
import random
import time

from . import db, market, playbook
from .factory import Factory


def ensure_niches() -> None:
    if db.rows("SELECT id FROM niches LIMIT 1"):
        _sync_niches()
        return
    for n in playbook.NICHES:
        db.execute("INSERT INTO niches (id,name,style,pillar,audience,topic,direction,queries,status,weight,created_at) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?)", (n["id"], n["name"], n["style"], n["pillar"], n["audience"], n["topic"],
                                                     n["direction"], json.dumps(n["queries"]), "testing", 1.0, time.time()))
    db.log("strategy", f"Started niche portfolio: {', '.join(n['name'] for n in playbook.NICHES)}")


_SYNCED = ("name", "style", "pillar", "audience", "topic", "direction")


def _sync_niches() -> None:
    """The playbook owns its niches' style and brief: a change there reaches the live ledger on the next tick
    (the money series stayed on the whiteboard for a day because only the first run seeded the table).
    Weight and status stay the review's. A niche the agency invented on a retired style moves to the default."""
    for n in playbook.NICHES:
        row = db.rows("SELECT * FROM niches WHERE id=?", (n["id"],))
        if not row:
            db.execute("INSERT INTO niches (id,name,style,pillar,audience,topic,direction,queries,status,weight,created_at) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?,?)", (n["id"], n["name"], n["style"], n["pillar"], n["audience"],
                                                         n["topic"], n["direction"], json.dumps(n["queries"]), "testing",
                                                         1.0, time.time()))
            db.log("strategy", f"Added niche {n['name']}")
            continue
        changed = [k for k in _SYNCED if row[0].get(k) != n[k]]
        if changed or json.loads(row[0].get("queries") or "[]") != n["queries"]:
            db.execute("UPDATE niches SET name=?, style=?, pillar=?, audience=?, topic=?, direction=?, queries=? WHERE id=?",
                       (n["name"], n["style"], n["pillar"], n["audience"], n["topic"], n["direction"],
                        json.dumps(n["queries"]), n["id"]))
            if "style" in changed:
                db.log("strategy", f"{n['name']} moves from {row[0].get('style')} to {n['style']} (playbook)")
    own = {n["id"] for n in playbook.NICHES}
    # Owner (2026-12-13): the channel is ADHD Riot and every video is about ADHD. A niche that is neither the
    # playbook's nor an ADHD angle the review opened (id "adhd_...") is retired; its history stays in the ledger.
    for r in db.rows("SELECT id, name, status FROM niches"):
        if r["id"] not in own and not r["id"].startswith("adhd_") and r["status"] != "killed":
            db.execute("UPDATE niches SET status='killed' WHERE id=?", (r["id"],))
            db.log("strategy", f"{r['name']} retired: every video on {playbook.CHANNEL} is about ADHD")
    for r in db.rows("SELECT id, name, style FROM niches"):
        if r["id"] not in own and r["style"] != playbook.ENGINE:
            db.execute("UPDATE niches SET style=? WHERE id=?", (playbook.ENGINE, r["id"]))
            db.log("strategy", f"{r['name']} moves from {r['style']} to the one engine {playbook.ENGINE}")


def niches(active_only: bool = True) -> list[dict]:
    out = []
    for n in db.rows("SELECT * FROM niches"):
        n["queries"] = json.loads(n["queries"] or "[]")
        if not active_only or n["status"] != "killed":
            out.append(n)
    return out


def _count(niche_id: str, statuses: tuple) -> int:
    q = ",".join("?" * len(statuses))
    return db.rows(f"SELECT COUNT(*) n FROM videos WHERE niche=? AND status IN ({q})", (niche_id, *statuses))[0]["n"]


JUDGE_WINDOW = 3          # a niche whose last 3 judged videos all failed the visual judge is "failing"
FAILING_SHARE = 0.15      # a failing niche keeps a small share, so a fix to its style still gets judged
_JUDGED = ("ready", "scheduled", "published", "rejected")


def judge_failing(niche_id: str) -> bool:
    """True when the niche's last JUDGE_WINDOW judged videos were all rejected by the visual judge. Rejected videos
    never count toward a niche's sample, so without this a failing style kept the exploration slot forever."""
    q = ",".join("?" * len(_JUDGED))
    last = db.rows(f"SELECT status FROM videos WHERE niche=? AND status IN ({q}) ORDER BY created_at DESC LIMIT ?",
                   (niche_id, *_JUDGED, JUDGE_WINDOW))
    return len(last) >= JUDGE_WINDOW and all(r["status"] == "rejected" for r in last)


def pick_niche() -> dict:
    act = niches()
    failing = {n["id"] for n in act if judge_failing(n["id"])}
    if failing and len(failing) < len(act):
        if random.random() < FAILING_SHARE:  # a probe: does the failing style pass the judge yet?
            return random.choice([n for n in act if n["id"] in failing])
        act = [n for n in act if n["id"] not in failing]  # otherwise make what passes the judge
    # Exploration: any niche without a fair sample yet gets the slot, least-sampled first.
    under = [(n, _count(n["id"], ("published", "scheduled", "ready", "producing"))) for n in act if n["status"] == "testing"]
    under = [(n, c) for n, c in under if c < playbook.MIN_SAMPLE_PER_NICHE]
    if under:
        return min(under, key=lambda t: t[1])[0]
    total = sum(max(n["weight"], 0.05) for n in act)
    r = random.uniform(0, total)
    for n in act:
        r -= max(n["weight"], 0.05)
        if r <= 0:
            return n
    return act[-1]


def series_for(niche_id: str) -> dict | None:
    """The niche's series with the next episode number (finished videos so far + 1; rejected ones don't count)."""
    base = getattr(playbook, "SERIES", {}).get(niche_id)
    if not base:
        return None
    done = _count(niche_id, ("ready", "scheduled", "published"))
    return {**base, "episode": done + 1}


def _recent_plans(niche_id: str | None, n: int) -> list[dict]:
    q = "SELECT experiment FROM videos WHERE experiment IS NOT NULL" + (" AND niche=?" if niche_id else "") + \
        " ORDER BY created_at DESC LIMIT ?"
    out = []
    for r in db.rows(q, ((niche_id, n) if niche_id else (n,))):
        try:
            out.append((json.loads(r["experiment"] or "{}") or {}).get("plan") or {})
        except (TypeError, ValueError):
            continue
    return out


def pick_length() -> dict:
    """A Short's length band, by weight. The weekly review can move the weights (kv 'length_weights')."""
    w = db.kv_get("length_weights", {}) or {}
    bands = playbook.SHORT_LENGTHS
    weights = [max(float(w.get(b["id"], b["weight"])), 0.02) for b in bands]
    return random.choices(bands, weights=weights, k=1)[0]


def pick_form(niche_id: str) -> dict:
    """A story form that suits the niche and wasn't used in its last few videos."""
    fit = [f for f in playbook.STORY_FORMS if not f["niches"] or niche_id in f["niches"]]
    recent = [p.get("form") for p in _recent_plans(niche_id, max(1, len(fit) // 2))]
    fresh = [f for f in fit if f["id"] not in recent] or fit
    return random.choice(fresh)


def pick_setting() -> str:
    """A main setting not used in the channel's last dozen videos."""
    recent = {p.get("setting") for p in _recent_plans(None, 12)}
    fresh = [x for x in playbook.SETTINGS if x not in recent] or playbook.SETTINGS
    return random.choice(fresh)


def plan_for(niche: dict, fmt: str = "short") -> dict:
    """What makes this video different from the last ones: its market topic, length (Shorts), story form and main
    setting. The topic is the most wanted one on YouTube now that our last few videos didn't cover (market.pick)."""
    form = pick_form(niche["id"])
    plan = {"form": form["id"], "setting": pick_setting()}
    topic = market.pick(fmt, [p.get("topic") for p in _recent_plans(None, market.FRESH) if p.get("topic")])
    if topic:
        plan.update(topic=topic["id"], topic_name=topic["name"])
    if fmt == "short":
        L = pick_length()
        plan.update(length=L["id"], min_s=L["min_s"], max_s=L["max_s"])
    return plan


def with_topic(niche: dict, plan: dict) -> dict:
    """The niche as this video's writer and story check see it: its topic is the market's, inside the series."""
    if not plan.get("topic_name"):
        return niche
    return {**niche, "topic": f"{playbook.CHANNEL_TOPIC}: {plan['topic_name']}"}


def recent_titles(niche_id: str, n: int = 25) -> list[str]:
    """Titles and chosen idea titles of this niche's recent videos, rejected ones included: the Swing Set Short was
    rejected under the title "The Sunk Cost Trap: 40 Hours Lost" and the next idea was "The Shrinking Swing Set",
    because the idea's own title never reached the list (2026-12-13)."""
    out: list[str] = []
    for r in db.rows("SELECT title, idea FROM videos WHERE niche=? AND (title IS NOT NULL OR idea IS NOT NULL) "
                     "ORDER BY created_at DESC LIMIT ?", (niche_id, n)):
        idea = r.get("idea")
        try:
            idea = json.loads(idea) if isinstance(idea, str) else idea
        except ValueError:
            idea = None
        for t in (r.get("title"), (idea or {}).get("title") if isinstance(idea, dict) else None):
            t = " ".join(str(t or "").split())
            if t and t not in out:
                out.append(t)
    return out


def notes_for(niche: dict, fmt: str = "short", plan: dict | None = None) -> str:
    lessons = db.kv_get("lessons", []) or []
    plan = plan or {}
    topic = next((t for t in market.topics(fmt) if t["id"] == plan.get("topic")), None)
    length = next((L for L in playbook.SHORT_LENGTHS if L["id"] == plan.get("length")), None)
    # the market's topic goes first: the notes are cut at 4,000 characters, and nothing outranks what viewers watch
    parts = ([market.brief(topic, fmt)] if topic else []) + [
        playbook.LONG_RULES if fmt == "long" else playbook.shorts_rules(length), playbook.AUDIENCE_RULES,
        f"NICHE DIRECTION: {niche['direction']}"]
    form = next((f for f in playbook.STORY_FORMS if f["id"] == plan.get("form")), None)
    if form:
        parts.append(f"STORY FORM FOR THIS EPISODE: {form['text']}")
    if plan.get("setting"):
        parts.append(f"MAIN SETTING: {plan['setting']} (use it unless the idea truly needs another place; other scenes "
                     "can move to nearby places).")
    series = series_for(niche["id"])
    if series:
        parts.append(f"SERIES: this is episode {series['episode']} of our series \"{series['name']}\". Each episode stands "
                     f"alone. If the video ends on a CTA, use exactly: \"{series['cta']}\"")
    if lessons:
        parts.append("LESSONS FROM OUR OWN ANALYTICS (highest priority):\n- " + "\n- ".join(lessons[:8]))
    fixes = [f.split("] ", 1)[-1] for f in (db.kv_get("judge_fixes", []) or []) if f.startswith(f"[{niche['id']}]")]
    if fixes:
        parts.append("VISUAL EDITOR FEEDBACK ON OUR LAST VIDEOS (fix these):\n- " + "\n- ".join(fixes[-5:]))
    made = recent_titles(niche["id"], 25)
    if made:
        parts.append("ALREADY MADE - pick a clearly different topic and effect:\n- " + "\n- ".join(t[:80] for t in made))
    return "\n\n".join(parts)


def storyboard_notes_for(niche: dict, fmt: str = "short") -> str:
    parts = [playbook.LONG_STORYBOARD_RULES if fmt == "long" else playbook.STORYBOARD_RULES]
    host = (getattr(playbook, "SERIES", {}).get(niche["id"]) or {}).get("host")
    if host:
        parts.append(f"RECURRING HOST: the lead character (the 'you' of the story or the presenter) is always "
                     f"character_id \"{host}\". Other characters only when the narration needs them.")
    fixes = [f.split("] ", 1)[-1] for f in (db.kv_get("judge_fixes", []) or []) if f.startswith(f"[{niche['id']}]")]
    if fixes:
        parts.append("EDITOR FEEDBACK ON OUR LAST VIDEOS (fix these):\n- " + "\n- ".join(fixes[-5:]))
    return "\n\n".join(parts)


def latest_snapshot(vid: str) -> dict | None:
    r = db.rows("SELECT * FROM snapshots WHERE video_id=? ORDER BY taken_at DESC LIMIT 1", (vid,))
    return r[0] if r else None


def score(snap: dict | None) -> float | None:
    """~0-10. Views dominate (log scale), retention and subscribers break ties."""
    if not snap:
        return None
    v = math.log10(max(snap["views"] or 0, 1) + 1) * 2.5            # 100 views ~5, 10k ~10
    ret = min((snap["avg_pct"] or 0) / 100.0, 1.5) * 2.0            # 75% watched -> 1.5, loops > 100%
    subs = min((snap["subs"] or 0) / max(snap["views"] or 1, 1) * 1000, 3.0)
    return round(v + ret + subs, 2)


def performance(min_age_h: float = 48) -> list[dict]:
    cutoff = time.time() - min_age_h * 3600
    out = []
    # Shorts only: a long video's views grow on another curve and would skew the niche weights
    for v in db.rows("SELECT * FROM videos WHERE status='published' AND COALESCE(fmt,'short')='short' AND publish_at < ?",
                     (cutoff,)):
        s = latest_snapshot(v["id"])
        sc = score(s)
        if sc is not None:
            out.append({**v, "snap": s, "score": sc})
    return out


def review(factory: Factory) -> str:
    """Weekly: re-weight niches, kill losers, learn lessons, maybe open a new niche. Returns a report."""
    perf = performance()
    lines = []
    by_niche: dict[str, list[float]] = {}
    for p in perf:
        by_niche.setdefault(p["niche"], []).append(p["score"])
    act = niches()
    if by_niche:
        best = max(sum(s) / len(s) for s in by_niche.values())
        for n in act:
            s = by_niche.get(n["id"])
            if not s:
                continue
            avg = sum(s) / len(s)
            w = round(math.exp((avg - best) / 1.5), 3)           # best niche 1.0; 3 points behind ~0.14
            status = n["status"]
            if len(s) >= playbook.MIN_SAMPLE_PER_NICHE:
                status = "killed" if avg < best - 2.5 else ("winner" if avg >= best - 0.01 else "testing")
            db.execute("UPDATE niches SET weight=?, status=? WHERE id=?", (w, status, n["id"]))
            lines.append(f"{n['name']}: {len(s)} videos, score {avg:.1f} -> weight {w}, {status}")
    lines += _weigh_lengths(perf)
    lines += _weigh_looks(factory, perf)
    lines += _tune_slots(perf)
    lessons = _learn(factory, perf)
    if lessons:
        lines.append("New lessons:\n- " + "\n- ".join(lessons))
    if any(n["status"] == "killed" for n in niches(False)) and len(niches()) < 3:
        new = _new_niche(factory)
        if new:
            lines.append(f"Opened a new niche to test: {new}")
    rep = "\n".join(lines) or "Not enough data yet (videos need ~48 h before they are judged)."
    db.log("review", rep)
    return rep


def publish_slots() -> list[str]:
    """The Shorts' upload times (UTC): the playbook's, as the weekly review has tuned them."""
    got = db.kv_get("publish_slots", None)
    return list(got) if got else list(playbook.PUBLISH_SLOTS_UTC)


def _tune_slots(perf: list[dict]) -> list[str]:
    """Score each upload time by its Shorts. Once three times have a fair sample, the worst is replaced by an untried
    time when it is clearly behind the best. One change a week, so each change can be measured."""
    slots = publish_slots()
    by: dict[str, list[float]] = {}
    for p in perf:
        if p.get("publish_at"):
            hhmm = time.strftime("%H:%M", time.gmtime(p["publish_at"]))
            if hhmm in slots:
                by.setdefault(hhmm, []).append(p["score"])
    ready = {k: sum(v) / len(v) for k, v in by.items() if len(v) >= playbook.SLOT_SAMPLE}
    lines = [f"Upload time {k} UTC: {len(by[k])} Shorts, score {ready[k]:.1f}" for k in sorted(ready)]
    if len(ready) < 3:
        return lines
    best, worst = max(ready.values()), min(ready, key=ready.get)
    if ready[worst] > best - playbook.SLOT_DROP_GAP:
        return lines
    tried = set(db.kv_get("slots_tried", []) or []) | set(slots)
    fresh = [c for c in playbook.SLOT_CANDIDATES_UTC if c not in tried]
    if not fresh:
        return lines
    new = sorted([s for s in slots if s != worst] + [fresh[0]])
    db.kv_set("publish_slots", new)
    db.kv_set("slots_tried", sorted(tried | {fresh[0]}))
    return lines + [f"Upload time {worst} UTC dropped (score {ready[worst]:.1f} vs best {best:.1f}); trying {fresh[0]} UTC"]


LENGTH_SAMPLE = 4   # published Shorts of a length before its weight moves


def _plan(p: dict) -> dict:
    try:
        return (json.loads(p.get("experiment") or "{}") or {}).get("plan") or {}
    except (TypeError, ValueError):
        return {}


def _weigh_lengths(perf: list[dict]) -> list[str]:
    """Shorts of each length band are scored like niches: the best band keeps its weight, a band 3 points behind
    drops to a small share (never zero, so a change in taste still shows)."""
    by: dict[str, list[float]] = {}
    for p in perf:
        L = _plan(p).get("length")
        if L:
            by.setdefault(L, []).append(p["score"])
    ready = {k: sum(v) / len(v) for k, v in by.items() if len(v) >= LENGTH_SAMPLE}
    if len(ready) < 2:
        return []
    best = max(ready.values())
    top = max(b["weight"] for b in playbook.SHORT_LENGTHS)
    w = {k: round(max(0.08, top * math.exp((avg - best) / 1.5)), 3) for k, avg in ready.items()}
    db.kv_set("length_weights", {**(db.kv_get("length_weights", {}) or {}), **w})
    return [f"Short length {k}: {len(by[k])} videos, score {ready[k]:.1f} -> weight {w[k]}" for k in sorted(ready)]


LOOK_SAMPLE = 2    # videos with a look before its weight moves


def _exp(v: dict) -> dict:
    try:
        return json.loads(v.get("experiment") or "{}") or {}
    except (TypeError, ValueError):
        return {}


def look_weights(perf: list[dict]) -> dict:
    """How likely each look (grade, caption look, camera) is to be chosen next, from results, not from what the last
    videos happened to look like: every judged video's score, and once Shorts have been out 48 h their YouTube score
    (views, how much was watched, subscribers). A look that keeps scoring under the average is chosen less, one that
    scores over it more; neither ever drops out, so a change of taste can still show."""
    from backend.rendering import treatment
    judged = []
    for v in db.rows("SELECT experiment FROM videos WHERE experiment LIKE '%\"look\"%' ORDER BY created_at DESC LIMIT 300"):
        e = _exp(v)
        sc = (e.get("judge") or {}).get("score")
        if isinstance(sc, (int, float)) and not isinstance(sc, bool):
            judged.append({"treatment": e.get("look"), "score": float(sc)})
    watched = [{"treatment": _exp(p).get("look"), "score": p["score"]} for p in perf]
    by_judge = treatment.learn(judged, LOOK_SAMPLE)
    by_views = treatment.learn(watched, LOOK_SAMPLE)
    out: dict = {}
    for part in ("grade", "captions", "camera"):
        names = set((by_judge.get(part) or {})) | set((by_views.get(part) or {}))
        w = {k: round(min(treatment.MAX_W, max(treatment.MIN_W, (by_judge.get(part) or {}).get(k, 1.0)
                                                * (by_views.get(part) or {}).get(k, 1.0))), 3) for k in sorted(names)}
        if w:
            out[part] = w
    return out


def _weigh_looks(factory: Factory, perf: list[dict]) -> list[str]:
    w = look_weights(perf)
    if not w:
        return []
    try:
        factory.put("/settings", {"look_weights": w})
    except Exception as e:  # noqa: BLE001 - the studio keeps its last weights
        db.log("review", f"look weights not saved: {e}")
        return []
    return [f"Looks ({part}): " + ", ".join(f"{k} {v}" for k, v in sorted(ws.items())) for part, ws in w.items()]


def _learn(factory: Factory, perf: list[dict]) -> list[str]:
    if len(perf) < 6:
        return []
    perf.sort(key=lambda p: p["score"], reverse=True)

    def row(p):
        idea = json.loads(p["idea"] or "{}")
        s = p["snap"]
        plan = _plan(p)
        return {"niche": p["niche"], "title": p["title"], "hook": idea.get("hook"), "views": s["views"],
                "avg_view_pct": s["avg_pct"], "subs": s["subs"], "length": plan.get("length"), "story_form": plan.get("form"),
                "setting": plan.get("setting")}
    prompt = (f"You are the growth analyst of {playbook.CHANNEL}, a faceless animated YouTube Shorts channel about "
              f"{playbook.CHANNEL_TOPIC}. Below are our best and worst "
              "videos with real analytics. Find the patterns that explain the difference (hook type, topic, title, "
              "emotion, length, story form, setting). Return ONLY JSON: {\"lessons\": [\"5 short, concrete, actionable rules for the next "
              "scripts and titles, each under 25 words\"]}\n\nBEST:\n" + json.dumps([row(p) for p in perf[:5]], ensure_ascii=False) +
              "\n\nWORST:\n" + json.dumps([row(p) for p in perf[-5:]], ensure_ascii=False) +
              "\n\nPrevious lessons (keep the ones still supported):\n" + json.dumps(db.kv_get("lessons", []), ensure_ascii=False))
    try:
        data = factory.ask_json(prompt, 900)
        lessons = [str(x)[:200] for x in data.get("lessons", []) if str(x).strip()][:8]
    except Exception as e:  # untrusted model output or provider outage: keep the old lessons
        db.log("review", f"lesson step skipped: {e}")
        return []
    if lessons:
        db.kv_set("lessons", lessons)
    return lessons


def _new_niche(factory: Factory) -> str | None:
    tried = [n["name"] for n in niches(False)]
    prompt = (f"Our faceless animated English YouTube Shorts channel is {playbook.CHANNEL}: every video is about "
              f"{playbook.CHANNEL_TOPIC}. Propose ONE new ADHD angle (a series) with proven demand, that a cartoon "
              "with people, real places, weather and day or night scenes can show well. "
              f"Already tried: {tried}. Rules for every video: {playbook.ADHD_CARE} "
              "Return ONLY JSON: {\"id\": \"short_slug\", \"name\": \"...\", "
              "\"pillar\": \"...\", \"audience\": \"...\", \"topic\": \"...\", \"direction\": \"2 sentences on what each "
              "video does\", \"queries\": [\"3 YouTube search queries for this niche\"]}")
    try:
        d = factory.ask_json(prompt, 600)
        if not d.get("id"):
            return None
        nid = "".join(ch for ch in str(d["id"]).lower() if ch.isalnum() or ch == "_")[:19]
        nid = nid if nid.startswith("adhd_") else "adhd_" + nid   # an ADHD angle, so the retire step keeps it
        if not nid or db.rows("SELECT id FROM niches WHERE id=?", (nid,)):
            return None
        db.execute("INSERT INTO niches (id,name,style,pillar,audience,topic,direction,queries,status,weight,created_at) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   (nid, str(d["name"])[:60], playbook.ENGINE, str(d.get("pillar", ""))[:60], str(d.get("audience", ""))[:80],
                    str(d.get("topic", ""))[:200], (str(d.get("direction", ""))[:400] + " " + playbook.ADHD_CARE),
                    json.dumps([str(q)[:80] for q in d.get("queries", [])][:4]), "testing", 1.0, time.time()))
        return str(d["name"])[:60]
    except Exception as e:
        db.log("review", f"new-niche step skipped: {e}")
        return None
