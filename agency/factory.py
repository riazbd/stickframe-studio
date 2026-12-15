"""Drives StickFrame Studio (the factory) through its local API: idea -> script -> storyboard -> voice -> render.

The agency never edits StickFrame's data directly; everything goes through the same API and job queue the UI uses.
A video only leaves the factory when StickFrame's automatic QC passed and the narration is real (not a placeholder).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx

from backend.core.paths import resolve_inside

from . import db, playbook, story_check

ROOT = Path(__file__).resolve().parents[1]
WORK = Path(os.environ.get("STICKFRAME_WORKDIR") or ROOT)  # where StickFrame writes renders (relative paths resolve here)
BASE = os.environ.get("AGENCY_API", "http://127.0.0.1:8765/api")
H = {"X-StickFrame": "1"}


MIN_SECONDS = 20.0  # floor only; narration coverage is checked from the render's timeline
MIN_WORDS = 100    # ~40 s of narration; drafts land near 60 words and are grown to length (engine.expand_script)


class FactoryError(RuntimeError):
    pass


class VoiceWait(FactoryError):
    """No voice could be had for a finished storyboard (Orpheus's free day spent, Kaggle starting no run). The video
    is kept and carried on once a voice is free: its script, storyboard and paintings are not thrown away."""


# Narration that describes the picture ("a counter appears on screen") is read aloud by the voice: reject it.
# Kept narrow: "research shows", "the feeling fades" and a quoted rule ("Never answer") are ordinary speech, and
# flagging them threw away good scripts (the rewrite kept the word, so whole attempts were lost).
_STAGE = re.compile(r"\b(appears?|appearing|flash(es)?|zooms?( in| out)?|pans? (to|across|over|up|down)|cuts? to|"
                    r"fades? (in|out|to)|dissolves?( to| into)?|on[- ]screen|in bold|text overlay|title card|"
                    r"thought bubble|speech bubble|(screen|graphic|caption|banner|badge|icon|overlay|animation|image) "
                    r"(shows|reads|says|pops|lights|displays)|"
                    # Swing Set Short 2026-12-13: a rewritten line read "In the cut it shrinks to a keychain, a quick
                    # visual metaphor" and was spoken aloud
                    r"in the (cut|shot|edit|next shot)|visual metaphor|metaphor for|close[- ]up|montage|b[- ]roll|"
                    r"voice[- ]?over|smash cut|jump cut|(camera|shot) (shows|cuts|pulls|pushes|holds|lingers|follows))\b", re.I)


def is_stage(text: str) -> bool:
    t = (text or "").strip()
    return bool(_STAGE.search(t)) or t.startswith(("(", "[")) and t.endswith((")", "]"))


def stage_lines(doc: dict) -> int:
    return sum(1 for s in (doc.get("segments") or []) if is_stage(s.get("text", "")))


REPAIR_INSTRUCTION = ("This line describes what is on screen instead of being said. Rewrite it as ONE short sentence the "
                      "narrator SAYS to the viewer, same meaning, about the same length. No quotes and no screen words "
                      "(appears, shows, bubble, badge, icon, banner, cut to, zoom, in bold, on screen).")


NARRATED = ("orpheus", "chatterbox", "kokoro", "gemini", "imported")  # sources of a real narration line
STRICT_REPAIR = (" Your last answer still described the picture. Write what a storyteller says aloud, for example "
                 "'You check the price twice.' instead of 'A price tag appears.'")


def _merge_silent(segs: list) -> list:
    """Segments whose line left the narration hand their picture to the line before (or after) them."""
    out = []
    for s in segs:
        if str(s.get("text", "")).strip() or not out:
            out.append(s)
        else:
            out[-1]["visual"] = "; ".join(x for x in (out[-1].get("visual"), s.get("visual")) if x)[:400]
    if out and not str(out[0].get("text", "")).strip():
        first = out.pop(0)
        if out:
            out[0]["visual"] = "; ".join(x for x in (first.get("visual"), out[0].get("visual")) if x)[:400]
    return out


MAIN_SETTING = re.compile(r"MAIN SETTING: [^\n]*")


_IDEA_STOP = {"the", "a", "an", "of", "and", "or", "to", "in", "on", "for", "your", "you", "my", "why", "how", "what",
              "that", "this", "with", "from", "into", "out", "trap", "cost", "money", "rule", "effect", "secret",
              "hidden", "real", "truth", "simple", "explained", "sunk", "fallacy", "bias", "hours", "lost", "free"}


def _idea_things(title: str) -> set[str]:
    words = re.findall(r"[a-z]+", (title or "").lower())
    return {w[:-1] if w.endswith("s") and len(w) > 4 else w for w in words if len(w) > 3 and w not in _IDEA_STOP}


def pick_fresh(cands: list[dict], recent: list[str]) -> dict:
    """The best idea whose title shares no thing with a recent video's title: the Shrinking Swing Set came right after
    the Sunk Cost Swing Set (2026-12-13). Falls back to the best one when every idea repeats."""
    seen = set().union(*(_idea_things(t) for t in recent)) if recent else set()
    for c in cands:
        if not (_idea_things(str(c.get("title") or "")) & seen):
            return c
    return cands[0]


IDEA_TRIES = 2   # drafts of one idea before the next idea gets the remaining drafts


def next_idea(cands: list[dict], tried: list[dict], recent: list[str]) -> dict | None:
    """The best fresh idea not tried yet in this video, or None when there is no other idea."""
    titles = {str(t.get("title") or "") for t in tried}
    rest = [c for c in cands if str(c.get("title") or "") not in titles]
    return pick_fresh(rest, recent) if rest else None


STORYBOARD_TRIES = 2
# A storyboard is asked for in parts of 10 lines (a story Short has 3, a long video 8-12), and on a day the fast free
# models are used up each part takes about 5 minutes: the $5 Habit Short's 3 parts ran past 15 minutes (2026-12-13).
STORYBOARD_LIMIT_S = {"short": 2400, "long": 7200}
# 2026-12-14: a long video stopped waiting for its paintings after 30 min, when Kaggle's GPU wait alone takes 20
# (kaggle_painter.QUEUE_LIMIT_S); the wait ran out and cancelled the painting, so places were drawn by hand.
PAINT_LIMIT_S = {"short": 3000, "long": 5400}


def settle_place(notes: str, idea: dict) -> str:
    """Sunk Cost Movie Ticket 2026-12-13: the plan's place was "a library" and the chosen idea was about a movie
    ticket, so the script mixed reference shelves with a projector and credits and failed the story check twice
    ("viewer cannot tell where the scene takes place"). The plan's place only seeds ideas: once an idea is chosen,
    the script stays in that idea's own place."""
    title = " ".join(str(idea.get("title") or "").split())[:160]
    rule = (f"ONE PLACE: the whole story happens where the chosen idea \"{title}\" happens. Stay in that one kind of "
            "place (nearby rooms of it are fine) and never mix in a different kind of place.")
    return MAIN_SETTING.sub(lambda m: rule, str(notes or ""), count=1)


def script_words(doc: dict) -> int:
    return sum(len(re.sub(r"\[[^\]]*\]", " ", s.get("text", "")).split()) for s in (doc.get("segments") or []))


# what the voice step says when it stopped for want of a voice, not because the lines were bad
_BUSY = re.compile(r"Kaggle (stayed busy|had no free GPU)|weekly GPU quota|stuck in Kaggle|free daily allowance|"
                   r"no room left today|rate-limit", re.I)


def voice_busy(stopped: str) -> bool:
    return bool(_BUSY.search(stopped or ""))


class Factory:
    def __init__(self, base: str = BASE):
        self.c = httpx.Client(base_url=base, headers=H, timeout=180)
        self.recent: list[str] = []  # recent videos' titles: a new idea doesn't repeat their thing

    # ------------------------------------------------------------ plumbing
    def _ok(self, r: httpx.Response):
        if r.status_code >= 400:
            raise FactoryError(f"{r.request.method} {r.request.url.path} -> {r.status_code}: {r.text[:300]}")
        return r.json()

    def get(self, path, **kw):
        return self._ok(self.c.get(path, **kw))

    def post(self, path, body=None):
        return self._ok(self.c.post(path, json=body if body is not None else {}))

    def put(self, path, body=None):
        return self._ok(self.c.put(path, json=body if body is not None else {}))

    def drop_jobs(self, pid: str) -> int:
        """Cancel the studio jobs still queued or running for a video that was cut off. 2026-12-13: after a deploy the
        cut-off $5 Habit Short's second storyboard try was still queued, ran for 15 minutes on the one free AI lane,
        and the next Short waited behind it for its idea."""
        n = 0
        try:
            for j in self.get("/jobs", params={"project_id": pid, "state": "QUEUED,RUNNING,PAUSED"}):
                self.post(f"/jobs/{j['id']}/cancel")
                n += 1
        except Exception as e:  # noqa: BLE001 - a job that finished meanwhile is fine
            db.log("tick", f"could not cancel the jobs of {pid}: {str(e)[:160]}")
        if n:
            db.log("tick", f"cancelled {n} leftover job(s) of {pid}")
        return n

    def _repair_stage(self, pid: str, cand: dict, log) -> dict | None:
        """Rewrites only the lines that describe the screen; the original wording becomes that segment's visual cue."""
        doc = json.loads(json.dumps(cand["doc"]))
        for seg in doc.get("segments") or []:
            text = seg.get("text", "")
            if not is_stage(text):
                continue
            try:
                new = self.post(f"/projects/{pid}/script/revise-segment",
                                {"text": text[:2000], "instruction": REPAIR_INSTRUCTION})["text"].strip()
            except FactoryError as e:
                log(f"stage repair failed: {e}")
                return None
            if new and is_stage(new):  # one more try, told plainly what went wrong
                try:
                    new = self.post(f"/projects/{pid}/script/revise-segment",
                                    {"text": text[:2000], "instruction": REPAIR_INSTRUCTION + STRICT_REPAIR})["text"].strip()
                except FactoryError:
                    new = ""
            seg["visual"] = "; ".join(x for x in (seg.get("visual"), text) if x)[:400]
            if not new or is_stage(new):
                # 2026-12-13: whole drafts were thrown away here; the line now leaves the narration and stays a picture
                log("stage repair produced another stage line: the line stays a picture only")
                seg["text"] = ""
                continue
            seg["text"] = new
        doc["segments"] = _merge_silent(doc.get("segments") or [])
        saved = self.post(f"/projects/{pid}/script", {"doc": doc, "note": "agency: stage directions rewritten as narration"})
        if not (saved.get("checks") or {}).get("passed", True):
            log("stage repair failed StickFrame checks")
            return None
        return saved

    def _patch(self, pid: str, cand: dict, verdict: dict, niche: dict, fmt: str, min_words: int, log):
        """(saved draft, new verdict) after the flagged lines are rewritten in place, or None."""
        doc = story_check.patch_lines(self.ask_json, cand["doc"], verdict, niche.get("topic", ""), fmt, is_stage)
        if doc is None:
            log("line fix gave nothing usable")
            return None
        if stage_lines(doc) >= 2 or script_words(doc) < min_words:
            log("line fix made the script worse; keeping the old draft")
            return None
        try:
            saved = self.post(f"/projects/{pid}/script", {"doc": doc, "note": "agency: story-check lines rewritten"})
        except FactoryError as e:
            log(f"line fix could not be saved: {e}")
            return None
        if not (saved.get("checks") or {}).get("passed", True):
            log("line fix failed StickFrame checks")
            return None
        again = story_check.review(self.ask_json, saved["doc"], niche.get("topic", ""), fmt)
        if again["verdict"] == "unchecked":
            return None
        log(f"after the line fix the story check gave {again['score']}")
        return saved, again

    def up(self) -> bool:
        try:
            return self.c.get("/health", timeout=5).status_code == 200
        except httpx.HTTPError:
            return False

    def ensure_up(self, wait_s: int = 90) -> None:
        if self.up():
            return
        if os.name == "nt":
            subprocess.Popen(["cmd.exe", "/c", "start", "StickFrame Studio server", "/min",
                              str(ROOT / ".venv" / "Scripts" / "python.exe"), "-m", "backend"], cwd=str(ROOT))
        else:  # server container: the launcher normally keeps it up; this only revives a crashed server
            subprocess.Popen([sys.executable, "-m", "backend"], cwd=str(ROOT), start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        t0 = time.time()
        while time.time() - t0 < wait_s:
            if self.up():
                return
            time.sleep(2)
        raise FactoryError("StickFrame server did not start")

    def wait(self, job: dict, label: str, limit_s: int = 3600) -> dict:
        jid, t0 = job["id"], time.time()
        while time.time() - t0 < limit_s:
            j = self.get(f"/jobs/{jid}")
            if j["state"] in ("COMPLETED", "FAILED", "CANCELLED"):
                if j["state"] != "COMPLETED":
                    raise FactoryError(f"{label} {j['state']}: {(j.get('error') or '')[:300]}")
                return j
            time.sleep(2)
        self.post(f"/jobs/{jid}/cancel")
        raise FactoryError(f"{label} timed out")

    def _storyboard(self, pid: str, fmt: str, log) -> None:
        # The rule-based storyboard is no fallback for the channel: of 19 videos sent to it, 14 were rejected (the
        # judge gave 2.3 to 4.9), 3 failed, one was published, and each still spent paintings and free voice (2026-12-13:
        # a laundromat story drawn in an office and a classroom). The AI is asked twice; then the video stops here,
        # before anything is painted or narrated.
        for sb_try in range(STORYBOARD_TRIES):
            try:
                self.wait(self.post(f"/projects/{pid}/storyboard/generate", {"method": "ai"}), "storyboard",
                          STORYBOARD_LIMIT_S[fmt])
                break
            except FactoryError as e:
                why = " ".join(str(e).split())[:400]
                if sb_try + 1 >= STORYBOARD_TRIES:
                    raise FactoryError(f"AI storyboard failed {STORYBOARD_TRIES} times ({why}); stopped before painting")
                log(f"AI storyboard failed ({why}); asking again")
        sb = self.get(f"/projects/{pid}/storyboard")["latest"]
        self.post(f"/projects/{pid}/storyboard/{sb['id']}/approve")

    def _paint(self, pid: str, log, fmt: str = "short") -> None:
        """Paint the project's places (GPU painters, budget-guarded). Never blocks a video: without paintings the
        style's hand-built backgrounds render as before."""
        try:
            info = self.get(f"/projects/{pid}/paintings")
            if not info.get("paintable") or not info.get("places"):
                return
            j = self.wait(self.post(f"/projects/{pid}/paintings/paint", {}), "painting", PAINT_LIMIT_S[fmt])
            res = j.get("result") or {}
            n, left = len(res.get("painted") or []), len(res.get("unpainted") or [])
            log(f"painted {n} place(s)" + (f", {left} hand-built" if left else "")
                + (f" ({'; '.join(res.get('notes') or [])[:200]})" if res.get("notes") else ""))
        except Exception as e:  # noqa: BLE001 - painting is an upgrade, never a reason to lose the video
            log(f"painting skipped ({str(e)[:160]})")

    # ------------------------------------------------------------ helpers
    def styles_ready(self) -> list[dict]:
        return [{"id": s["id"], "name": s.get("name"), "summary": (s.get("summary") or s.get("description") or "")[:160]}
                for s in self.get("/styles") if s.get("available", True) and s.get("status", "ready") != "planned"]

    def ask_json(self, prompt: str, max_tokens: int = 1200) -> dict:
        """Free-only LLM through StickFrame's router. Output is untrusted: parsed as JSON, never executed."""
        r = self.post("/ai/complete", {"prompt": prompt, "max_tokens": max_tokens, "json_mode": True, "temperature": 0.6})
        txt = r["text"].strip()
        m = re.search(r"\{.*\}", txt, re.S)
        if not m:
            raise FactoryError("model returned no JSON")
        return json.loads(m.group(0))

    # ------------------------------------------------------------ production
    def produce(self, name: str, niche: dict, notes: str, fmt: str = "short", log=print, storyboard_notes: str = "",
                plan: dict | None = None, recent: list[str] | None = None, on_project=None) -> dict:
        lng = fmt == "long"
        self.recent = list(recent or [])
        plan = plan or {}
        self.story = None
        settings = {"topic": niche["topic"], "pillar": niche["pillar"], "audience": niche["audience"], "language": "en",
                    # models write under the asked length: asking for 52-62 s, then growing a short draft, lands at 45-60 s
                    "min_s": playbook.LONG["ask_min_s"] if lng else plan.get("min_s", 52),
                    "max_s": playbook.LONG["ask_max_s"] if lng else plan.get("max_s", 62),
                    "notes": notes[:4000], "storyboard_notes": storyboard_notes[:3000]}
        host = (getattr(playbook, "SERIES", {}).get(niche.get("id")) or {}).get("host")
        if host:
            settings["host"] = host  # the studio gives the storyboard's lead this look
        p = self.post("/projects", {"name": name[:190], "format": fmt, "style_id": playbook.ENGINE, "settings": settings})
        pid = p["id"]
        log(f"project {pid} ({niche['style']})")
        if on_project:
            on_project(pid)  # written down at once, so a restart can pick the video up again
        try:
            return self._run(pid, niche, notes, log, fmt, min_words=None if lng else max(MIN_WORDS, int(plan.get("min_s", 0) * 1.9)))
        except Exception as e:
            raise FactoryError(f"[{pid}] {e}") from e

    def _choose(self, pid: str, cand: dict, log) -> dict:
        idea = {k: v for k, v in cand.items() if k not in ("score", "source")}
        self.post(f"/projects/{pid}/ideas/choose", idea)
        # The project name is what StickFrame's originality check compares new ideas against.
        self._ok(self.c.patch(f"/projects/{pid}", json={"name": str(idea.get("title") or "")[:190] or pid}))
        log(f"idea: {idea.get('title')}")
        return idea

    def _settle(self, pid: str, brief: str, idea: dict) -> str:
        notes = settle_place(brief, idea)
        self._ok(self.c.patch(f"/projects/{pid}", json={"settings": {"notes": notes[:4000]}}))
        return notes

    def _run(self, pid: str, niche: dict, notes: str, log, fmt: str = "short", min_words: int | None = None) -> dict:
        min_words = min_words or (playbook.LONG["min_words"] if fmt == "long" else MIN_WORDS)
        self.wait(self.post(f"/projects/{pid}/ideas/generate", {"topic": niche["topic"], "pillar": niche["pillar"],
                                                                 "audience": niche["audience"], "notes": notes[:4000]}), "ideas", 900)
        cands = (self.get(f"/projects/{pid}").get("episode") or {}).get("candidates") or []
        if not cands:
            raise FactoryError("no ideas")
        cands.sort(key=lambda i: (i.get("score") or {}).get("total", 0) if isinstance(i.get("score"), dict) else (i.get("score") or 0),
                   reverse=True)
        brief = notes
        idea = self._choose(pid, pick_fresh(cands, getattr(self, "recent", [])), log)
        notes = self._settle(pid, brief, idea)
        tried = [idea]

        sc, fallback = None, None
        for attempt in range(4):
            self.wait(self.post(f"/projects/{pid}/script/generate"), "script", 2400 if fmt == "long" else 900)
            cand = self.get(f"/projects/{pid}/script")["latest"]
            words = script_words(cand["doc"])
            if not (cand.get("checks") or {}).get("passed", True):
                log(f"script attempt {attempt + 1} failed StickFrame checks")
                continue
            stage = stage_lines(cand["doc"])
            if stage >= 2:
                log(f"script attempt {attempt + 1} narrates stage directions ({stage} lines): rewriting them")
                cand = self._repair_stage(pid, cand, log)
                if cand is None:
                    continue
                words = script_words(cand["doc"])
            if words < min_words:
                log(f"script attempt {attempt + 1} too short ({words} words)")
                if fallback is None or words > script_words(fallback["doc"]):
                    fallback = cand
                continue
            # 2026-12-12: a script that made no sense went out; every script now has to pass a story check first
            verdict = story_check.review(self.ask_json, cand["doc"], niche.get("topic", ""), fmt)
            if verdict["verdict"] == "unchecked":
                log(f"script attempt {attempt + 1}: story check could not run ({verdict.get('reason', '')[:120]})")
                continue
            if verdict["verdict"] != "pass" and verdict["score"] >= story_check.PATCH_MIN:
                log(f"script attempt {attempt + 1} failed the story check ({verdict['score']}): "
                    + "; ".join(verdict.get("problems") or [])[:300] + "; rewriting the flagged lines")
                fixed = self._patch(pid, cand, verdict, niche, fmt, min_words, log)
                # 2026-12-13: a 7.5 draft "fixed" to 5.5 sent the rewrite the worse draft's notes; a worse fix is dropped
                if fixed is not None and (fixed[1]["verdict"] == "pass" or fixed[1]["score"] >= verdict["score"]):
                    cand, verdict = fixed
                elif fixed is not None:
                    log(f"the line fix scored lower ({fixed[1]['score']}); keeping the draft's own notes")
            if verdict["verdict"] != "pass":
                log(f"script attempt {attempt + 1} failed the story check ({verdict['score']}): "
                    + "; ".join(verdict.get("problems") or [])[:300])
                nxt = next_idea(cands, tried, getattr(self, "recent", [])) if attempt == IDEA_TRIES - 1 else None
                if nxt is not None:
                    # 2026-12-15: "The Echoed Promise" (a 5 vs 7 o'clock mix-up) failed all four drafts on the same
                    # timeline knot: a premise that fails twice is the cause, so the last drafts try the next idea.
                    log("this idea failed the story check twice: trying the next idea")
                    idea = self._choose(pid, nxt, log)
                    tried.append(idea)
                    notes = self._settle(pid, brief, idea)
                    continue
                notes = story_check.notes_for_rewrite(notes, verdict)
                self._ok(self.c.patch(f"/projects/{pid}", json={"settings": {"notes": notes[:4000]}}))
                continue
            log(f"script attempt {attempt + 1} passed the story check ({verdict['score']})")
            self.story = verdict
            sc = cand
            break
        if sc is None:
            # a short or unchecked draft no longer goes out: a weak story costs the channel more than a missed slot
            raise FactoryError("no script passed the story check after 4 attempts")
        self.post(f"/projects/{pid}/script/{sc['id']}/approve")
        log(f"script: {script_words(sc['doc'])} words")
        return self._make(pid, fmt, log, sc, idea)

    def resume(self, pid: str, fmt: str, log) -> dict | None:
        """Carry on a video a server restart cut off, from its approved script: an approved storyboard is kept, and
        painting and narration only do what is still missing. None when the video had no approved script yet.
        2026-12-14: every deploy that day failed the long video in production, 7 in a row, hours of work each."""
        sc = self.get(f"/projects/{pid}/script").get("approved")
        if not sc:
            return None
        idea = {k: v for k, v in ((self.get(f"/projects/{pid}").get("episode") or {}).get("idea") or {}).items()
                if k not in ("score", "source")}
        sb = self.get(f"/projects/{pid}/storyboard").get("latest") or {}
        painted = bool(sb.get("approved")) and self._painted_before(pid, str(sb.get("created_at") or ""))
        log("carrying on after a server restart" + (" from the voice" if painted else " from painting" if sb.get("approved")
                                                     else " from the storyboard"))
        return self._make(pid, fmt, log, sc, idea, storyboard=not sb.get("approved"), paint=not painted)

    def _painted_before(self, pid: str, since: str) -> bool:
        """The painting step already finished for this storyboard (a paint job made after it, ISO times). 2026-12-14: a Short cut off while it waited for its
        voice went through painting again after the restart and waited another 20 minutes on Kaggle for nothing."""
        try:
            jobs = self.get("/jobs", params={"project_id": pid, "state": "COMPLETED"})
        except FactoryError:
            return False
        return isinstance(jobs, list) and any(isinstance(j, dict) and j.get("kind") == "paint_scenes"
                                              and str(j.get("created_at") or "") >= since for j in jobs)

    def _engine(self) -> str:
        try:
            return str((self.get("/settings").get("settings") or {}).get("video_engine") or "film")
        except FactoryError:
            return "film"

    def _make(self, pid: str, fmt: str, log, sc: dict, idea: dict, storyboard: bool = True, paint: bool = True) -> dict:
        # 2026-12-15: the film engine (backend/film) plans its own shots from the narration, so the puppet storyboard
        # and its scene paintings are not made for it (audit: docs/VIDEO_SYSTEM_FORENSIC_AUDIT.md)
        film = self._engine() == "film"
        if film:
            log("video engine: film (shots planned from the narration)")
        if storyboard and not film:
            self._storyboard(pid, fmt, log)

        if paint and not film:
            self._paint(pid, log, fmt)

        nj = self.wait(self.post(f"/projects/{pid}/segments/generate-all", {}), "narration", 7200 + 5400 if fmt == "long" else 3600 + 5400)  # + Chatterbox's wait for a Kaggle GPU
        segs = self.get(f"/projects/{pid}/segments")
        # 2026-12-13: Orpheus became the first voice and the Short it narrated was failed here as "missing"
        bad = [s["id"] for s in segs if s["source"] not in NARRATED]
        if bad:
            stopped = str((nj.get("result") or {}).get("stopped") or "")
            if voice_busy(stopped):
                raise VoiceWait(f"no voice to be had now ({stopped[:300]})")
            raise FactoryError(f"narration missing for {bad}" + (f" ({stopped[:300]})" if stopped else ""))

        j = self.wait(self.post(f"/projects/{pid}/render", {"mode": "final"}), "render", 10800 if fmt == "long" else 3600)
        r = j["result"]
        if film:
            log(f"film: {r.get('duration', 0):.1f}s, checks {'passed' if r.get('qc_passed') else 'failed'}; contact sheet {r.get('contact_sheet')}")
        fc = r.get("frame_check") or {}
        if fc:
            codes = sorted({i["code"] for sc_ in fc.get("scenes") or [] for i in sc_.get("left") or []})
            log(f"frame check: {fc.get('repaired', 0)} repair(s) before drawing, {fc.get('left', 0)} fault(s) left"
                + (f" ({', '.join(codes)})" if codes else ""))
        if not r.get("qc_passed"):
            raise FactoryError("final render failed QC: " + "; ".join(r.get("qc_failed") or ["see the quality report"]))
        if (r.get("flags") or {}).get("not_for_publishing"):
            raise FactoryError("render flagged not for publishing")
        if float(r.get("duration") or 0) < MIN_SECONDS:
            raise FactoryError(f"render is only {float(r.get('duration') or 0):.1f}s (narration missing from the storyboard?)")
        video = resolve_inside(WORK, r["video"])
        try:
            tl = json.loads((video.parent / "timeline.json").read_text(encoding="utf-8"))
            placed = {sid for s in tl.get("scenes", []) for sid in s.get("segments", [])}
        except (OSError, ValueError):
            placed = set()
        missing = [s["id"] for s in (sc["doc"].get("segments") or []) if s.get("id") not in placed]
        if missing and not film:  # the film's own checks prove every beat has a shot
            raise FactoryError(f"storyboard dropped narration {missing}")
        thumb = None
        try:
            thumb = resolve_inside(WORK, self.post(f"/projects/{pid}/publish/thumbnail")["path"])
        except FactoryError:
            pass
        meta = self.get(f"/projects/{pid}/publish")["metadata"]
        look = None
        try:  # the look the studio chose for this video (rendering/treatment.py), so results can weigh it later
            look = ((self.get(f"/projects/{pid}") or {}).get("settings") or {}).get("treatment")
        except FactoryError:
            pass
        return {"project_id": pid, "idea": idea, "script": sc["doc"], "video": str(video), "thumb": str(thumb) if thumb else None,
                "meta": meta, "duration": r.get("duration"), "look": look}
