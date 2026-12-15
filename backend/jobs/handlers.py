"""Job handlers: renders, narration batches and AI generation tasks."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import select

from ..config.settings import FORMATS
from ..core.ids import new_id, sha256_file
from ..core.paths import CACHE_DIR, RENDERS_DIR, rel_to_root, render_dir, resolve_inside
from ..database.db import session_scope
from ..database.models import AudioTrack, Project, QualityReport, RenderOutput
from ..database.repo import get_setting, log_activity
from ..providers import chatterbox_tts, kokoro_tts, orpheus_tts
from ..providers.base import QuotaExhausted, RateLimited
from ..quality.technical import markdown_report, run_qc
from ..rendering.pipeline import RenderRequest, render_episode, Hooks
from ..story import projects, workflow
from .queue import handler


def _tracks(pid: str) -> list[dict]:
    """User audio tracks; stored file paths are root-relative and resolved (and confined) here."""
    from ..core.paths import from_root
    out = []
    with session_scope() as s:
        for t in s.execute(select(AudioTrack).where(AudioTrack.project_id == pid)).scalars():
            src = dict(t.source or {})
            if src.get("path"):
                src["path"] = str(from_root(src["path"]))
            out.append({"kind": t.kind, "source": src, "start": t.start, "duration": t.duration, "volume_db": t.volume_db,
                        "duck": t.duck, "muted": t.muted})
    return out


RECENT_LOOKS = 6


def _treatment(pid: str, st: dict, segments: dict) -> dict:
    """This video's look (rendering/treatment.py). Chosen once, by the system, from the story's tone, what the last
    videos looked like (never repeated, never copied) and the look weights learned from results; then kept in the
    project's settings so every later render of this video looks the same."""
    from ..rendering import treatment
    have = treatment.valid(st.get("treatment"))
    if have:
        return have
    recent: list[dict] = []
    with session_scope() as s:
        rows = s.execute(select(Project.settings).where(Project.id != pid).order_by(Project.created_at.desc())
                         .limit(40)).scalars()
        for row in rows:
            t = treatment.valid((row or {}).get("treatment"))
            if t:
                recent.append(t)
            if len(recent) >= RECENT_LOOKS:
                break
    text = " ".join(str((seg or {}).get("text") or "") for seg in segments.values())
    look = treatment.choose(text, recent, pid, get_setting("look_weights", {}) or {})
    projects.update_project(pid, {"settings": {"treatment": look}})
    return look


def build_request(pid: str, mode: str, job_id: str, scenes_override: list[dict] | None = None) -> tuple[RenderRequest, dict, list[dict]]:
    proj = projects.get_project(pid)
    sb = workflow.latest_storyboard(pid, approved_only=(mode == "final")) or workflow.latest_storyboard(pid)
    if sb is None:
        raise ValueError("Create a storyboard before rendering")
    if mode == "final" and not sb["approved"]:
        raise ValueError("Approve the storyboard before rendering the final video")
    scenes = scenes_override or sb["storyboard"]["scenes"]
    from ..painting.service import attach, measure_floors
    try:
        measure_floors(pid, proj["format"])
    except Exception:  # noqa: BLE001 - a missing reading only means the style's own feet line is used
        pass
    scenes = attach(pid, scenes, proj["style_id"], proj["format"])
    st = proj["settings"]
    rset = get_setting("render", {}) or {}
    music = None
    if st.get("music_profile") == "none":
        music = {"enabled": False}
    elif st.get("music_volume_db") is not None:
        music = {"volume_db": float(st["music_volume_db"])}
    segments = workflow.segments_for_render(pid)
    req = RenderRequest(project_id=pid, style_id=proj["style_id"], fmt=proj["format"], scenes=scenes,
                        style_variant=str(st.get("style_variant") or ""), treatment=_treatment(pid, st, segments),
                        segments=segments, out_dir=render_dir(pid, job_id), mode=mode, bumpers=bool(st.get("bumpers", True)),
                        burn_captions=st.get("burn_captions", True), music=music, extra_tracks=_tracks(pid),
                        auto_sfx=st.get("auto_sfx", True), auto_ambience=st.get("auto_ambience", True),
                        crf=int(rset.get("crf", 20)), preset=str(rset.get("preset", "veryfast")),
                        preview_scale=float(rset.get("preview_scale", 0.4444)), audio_bitrate=str(rset.get("audio_bitrate", "192k")),
                        cache_dir=CACHE_DIR / "music", segments_dir=resolve_inside(RENDERS_DIR, pid, "_segments"))
    return req, proj, (sb.get("validation") or {}).get("scenes", [])


def _check_disk() -> None:
    from ..core.paths import disk_free_bytes
    need = float((get_setting("render", {}) or {}).get("min_free_disk_gb", 2.0))
    free = disk_free_bytes(RENDERS_DIR if RENDERS_DIR.exists() else None) / 1e9
    if free < need:
        raise RuntimeError(f"Only {free:.1f} GB free disk space (minimum {need} GB). Free space or lower the setting.")


def _render(ctx, params: dict, mode: str) -> dict:
    pid = ctx.project_id
    _check_disk()
    req, proj, style_checks = build_request(pid, mode, ctx.job_id)
    res = render_episode(req, Hooks(progress=ctx.progress, check=ctx.check, checkpoint_get=ctx.checkpoint_get,
                                    checkpoint_put=ctx.checkpoint_put))
    ctx.progress("qc", 0.99, "Running technical quality checks")
    from ..rendering.pipeline import episode_timeline
    rendered = episode_timeline(req)  # the retimed + densified scenes the frames were drawn from
    qc = run_qc(res, proj["style_id"], proj["format"], [s for s in rendered.scenes if s["_start"] < res["duration"]], mode)
    video = Path(res["video"])
    sha = sha256_file(video)
    out_id = new_id("out")
    report_md = markdown_report(proj, qc, sha, mode, style_checks)
    report_path = video.parent / f"quality_report_{mode}.md"
    report_path.write_text(report_md, encoding="utf-8")
    with session_scope() as s:
        s.add(RenderOutput(id=out_id, job_id=ctx.job_id, project_id=pid, kind=mode, path=rel_to_root(video), sha256=sha,
                           meta={"probe": res["probe"], "duration": res["duration"], "flags": res["flags"],
                                 "style_version": proj["style_version"], "elapsed_s": res["elapsed_s"],
                                 "realtime_factor": res["realtime_factor"], "srt": rel_to_root(res["captions"]["srt"]),
                                 "vtt": rel_to_root(res["captions"]["vtt"]), "report": rel_to_root(report_path),
                                 "mix": rel_to_root(res["audio"]["path"]) if res.get("audio", {}).get("path") else None}))
        s.add(QualityReport(id=new_id("qcr"), project_id=pid, render_output_id=out_id, output_sha256=sha, style_id=proj["style_id"],
                            style_version=proj["style_version"], technical=qc, style_checks={"scenes": style_checks},
                            technical_passed=qc["passed"], report_path=rel_to_root(report_path)))
    projects.set_stage(pid, {"preview": "preview", "opening": "preview", "final": "final"}[mode])
    log_activity("render", f"{mode} render complete ({res['duration']:.1f}s video, QC {'passed' if qc['passed'] else 'failed'})", pid)
    return {"output_id": out_id, "video": rel_to_root(video), "sha256": sha, "qc_passed": qc["passed"], "flags": res["flags"],
            "qc_failed": [f"{c['id']}: {c['detail']}"[:200] for c in qc["checks"] if not c["passed"] and c.get("level") == "error"],
            "duration": res["duration"], "elapsed_s": res["elapsed_s"], "realtime_factor": res["realtime_factor"],
            "warnings": res["warnings"], "frame_check": res.get("frame_check")}


@handler("render_preview", "render")
def render_preview(ctx, params):
    return _render(ctx, params, "preview")


@handler("render_opening", "render")
def render_opening(ctx, params):
    return _render(ctx, params, "opening")


@handler("render_final", "render")
def render_final(ctx, params):
    return _render(ctx, params, "final")


@handler("render_scene", "render")
def render_scene(ctx, params):
    """Low-resolution preview of one scene with its narration (fast iteration in the Studio)."""
    from ..animation.timeline import build_timeline
    pid = ctx.project_id
    key = params["scene_id"]
    req, proj, _ = build_request(pid, "preview", ctx.job_id)
    tl = build_timeline(req.scenes, req.segments, FORMATS[proj["format"]])
    sc = next((s for s in tl.scenes if s["scene_id"] == key), None)
    if sc is None:
        raise KeyError(key)
    offset = sc["_start"]
    segs = {}
    for p in tl.placements:
        if p.scene_id == key:
            segs[p.segment_id] = req.segments[p.segment_id]
    clean = {k: v for k, v in sc.items() if not k.startswith("_")}
    req.scenes = [{**clean, "sequence": 1}]
    req.segments = segs
    req.mode = "preview"
    res = render_episode(req, Hooks(progress=ctx.progress, check=ctx.check, checkpoint_get=lambda k: None, checkpoint_put=lambda k, d: None))
    video = Path(res["video"])
    with session_scope() as s:
        s.add(RenderOutput(id=new_id("out"), job_id=ctx.job_id, project_id=pid, kind="scene_preview", path=rel_to_root(video),
                           sha256=sha256_file(video), meta={"scene_id": key, "offset": offset, "duration": res["duration"]}))
    return {"video": rel_to_root(video), "scene_id": key, "duration": res["duration"]}


@handler("paint_scenes", "task")
def paint_scenes(ctx, params):
    from ..painting import service as painting
    pid = ctx.project_id
    proj = projects.get_project(pid)
    sb = workflow.latest_storyboard(pid)
    if sb is None:
        raise ValueError("Create a storyboard first")
    ctx.progress("painting", 0.02, "Planning places")
    res = painting.paint_project(pid, sb["storyboard"]["scenes"], proj["style_id"], proj["format"],
                                 keys=params.get("keys"), force=bool(params.get("force")),
                                 progress=lambda f, d: (ctx.check(), ctx.progress("painting", f, d)))
    return {"painted": [p["key"] for p in res.get("painted", [])], "unpainted": res.get("unpainted", []),
            "notes": res.get("notes", []), "skipped": res.get("skipped")}


TTS_RATE_WAIT_BUDGET_S = 1800.0   # a whole long video at 3 requests a minute takes about 17 minutes


def rate_limit_pause(e: Exception) -> float:
    """Seconds to wait before asking again: the provider's own "retry in Ns" when it gives one, plus a margin."""
    import re
    after = getattr(e, "retry_after", None)
    m = re.search(r"retry in\s+([0-9.]+)\s*s", str(e), re.I)
    if m:
        after = float(m.group(1))
    try:
        after = float(after) if after is not None else 21.0
    except (TypeError, ValueError):
        after = 21.0
    return min(65.0, max(3.0, after + 2.0))


def _sleep_checked(ctx, seconds: float) -> None:
    import time
    end = time.monotonic() + seconds
    while True:
        ctx.check()  # a cancel or pause during the wait still works
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(1.0, left))


@handler("tts_batch", "task")
def tts_batch(ctx, params):
    from ..audio import segments_service, voice_selection
    pid = ctx.project_id
    segs = [s for s in workflow.list_segments(pid)
            if not s["locked"] and (params.get("regenerate") or s["status"] in ("pending", "failed", "stale") or s["source"] in ("none", "synthetic-test"))]
    if params.get("segment_ids"):
        segs = [s for s in segs if s["id"] in params["segment_ids"]]
    done, failed, stopped, fallback, engine = [], [], None, None, ""
    waited = 0.0
    asked = len(segs)
    # Gemini allows 10 requests a day: ask for a Short's lines in one request when they fit, and cut the answer
    if (len(segs) >= 2 and segments_service.project_engine(pid) == "gemini"
            and segments_service.joined_fits(segs)):
        ctx.progress("tts", 0.05, f"All {len(segs)} lines in one request")
        try:
            while True:
                try:
                    infos = segments_service.generate_joined(pid, [x["id"] for x in segs], params.get("voice"), params.get("model"))
                    break
                except RateLimited as e:
                    pause = rate_limit_pause(e)
                    if waited + pause > TTS_RATE_WAIT_BUDGET_S:
                        raise QuotaExhausted(f"Gemini kept rate-limiting after {waited:.0f}s of waiting: {str(e)[:120]}") from e
                    _sleep_checked(ctx, pause)
                    waited += pause
            if infos is not None:
                done = [{"segment": x["segment_key"], "duration": info["duration"], "issues": info["issues"]}
                        for x, info in zip(segs, infos) if info["ok"]]
                okd = {x["id"] for x, info in zip(segs, infos) if info["ok"]}
                segs = [x for x in segs if x["id"] not in okd]  # a piece that failed its checks is asked for alone
        except QuotaExhausted:
            pass  # the line-by-line loop below meets the same limit at once and switches the video to Kokoro
        except Exception as e:  # noqa: BLE001 - one request failing is no reason not to try line by line
            log_activity("narration", f"One-request narration failed ({str(e)[:200]}); asking line by line", pid)
    for i, sg in enumerate(segs):
        ctx.check()
        ctx.progress("tts", i / max(1, len(segs)), f"{sg['segment_key']} ({i + 1}/{len(segs)})")
        try:
            # Gemini's free tier allows a few requests a minute: a long video's 50 lines hit that limit at line 6
            # and every later line failed. Wait out the minute and ask again; past the budget, Kokoro voices it all.
            while True:
                try:
                    info = segments_service.generate(pid, sg["id"], params.get("voice"), params.get("model"))
                    break
                except RateLimited as e:
                    pause = rate_limit_pause(e)
                    if waited + pause > TTS_RATE_WAIT_BUDGET_S:
                        raise QuotaExhausted(f"Gemini kept rate-limiting after {waited:.0f}s of waiting: {str(e)[:120]}") from e
                    ctx.progress("tts", i / max(1, len(segs)), f"{sg['segment_key']}: waiting {pause:.0f}s for the voice's per-minute limit")
                    _sleep_checked(ctx, pause)
                    waited += pause
            done.append({"segment": sg["segment_key"], "duration": info["duration"], "issues": info["issues"]})
        except QuotaExhausted as e:
            # owner 2026-12-13: "no gemini tts. first orpheus, then chatterbox and then others"; owner 2026-12-15:
            # "Select the best overall voice configuration automatically": voice_selection.ENGINE_ORDER now holds the
            # order the automated evaluation chose (Chatterbox following the Orpheus voice first, Orpheus next)
            why = str(e)[:160]
            fresh = segments_service.project_engine(pid) == "gemini"
            fits = fresh and orpheus_tts.fits(
                [x["text"] for x in workflow.list_segments(pid) if not x["locked"] and x["source"] != "imported"])
            for cand in voice_selection.ENGINE_ORDER:
                if cand == "chatterbox" and fresh and chatterbox_tts.enabled():
                    fallback = f"Narrated with Chatterbox on Kaggle for one consistent voice ({why})"
                    engine = "chatterbox"
                    break
                if cand == "orpheus" and fits:
                    fallback = f"Narrated with Groq Orpheus for one consistent voice ({why})"
                    engine = "orpheus"
                    break
            if not engine:
                if chatterbox_tts.kokoro_allowed() and kokoro_tts.enabled() and kokoro_tts.status()["ready"]:
                    fallback = f"Narrated with local Kokoro for one consistent voice ({why})"
                    engine = "kokoro"
                else:
                    stopped = str(e)
            break
        except Exception as e:  # noqa: BLE001 - per-segment failure is recorded on the segment
            failed.append({"segment": sg["segment_key"], "error": str(e)[:300]})
            if getattr(e, "code", "") in ("auth_error", "blocked_by_policy", "not_configured"):
                stopped = str(e)
                break
    if fallback:
        # Narrate the WHOLE video with the fallback voice, including segments Gemini already voiced, so a video
        # never mixes two voices. Locked and user-recorded (imported) segments are left as they are. Orpheus is
        # only started when all of the video fits today's free allowance; if it still fails partway, Kokoro
        # voices the whole video again.
        log_activity("narration", fallback, pid)
        wanted = set(params.get("segment_ids") or [])
        tried = set()
        while True:
            tried.add(engine)
            segs = [x for x in workflow.list_segments(pid) if not x["locked"] and x["source"] != "imported"
                    and (not wanted or x["id"] in wanted or x["source"] in ("gemini", "orpheus", "chatterbox"))]
            done, failed = [], []
            if engine == "chatterbox":
                ctx.progress("tts", 0.05, f"Chatterbox on Kaggle: {len(segs)} lines in one run (waits for a free GPU)")
                try:
                    infos = segments_service.generate_chatterbox(pid, [x["id"] for x in segs], params.get("voice"),
                                                                 sleep=lambda sec: _sleep_checked(ctx, sec))
                    done = [{"segment": x["segment_key"], "duration": info["duration"], "issues": info["issues"]}
                            for x, info in zip(segs, infos)]
                    break
                except Exception as ce:  # noqa: BLE001 - owner 2026-12-14: Chatterbox after Orpheus, not Kokoro
                    from ..rendering.pipeline import RenderCancelled
                    if isinstance(ce, RenderCancelled):
                        raise
                    if "orpheus" not in tried and orpheus_tts.fits([x["text"] for x in segs]):
                        engine = "orpheus"
                    elif chatterbox_tts.kokoro_allowed() and kokoro_tts.enabled() and kokoro_tts.status()["ready"]:
                        engine = "kokoro"
                    else:
                        stopped = f"Chatterbox could not voice it ({str(ce)[:160]}); no Kokoro by the owner's choice"
                        break
                    fallback = f"Chatterbox stopped ({str(ce)[:160]}); narrated with {engine.title()} instead."
                    log_activity("narration", fallback, pid)
                    continue
            gen = segments_service.generate_orpheus if engine == "orpheus" else segments_service.generate_kokoro
            for j, x in enumerate(segs):
                ctx.check()
                ctx.progress("tts", j / max(1, len(segs)), f"{engine.title()} {x['segment_key']} ({j + 1}/{len(segs)})")
                try:
                    info = gen(pid, x["id"], params.get("voice"))
                    done.append({"segment": x["segment_key"], "duration": info["duration"], "issues": info["issues"]})
                except Exception as ke:  # noqa: BLE001
                    failed.append({"segment": x["segment_key"], "error": str(ke)[:300]})
                    if engine == "orpheus":
                        break
            if engine == "orpheus" and failed and "chatterbox" not in tried and chatterbox_tts.enabled():
                fallback = f"Orpheus stopped partway ({failed[0]['error'][:160]}); narrated with Chatterbox instead."
                log_activity("narration", fallback, pid)
                engine = "chatterbox"
                continue
            if engine == "orpheus" and failed and chatterbox_tts.kokoro_allowed() and kokoro_tts.enabled() \
                    and kokoro_tts.status()["ready"]:
                fallback = f"Orpheus stopped partway ({failed[0]['error'][:160]}); narrated with local Kokoro instead."
                log_activity("narration", fallback, pid)
                engine = "kokoro"
                continue
            break
    speech = _speech_check(ctx, pid, done, engine, params)
    if done:
        projects.set_stage(pid, "narration")
    msg = f"Generated {len(done)} segment(s)" + (f"; {len(failed)} failed" if failed else "") + (f"; stopped: {stopped}" if stopped else "")
    log_activity("narration", msg, pid)
    return {"generated": done, "failed": failed, "stopped": stopped, "fallback": fallback, "speech_check": speech,
            "remaining": max(0, (len(segs) if fallback else asked) - len(done) - len(failed))}


def _speech_check(ctx, pid: str, done: list[dict], engine: str, params: dict) -> dict | None:
    """Phase B: check the new clips against their script (one free Whisper request for the batch plus the local
    aligner), and make a failed clip again at most once with the same voice. A check that cannot run leaves the
    clips as they are and says so; it never stops the narration."""
    from ..audio import segments_service
    if not done or params.get("skip_speech_check") or not segments_service.speech_check_on():
        return None
    keys = {d["segment"] for d in done}
    ids = [x["id"] for x in workflow.list_segments(pid) if x["segment_key"] in keys]
    ctx.progress("tts", 0.97, f"Checking {len(ids)} clip(s) against the script")

    def redo(bad: list[str]) -> None:
        eng = engine or segments_service.project_engine(pid)
        if eng == "chatterbox":
            segments_service.generate_chatterbox(pid, bad, params.get("voice"), sleep=lambda sec: _sleep_checked(ctx, sec))
            return
        for sid in bad:
            ctx.check()
            if eng == "orpheus":
                segments_service.generate_orpheus(pid, sid, params.get("voice"))
            elif eng == "kokoro":
                segments_service.generate_kokoro(pid, sid, params.get("voice"))
            else:
                segments_service.generate(pid, sid, params.get("voice"), params.get("model"))
    try:
        reps = segments_service.retry_failed(pid, segments_service.verify(pid, ids), redo)
    except Exception as e:  # noqa: BLE001 - a check that cannot run is reported, the clips stay
        from ..rendering.pipeline import RenderCancelled
        if isinstance(e, RenderCancelled):
            raise
        log_activity("narration", f"Speech check could not run: {str(e)[:200]}", pid)
        return {"error": str(e)[:200]}
    verdicts: dict[str, int] = {}
    for r in reps.values():
        verdicts[r["verdict"]] = verdicts.get(r["verdict"], 0) + 1
    return {"checked": len(reps), "verdicts": verdicts,
            "failed": [k for k, r in reps.items() if r["verdict"] == "fail"]}


def _with_provider(ctx, fn):
    """Honour the project's preferred text provider (still free-only; falls back in router order)."""
    from ..content.engine import preferred_provider
    pref = (projects.get_project(ctx.project_id).get("settings") or {}).get("provider") or None
    tok = preferred_provider.set(pref if pref in ("nvidia", "openrouter", "cloudflare") else None)
    try:
        return fn()
    finally:
        preferred_provider.reset(tok)


@handler("ai_topics", "task")
def ai_topics(ctx, params):
    return _with_provider(ctx, lambda: _ai_topics(ctx, params))


def _ai_topics(ctx, params):
    from ..content.engine import generate_topics
    pid = ctx.project_id
    proj = projects.get_project(pid)
    ctx.progress("ai", 0.1, "Asking the free text providers for 5 ideas")
    titles = [p["name"] for p in projects.list_projects(include_archived=True) if p["id"] != pid]
    res = generate_topics(proj["style_id"], proj["format"], {**proj["settings"], **(params or {})}, titles)
    workflow.save_ideas(pid, res["ideas"], res["source"])
    return {"count": len(res["ideas"]), "source": res["source"]}


@handler("ai_script", "task")
def ai_script(ctx, params):
    return _with_provider(ctx, lambda: _ai_script(ctx, params))


def _ai_script(ctx, params):
    from ..content.engine import generate_script
    pid = ctx.project_id
    proj = projects.get_project(pid)
    idea = (proj.get("episode") or {}).get("idea") or {}
    if not idea:
        raise ValueError("Choose an idea first")
    ctx.progress("ai", 0.1, "Writing the script")
    res = generate_script(proj["style_id"], proj["format"], idea, proj["settings"], workflow._previous_texts(pid))
    sc = workflow.save_script(pid, res["doc"], res["source"], note="AI draft - review before approval")
    return {"script_id": sc["id"], "revision": sc["revision"], "source": res["source"], "checks_passed": sc["checks"]["passed"]}


@handler("ai_storyboard", "task")
def ai_storyboard(ctx, params):
    return _with_provider(ctx, lambda: _ai_storyboard(ctx, params))


def _ai_storyboard(ctx, params):
    from ..storyboard.builder import generate_ai
    pid = ctx.project_id
    proj = projects.get_project(pid)
    sc = workflow.latest_script(pid, approved_only=True)
    if sc is None:
        raise ValueError("Approve a script first")
    ctx.progress("ai", 0.1, "Building the storyboard")
    res = generate_ai(sc["doc"], proj["style_id"], proj["format"], (proj.get("settings") or {}).get("storyboard_notes") or "",
                      check=ctx.check)
    host = (proj.get("settings") or {}).get("host")
    if host:
        from ..storyboard.builder import cast_host
        cast_host(res["storyboard"], str(host), proj["style_id"])
    idea = (proj.get("episode") or {}).get("idea") or {}
    opening = (params.get("opening_setup") or idea.get("opening_setup") or sc["doc"]["hook"][:80],
               params.get("opening_payoff") or idea.get("opening_payoff") or "")
    sb = workflow.save_storyboard(pid, res["storyboard"], res["source"], finish_rules=True, opening=opening)
    return {"storyboard_id": sb["id"], "revision": sb["revision"], "source": res["source"], "sanitized": res.get("sanitized", []),
            "validation_ok": (sb.get("validation") or {}).get("ok")}


from ..film import job as _film_job  # noqa: E402,F401 - registers render_film
