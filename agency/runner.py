"""The hourly heartbeat. Each tick is idempotent and safe to interrupt:

1. read the market: what ADHD viewers watch on YouTube now, by topic (once a day); every video takes its topic from it
2. measure every published video (YouTube stats + Analytics)
3. mark scheduled videos that went live, and pin their engagement comment
4. keep a backlog of finished videos (produce one per tick at most)
5. upload finished videos into the next free publishing slot (YouTube publishes them at that time)
6. daily Telegram report; weekly review that re-weights niches and learns lessons
"""
from __future__ import annotations

import calendar
import json
import os
import re
import time
from pathlib import Path

from . import backup, db, judge, market, packaging, playbook, strategist, storage, telegram, youtube
from .factory import Factory, FactoryError, VoiceWait

LOCK = db.DB_PATH.parent / "agency.lock"
HOLD = db.DB_PATH.parent / "agency.hold"  # deploy/ship.sh puts it here while it waits to swap the server
HOLD_MAX_AGE = 2 * 3600
DEPLOYED = db.DB_PATH.parent / "agency.deployed"  # deploy/ship.sh writes it just before it swaps the server
DEPLOY_CUT_S = 1800  # a mark this fresh means the restart the startup tick sees was that deploy


def deploy_hold() -> bool:
    """A deploy is waiting for this tick: don't start a video it would cut off."""
    try:
        return time.time() - HOLD.stat().st_mtime < HOLD_MAX_AGE
    except OSError:
        return False


def voice_open(f: Factory, fmt: str) -> bool:
    """A video is started only when it can get its voice: Orpheus or Chatterbox on Kaggle, never left waiting on a
    run stuck in Kaggle's queue. 2026-12-14: a Short started with no voice to be had, painted, waited an hour and a
    half and failed. Logged once an hour at most."""
    try:
        r = f.get("/tts/open", params={"fmt": fmt})
    except Exception:  # noqa: BLE001 - a check that cannot run never stops the channel
        return True
    if r.get("open", True):
        return True
    if time.time() - float(db.kv_get("voice_closed_logged") or 0) > 3000:
        db.log("tick", f"not starting a {'long video' if fmt == 'long' else 'Short'}: no voice to be had now "
                       f"({str(r.get('how', ''))[:200]})")
        db.kv_set("voice_closed_logged", time.time())
    return False


def cut_by_deploy() -> bool:
    """The restart that just cut a video off was a deploy (ship.sh marks each swap), not a crash. Each mark is
    read once, so a later crash is never taken for it."""
    try:
        m = DEPLOYED.stat().st_mtime
    except OSError:
        return False
    if m <= float(db.kv_get("deploy_seen") or 0):
        return False
    db.kv_set("deploy_seen", m)
    return time.time() - m < DEPLOY_CUT_S


class Busy(Exception):
    pass


def _proc_start(pid: int) -> str | None:
    """Start time of a live process (Linux /proc), or None if it is gone or this is not Linux."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return None


def _owner_alive(text: str) -> bool | None:
    """True/False when the lock's owner can be checked (Linux), None when it cannot (then age decides)."""
    try:
        pid_s, _, start = text.strip().partition(":")
        pid = int(pid_s)
    except ValueError:
        return False
    if not os.path.isdir("/proc"):
        return None
    now = _proc_start(pid)
    return now is not None and (not start or now == start)


def _lock():
    if LOCK.exists():
        alive = _owner_alive(LOCK.read_text(errors="ignore"))
        fresh = time.time() - LOCK.stat().st_mtime < 3 * 3600
        if alive or (alive is None and fresh):
            raise Busy("another tick is running")
        db.log("tick", "removed a stale tick lock (its process is gone)")
    LOCK.write_text(f"{os.getpid()}:{_proc_start(os.getpid()) or ''}")


def _unlock():
    try:
        LOCK.unlink()
    except FileNotFoundError:
        pass


# ---------------------------------------------------------------- measuring
def measure() -> None:
    vids = db.rows("SELECT * FROM videos WHERE status IN ('scheduled','published') AND yt_id IS NOT NULL")
    if not vids:
        return
    ids = [v["yt_id"] for v in vids]
    try:
        stats = youtube.video_stats(ids)
        first = min(v["publish_at"] or time.time() for v in vids)
        ana = youtube.analytics(ids, time.strftime("%Y-%m-%d", time.gmtime(first - 86400)))
    except youtube.YouTubeError as e:
        db.log("measure", f"skipped: {e}")
        return
    now = time.time()
    for v in vids:
        s, a = stats.get(v["yt_id"]), ana.get(v["yt_id"], {})
        if not s:
            if v["status"] == "published":
                db.log("measure", f"{v['title']}: not found on YouTube (removed?)")
                db.update_video(v["id"], status="removed")
            continue
        if v["status"] == "scheduled" and (v["publish_at"] or 0) <= now and s["privacy"] == "public":
            db.update_video(v["id"], status="published")
            v["status"] = "published"
            _pin(v)
        if v["status"] != "published":
            continue
        age_h = (now - (v["publish_at"] or now)) / 3600
        db.execute("INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (v["id"], now, round(age_h, 1), s["views"], s["likes"], s["comments"], a.get("avg_pct"), a.get("avg_sec"),
                    a.get("subs"), a.get("engaged")))


def _pin(v: dict) -> None:
    idea = json.loads(v["idea"] or "{}")
    text = idea.get("comment") or playbook.PINNED_COMMENTS["default"]
    try:
        youtube.comment(v["yt_id"], text)
    except youtube.YouTubeError as e:
        db.log("publish", f"comment failed on {v['yt_id']}: {e}")


# ---------------------------------------------------------------- producing
def backlog() -> int:
    """Finished Shorts waiting to go out (long videos have their own slot and don't fill the Shorts queue)."""
    return db.rows("SELECT COUNT(*) n FROM videos WHERE status IN ('ready','scheduled') AND COALESCE(fmt,'short')='short' "
                   "AND (publish_at IS NULL OR publish_at > ?)", (time.time(),))[0]["n"]


def long_due(now: float | None = None) -> bool:
    """A long video is due on a long-video weekday when none was made in the last few days and today's long
    attempts aren't used up."""
    now = now or time.time()
    cfg = playbook.LONG
    if time.gmtime(now).tm_wday not in cfg["weekdays_utc"]:
        return False
    good = db.rows("SELECT COUNT(*) n FROM videos WHERE fmt='long' AND status IN ('producing','ready','scheduled','published') "
                   "AND created_at > ?", (now - cfg["gap_days"] * 86400,))[0]["n"]
    tries = db.rows("SELECT COUNT(*) n FROM videos WHERE fmt='long' AND created_at > ? "
                    "AND NOT (status='failed' AND COALESCE(error,'') LIKE 'interrupted%')", (now - 86400,))[0]["n"]
    return not good and tries < cfg["attempts_per_day"]


def watch_url(v: dict) -> str:
    return (f"https://youtube.com/watch?v={v['yt_id']}" if (v.get("fmt") or "short") == "long"
            else f"https://youtube.com/shorts/{v['yt_id']}")


def attempts_today() -> dict:
    """Attempts and good videos in the last 24 h. A video cut off by a restart or deploy is the server's fault,
    not the idea's, so it doesn't use up one of the day's attempts; nor does a video the owner took off the schedule
    (2026-12-13: three owner hold-backs kept the agency idle at the cap for hours). Shorts only: long videos have their own daily
    attempts (playbook.LONG), and two long tries used to stop the day's Shorts."""
    return db.rows("SELECT COUNT(*) n, SUM(status NOT IN ('failed','rejected')) good FROM videos WHERE created_at > ? "
                   "AND COALESCE(fmt,'short')='short' AND NOT (status='failed' AND COALESCE(error,'') LIKE 'interrupted%') "
                   "AND COALESCE(error,'') NOT LIKE 'held back by the owner%'",
                   (max(time.time() - 86400, playbook.CAP_COUNTS_FROM, getattr(playbook, "LIMITS_RESET_AT", 0)),))[0]


_PROJECT_MSG = re.compile(r"^project (prj_[A-Za-z0-9]+)\b")


def _produce_log(vid: str, msg: str) -> None:
    """The video's log line; the project id is kept on the row as soon as the project exists, so a video that fails
    or is cut off later still has its media swept (they were never swept: 413 MB on 2026-12-13)."""
    db.log("produce", f"{vid}: {msg}")
    m = _PROJECT_MSG.match(msg or "")
    if m:
        db.update_video(vid, project_id=m.group(1))


def produce_one(f: Factory, fmt: str = "short") -> dict | None:
    niche = strategist.pick_niche()
    vid = f"v{int(time.time())}"
    now = time.time()
    db.execute("INSERT INTO videos (id,niche,fmt,status,created_at,updated_at,attempts) VALUES (?,?,?,?,?,?,1)",
               (vid, niche["id"], fmt, "producing", now, now))
    plan = strategist.plan_for(niche, fmt)
    db.update_video(vid, experiment={"niche": niche["id"], "plan": plan})
    db.log("produce", f"{vid}: making a {niche['name']} {'long video' if fmt == 'long' else plan.get('length', '') + ' short'} "
                      f"({plan['form']}, {plan['setting']}; market topic: {plan.get('topic_name') or 'none'})")
    niche = strategist.with_topic(niche, plan)
    try:
        out = f.produce(f"Agency {vid} - {niche['name']}", niche, strategist.notes_for(niche, fmt, plan), fmt=fmt,
                        log=lambda m: _produce_log(vid, m), storyboard_notes=strategist.storyboard_notes_for(niche, fmt),
                        plan=plan, recent=strategist.recent_titles(niche["id"], 10),
                        on_project=lambda pid: db.update_video(vid, project_id=pid))
    except VoiceWait as e:
        park(vid, str(e))
        return None
    except (FactoryError, Exception) as e:  # one failed video never stops the channel
        db.update_video(vid, status="failed", error=str(e)[:1000])
        db.log("produce", f"{vid} failed: {str(e)[:300]}")
        return None
    return _finish(f, vid, niche, plan, fmt, out)


PARK_MAX_S = 30 * 3600   # a video kept for its voice this long is let go (Orpheus's free day resets within 24 h)
PARK_TRIES = 3           # and so is one that found no voice this many times


def park(vid: str, why: str) -> None:
    """Keep a video whose voice could not be had: its script, storyboard and paintings wait for a free voice.
    2026-12-14: with Orpheus spent and Kaggle starting no run, a painted Short failed after its voice wait and all
    of its work went with it."""
    parked = dict(db.kv_get("parked", {}) or {})
    rec = parked.get(vid) or {"since": time.time(), "tries": 0}
    rec["tries"] = int(rec.get("tries", 0)) + 1
    if rec["tries"] > PARK_TRIES or time.time() - float(rec["since"]) > PARK_MAX_S:
        parked.pop(vid, None)
        db.kv_set("parked", parked)
        db.update_video(vid, status="failed", error=f"no voice to be had after {rec['tries'] - 1} waits: {why}"[:1000])
        db.log("produce", f"{vid} failed: still no voice after {rec['tries'] - 1} waits")
        return
    parked[vid] = rec
    db.kv_set("parked", parked)
    db.update_video(vid, status="waiting_voice", error=why[:1000])
    db.log("produce", f"{vid} kept for its voice ({why[:200]}); carried on once a voice is free")


def unpark(f: Factory) -> bool:
    """Carry on the oldest video kept for its voice, once a voice can be had. True when one was carried on."""
    rows = db.rows("SELECT * FROM videos WHERE status='waiting_voice' AND project_id IS NOT NULL ORDER BY created_at")
    parked = dict(db.kv_get("parked", {}) or {})
    keep = {k: v for k, v in parked.items() if k in {r["id"] for r in rows}}
    if keep != parked:
        db.kv_set("parked", keep)
    for r in rows:
        fmt = r.get("fmt") or "short"
        if not voice_open(f, fmt):
            continue
        db.update_video(r["id"], status="producing")
        db.log("produce", f"{r['id']}: a voice is free again; carrying it on")
        resume_cut(f, r, by_deploy=True)   # waiting for a voice is not the video's fault: no attempt is used
        return True
    return False


RESUMES = 2  # a video a crash cuts off is carried on at most this many times (a video that crashes the server stops)


def resume_cut(f: Factory, row: dict, by_deploy: bool = False) -> dict | None:
    """Carry on a video a restart cut off (see Factory.resume). One with no approved script yet starts over as a
    fresh video instead: ideas and a script take minutes, a painted and narrated video takes hours.
    2026-12-14: three deploys in an hour cut one Short off three times, and the third failed it while its voice
    waited in Kaggle's queue. A deploy is not the video's fault: only crashes count toward RESUMES."""
    vid, fmt, pid = row["id"], row.get("fmt") or "short", row["project_id"]
    exp = json.loads(row.get("experiment") or "{}")
    niche = next((n for n in strategist.niches() if n["id"] == (row.get("niche") or exp.get("niche"))), None)
    if niche is None or (not by_deploy and int(row.get("attempts") or 1) > RESUMES):
        db.update_video(vid, status="failed", error="interrupted (server restart)")
        f.drop_jobs(pid)
        return None
    try:
        f.drop_jobs(pid)
        if not by_deploy:
            db.update_video(vid, attempts=int(row.get("attempts") or 1) + 1)
        out = f.resume(pid, fmt, lambda m: _produce_log(vid, m))
    except VoiceWait as e:
        park(vid, str(e))
        return None
    except (FactoryError, Exception) as e:  # noqa: BLE001 - one failed video never stops the channel
        db.update_video(vid, status="failed", error=str(e)[:1000])
        db.log("produce", f"{vid} failed after the restart: {str(e)[:300]}")
        return None
    if out is None:
        db.update_video(vid, status="failed", error="interrupted (server restart) before its script was approved")
        return None
    return _finish(f, vid, niche, exp.get("plan") or {}, fmt, out)


def _finish(f: Factory, vid: str, niche: dict, plan: dict, fmt: str, out: dict) -> dict | None:
    if fmt == "short" and float(out.get("duration") or 0) > playbook.SHORT_MAX_S:
        # over YouTube's Short length it would go out as an ordinary vertical video
        db.update_video(vid, status="rejected", project_id=out["project_id"], error=f"too long for a Short ({out['duration']:.0f}s)")
        db.log("produce", f"{vid} rejected: {out['duration']:.0f}s is too long for a Short")
        return None
    meta = packaging.build(f.ask_json, niche, out["idea"], out["script"], market.titles(fmt, plan.get("topic")), out["meta"],
                           series=strategist.series_for(niche["id"]), fmt=fmt)
    title = meta["title"]
    out["idea"]["comment"] = meta["pinned_comment"]
    db.update_video(vid, status="ready", project_id=out["project_id"], title=title, idea=out["idea"],
                    video_path=out["video"], thumb_path=out["thumb"], meta=meta,
                    experiment={"niche": niche["id"], "style": niche["style"], "duration": out.get("duration"),
                                "lessons": len(db.kv_get("lessons", []) or []), "plan": plan, "look": out.get("look")})
    storage.slim_render(out["project_id"], Path(out["video"]))
    script_text = " ".join(s.get("text", "") for s in out["script"].get("segments") or [])
    verdict = judge.judge(Path(out["video"]), script_text, float(out.get("duration") or 0), keep_sheet=storage.sheet_path(vid),
                          fmt=fmt)
    db.update_video(vid, experiment={"niche": niche["id"], "style": niche["style"], "duration": out.get("duration"),
                                     "lessons": len(db.kv_get("lessons", []) or []), "judge": verdict, "plan": plan,
                                     "story": getattr(f, "story", None), "look": out.get("look")})
    if verdict.get("verdict") == "unjudged":  # nothing unchecked reaches the channel
        db.update_video(vid, status="rejected", error="held: the visual judge could not run (" + str(verdict.get("reason", ""))[:300] + ")")
        db.log("produce", f"{vid} held back: the visual judge could not run: {title}")
        return None
    if verdict.get("verdict") == "fail":
        db.update_video(vid, status="rejected", error="judge: " + "; ".join(verdict.get("problems") or [])[:900])
        fixes = (db.kv_get("judge_fixes", []) or []) + [f"[{niche['id']}] {x}" for x in verdict.get("fixes") or []]
        db.kv_set("judge_fixes", fixes[-10:])
        db.log("produce", f"{vid} rejected by the visual judge ({verdict.get('score')}): {title}; in a row now 0")
        return None
    db.log("produce", f"{vid} ready: {title} ({out.get('duration', 0):.0f}s, judge {verdict.get('verdict')} "
                      f"{verdict.get('score', '-')}); {fmt}s passed in a row: {streak(fmt)}")
    return out


# ---------------------------------------------------------------- publishing
def _slots(after: float, n: int = 40, fmt: str = "short") -> list[float]:
    taken = {round(r["publish_at"]) for r in db.rows("SELECT publish_at FROM videos WHERE publish_at IS NOT NULL")}
    out, day = [], time.gmtime(after)
    base = calendar.timegm((day.tm_year, day.tm_mon, day.tm_mday, 0, 0, 0))
    times = [playbook.LONG["slot_utc"]] if fmt == "long" else strategist.publish_slots()
    for d in range(14):
        for hhmm in times:
            h, m = map(int, hhmm.split(":"))
            t = base + d * 86400 + h * 3600 + m * 60
            if t > after and round(t) not in taken:
                out.append(t)
    return sorted(out)[:n]


def publish_ready() -> int:
    n = 0
    for v in db.rows("SELECT * FROM videos WHERE status='ready' ORDER BY created_at"):
        lng = (v.get("fmt") or "short") == "long"
        slot = _slots(time.time() + 45 * 60, fmt="long" if lng else "short")[0]
        meta = json.loads(v["meta"] or "{}")
        tags = [t for t in (meta.get("tags") or []) if t][:15]
        desc = (meta.get("description") or "").strip()
        if not lng and "#shorts" not in desc.lower():
            desc = f"{desc}\n\n#shorts".strip()
        try:
            yt = youtube.upload(Path(v["video_path"]), v["title"], desc, tags, slot)
        except (youtube.YouTubeError, OSError) as e:
            db.log("publish", f"{v['id']} upload failed: {e}")
            db.update_video(v["id"], error=str(e)[:500])
            continue
        if v["thumb_path"] and Path(v["thumb_path"]).exists():
            youtube.set_thumbnail(yt, Path(v["thumb_path"]))
        db.update_video(v["id"], status="scheduled", yt_id=yt, publish_at=slot, error=None)
        when = time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(slot))
        db.log("publish", f"{v['id']} uploaded as {yt}, goes public {when}: {v['title']}")
        score = (json.loads(v["experiment"] or "{}").get("judge") or {}).get("score", "-")
        telegram.send_photo(storage.sheet_path(v["id"]), f"New {'long video' if lng else 'short'} scheduled ({when}), "
                                                         f"judge {score}\n{v['title']}\n{watch_url({**v, 'yt_id': yt})}")
        n += 1
    return n


# ---------------------------------------------------------------- reports
def streak(fmt: str = "short") -> int:
    """Shorts the visual judge passed in a row, newest first (the owner's goal, 2026-12-13: 10 in a row). A draft that
    never reached the judge (a script that failed its check, a render a deploy cut off, a judge that could not run)
    neither counts nor breaks it."""
    n = 0
    for v in db.rows("SELECT status, experiment FROM videos WHERE COALESCE(fmt,'short')=? ORDER BY created_at DESC LIMIT 200",
                     (fmt,)):
        try:
            verdict = (json.loads(v["experiment"] or "{}").get("judge") or {}).get("verdict")
        except (TypeError, ValueError):
            verdict = None
        if verdict == "pass":
            n += 1
        elif verdict == "fail":
            break
    return n


def daily_report() -> str:
    since = time.time() - 86400
    made = db.rows("SELECT * FROM videos WHERE created_at > ?", (since,))
    live = db.rows("SELECT * FROM videos WHERE status='published'")
    good = [v for v in made if v["status"] in ("ready", "scheduled", "published")]
    dropped = sum(1 for v in made if v["status"] in ("failed", "rejected"))
    lines = [f"StickFrame Agency - {time.strftime('%Y-%m-%d')}",
             f"New videos today: {len(good)}. Live videos: {len(live)}. Waiting to go out: {backlog()}."]
    for v in good:
        when = time.strftime("%d %b %H:%M UTC", time.gmtime(v["publish_at"])) if v["publish_at"] else "soon"
        lines.append(f"- {v['title'][:60]} ({when})" + (f" {watch_url(v)}" if v["yt_id"] else ""))
    if dropped:
        lines.append(f"Quality filter: {dropped} drafts did not meet the bar and were discarded. Only videos that pass go out.")
    lines.append(f"Shorts passed in a row: {streak()} (goal: 10).")
    wanted = market.report_line("short")
    if wanted:
        lines.append(f"What ADHD viewers watch most now: {wanted}.")
    top = []
    for v in live:
        s = strategist.latest_snapshot(v["id"])
        if s:
            top.append((s["views"], v["title"], s))
    top.sort(reverse=True)
    if top:
        lines.append("Top videos:")
        for views, title, s in top[:5]:
            pct = f", {s['avg_pct']:.0f}% watched" if s.get("avg_pct") else ""
            lines.append(f"- {title[:60]}: {views:,} views{pct}")
    total = sum(t[0] for t in top)
    lines.append(f"Total views: {total:,}")
    try:
        ch = youtube.channel()["statistics"]
        lines.append(f"Channel: {int(ch.get('subscriberCount', 0)):,} subscribers, {int(ch.get('viewCount', 0)):,} views")
    except Exception:
        pass
    return "\n".join(lines)


def tick(produce: bool = True) -> None:
    _lock()
    try:
        strategist.ensure_niches()
        # The tick holds the lock, so a row still marked "producing" was cut off (restart, deploy): it is carried on
        # below when it got as far as an approved script, and closed otherwise.
        cut = db.rows("SELECT * FROM videos WHERE status='producing' AND project_id IS NOT NULL")
        by_deploy = cut_by_deploy()
        db.execute("UPDATE videos SET status='failed', error='interrupted (server restart)' WHERE status='producing' "
                   "AND project_id IS NULL")
        f = Factory()
        f.ensure_up()
        if cut and (not produce or db.kv_get("paused")):
            for r in cut:
                db.update_video(r["id"], status="failed", error="interrupted (server restart)")
                f.drop_jobs(r["project_id"])
            cut = []
        try:
            market.run_daily()
        except Exception as e:
            db.log("market", f"scan failed: {str(e)[:300]}")
        if produce and not market.ready():
            # owner 2026-12-15: topics come from what viewers watch now, always; with no fresh map that would be a guess
            produce = False
            db.log("tick", "no market scan from the last 3 days: not starting new videos")
        measure()
        if db.kv_get("paused"):
            db.log("tick", "paused: measuring only")
            storage.sweep()
            return
        if produce and deploy_hold():
            produce = False
            db.log("tick", "a deploy is waiting: not producing this hour")
        # swept before producing too: a deploy cuts a tick off mid-video, and the end-of-tick sweep never ran
        storage.sweep()
        if produce and storage.over_budget():
            produce = False
            db.log("tick", f"work folder over {storage.BUDGET_MB} MB: not producing this hour")
            if db.kv_get("budget_alert_day") != time.strftime("%Y-%m-%d"):
                telegram.send(f"Agency paused production: work folder is over {storage.BUDGET_MB} MB.")
                db.kv_set("budget_alert_day", time.strftime("%Y-%m-%d"))
        for r in cut:
            if produce:
                resume_cut(f, r, by_deploy)
            else:  # a waiting deploy or a full disk: carrying it on now would only be cut off again
                db.update_video(r["id"], status="failed", error="interrupted (server restart)")
                f.drop_jobs(r["project_id"])
        if produce and unpark(f):
            produce = False   # one video per tick: new ones wait for the next
        if produce:
            for _ in range(playbook.MAX_PRODUCE_PER_TICK):
                if long_due():
                    if voice_open(f, "long"):
                        produce_one(f, "long")  # its own slot and attempts: doesn't wait for room in the Shorts queue
                    break
                if not voice_open(f, "short"):
                    break
                day = attempts_today()
                if (day["good"] or 0) >= playbook.MAX_PRODUCE_PER_DAY or day["n"] >= playbook.MAX_ATTEMPTS_PER_DAY:
                    db.log("tick", f"daily cap reached ({day['good'] or 0} good, {day['n']} attempts in 24h): not producing")
                    break
                if backlog() >= playbook.BACKLOG_TARGET:
                    break
                produce_one(f)
        publish_ready()
        storage.sweep()
        backup.weekly([db.DB_PATH, storage.WORK / "data" / "stickframe.db"])
        today = time.strftime("%Y-%m-%d")
        if time.gmtime().tm_hour >= 15 and db.kv_get("report_day") != today:
            telegram.send(daily_report())
            db.kv_set("report_day", today)
        week = time.strftime("%G-W%V")
        if time.gmtime().tm_wday == 6 and db.kv_get("review_week") != week:
            rep = strategist.review(f)
            telegram.send("Weekly review\n" + rep)
            db.kv_set("review_week", week)
    finally:
        _unlock()
