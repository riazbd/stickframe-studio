"""Persistent job queue (SQLite) with two lanes run by background threads.

  render lane - video renders (CPU heavy, one at a time by default)
  task lane   - AI generation, TTS batches, packaging (I/O bound)

States: QUEUED -> RUNNING -> COMPLETED | FAILED | CANCELLED, plus PAUSED.
Cancel/pause are cooperative: handlers call ctx.check() regularly. On startup, jobs left
RUNNING by a crash become FAILED with a recovery note (their checkpoints are kept, so Retry
resumes), or are re-queued when settings.render.auto_resume_interrupted is on.
"""
from __future__ import annotations

import threading
import time
import traceback
from typing import Callable

from sqlalchemy import select

from ..core.ids import iso, new_id, utcnow
from ..core.logging_setup import get_logger
from ..core.paths import from_root, rel_to_root
from ..database.db import session_scope
from ..database.models import RenderCheckpoint, RenderJob
from ..database.repo import get_setting, log_activity
from ..rendering.pipeline import RenderCancelled

log = get_logger("jobs")

STATES = ["QUEUED", "RUNNING", "PAUSED", "FAILED", "COMPLETED", "CANCELLED"]
HANDLERS: dict[str, tuple[str, Callable]] = {}


def handler(kind: str, lane: str = "render"):
    def deco(fn):
        HANDLERS[kind] = (lane, fn)
        return fn
    return deco


def job_dict(j: RenderJob) -> dict:
    return {"id": j.id, "project_id": j.project_id, "kind": j.kind, "lane": j.lane, "state": j.state, "priority": j.priority,
            "stage": j.stage, "current_scene": j.current_scene, "progress": round(j.progress or 0.0, 4), "params": j.params or {},
            "result": j.result or {}, "error": j.error, "cancel_requested": j.cancel_requested, "pause_requested": j.pause_requested,
            "attempts": j.attempts, "created_at": iso(j.created_at), "started_at": iso(j.started_at),
            "finished_at": iso(j.finished_at), "elapsed_s": round(j.elapsed_s or 0.0, 1), "recovery_note": j.recovery_note}


class JobContext:
    def __init__(self, job_id: str, project_id: str | None):
        self.job_id = job_id
        self.project_id = project_id
        self._last_write = 0.0
        self._last_check = 0.0
        self._t0 = time.perf_counter()

    def progress(self, stage: str, frac: float, detail: str = "") -> None:
        now = time.perf_counter()
        if now - self._last_write < 0.5 and stage not in ("done",) and frac < 1.0:
            return
        self._last_write = now
        scene = None
        if detail.startswith("scene_"):
            scene = detail.split(" ")[0]
        with session_scope() as s:
            j = s.get(RenderJob, self.job_id)
            if j:
                j.stage = f"{stage}: {detail}"[:80] if detail else stage
                j.progress = max(0.0, min(1.0, frac))
                if scene:
                    j.current_scene = scene

    def check(self) -> None:
        now = time.perf_counter()
        if now - self._last_check < 0.4:
            return
        self._last_check = now
        while True:
            with session_scope() as s:
                j = s.get(RenderJob, self.job_id)
                if j is None or j.cancel_requested:
                    raise RenderCancelled("Cancelled by user")
                if not j.pause_requested:
                    if j.state == "PAUSED":
                        j.state = "RUNNING"
                    return
                if j.state != "PAUSED":
                    j.state = "PAUSED"
                    j.stage = "paused"
            time.sleep(0.5)

    def checkpoint_get(self, key: str) -> dict | None:
        with session_scope() as s:
            # any earlier job of this project may have rendered an identical scene (hash is checked by the pipeline)
            stmt = select(RenderCheckpoint).join(RenderJob, RenderJob.id == RenderCheckpoint.job_id).where(
                RenderCheckpoint.scene_key == key, RenderJob.project_id == self.project_id).order_by(RenderCheckpoint.id.desc())
            rows = s.execute(stmt.limit(20)).scalars().all()
            out = []
            for r in rows:
                try:
                    out.append({"scene_hash": r.scene_hash, "path": str(from_root(r.path)), "sha256": r.sha256, "frames": r.frames})
                except Exception:  # noqa: BLE001 - stale/out-of-tree path: ignore
                    continue
            return out or None

    def checkpoint_put(self, key: str, data: dict) -> None:
        with session_scope() as s:
            row = s.execute(select(RenderCheckpoint).where(RenderCheckpoint.job_id == self.job_id,
                                                           RenderCheckpoint.scene_key == key)).scalar_one_or_none()
            if row is None:
                s.add(RenderCheckpoint(job_id=self.job_id, scene_key=key, scene_hash=data["scene_hash"], path=rel_to_root(data["path"]),
                                       sha256=data["sha256"], frames=data["frames"]))
            else:
                row.scene_hash, row.path, row.sha256, row.frames = data["scene_hash"], rel_to_root(data["path"]), data["sha256"], data["frames"]

    @property
    def elapsed(self) -> float:
        return time.perf_counter() - self._t0


def submit(kind: str, project_id: str | None, params: dict | None = None, priority: int = 100) -> dict:
    if kind not in HANDLERS:
        raise ValueError(f"unknown job kind '{kind}'")
    lane = HANDLERS[kind][0]
    with session_scope() as s:
        j = RenderJob(id=new_id("job"), project_id=project_id, kind=kind, lane=lane, state="QUEUED", priority=priority,
                      params=params or {}, result={}, progress=0.0)
        s.add(j)
        s.flush()
        out = job_dict(j)
    log_activity("job", f"Queued {kind}", project_id)
    manager.wake()
    return out


def get_job(job_id: str) -> dict:
    with session_scope() as s:
        j = s.get(RenderJob, job_id)
        if j is None:
            raise KeyError(job_id)
        return job_dict(j)


def list_jobs(project_id: str | None = None, states: list[str] | None = None, limit: int = 200) -> list[dict]:
    with session_scope() as s:
        stmt = select(RenderJob).order_by(RenderJob.created_at.desc()).limit(limit)
        if project_id:
            stmt = stmt.where(RenderJob.project_id == project_id)
        if states:
            stmt = stmt.where(RenderJob.state.in_(states))
        return [job_dict(j) for j in s.execute(stmt).scalars()]


def action(job_id: str, act: str, priority: int | None = None) -> dict:
    with session_scope() as s:
        j = s.get(RenderJob, job_id)
        if j is None:
            raise KeyError(job_id)
        if act == "cancel":
            if j.state in ("QUEUED", "PAUSED") and not j.started_at:
                j.state, j.finished_at = "CANCELLED", utcnow()
            elif j.state in ("RUNNING", "PAUSED"):
                j.cancel_requested = True
                j.pause_requested = False
        elif act == "pause":
            if j.state == "QUEUED":
                j.state = "PAUSED"
            elif j.state == "RUNNING":
                j.pause_requested = True
        elif act == "resume":
            if j.state == "PAUSED" and not j.started_at:
                j.state = "QUEUED"
            j.pause_requested = False
        elif act == "retry":
            if j.state not in ("FAILED", "CANCELLED"):
                raise ValueError("Only failed or cancelled jobs can be retried")
            j.state, j.error, j.cancel_requested, j.pause_requested = "QUEUED", None, False, False
            j.progress, j.started_at, j.finished_at, j.stage = 0.0, None, None, "queued (retry - completed scenes are reused)"
        elif act == "priority" and priority is not None:
            j.priority = int(priority)
        elif act == "delete":
            if j.state in ("RUNNING", "PAUSED") and j.started_at:
                raise ValueError("Cancel the job before deleting it")
            s.delete(j)
            return {"id": job_id, "deleted": True}
        else:
            raise ValueError(f"unknown action '{act}'")
        out = job_dict(j)
    manager.wake()
    return out


def recover_on_startup() -> list[str]:
    auto = bool((get_setting("render", {}) or {}).get("auto_resume_interrupted", False))
    touched = []
    with session_scope() as s:
        for j in s.execute(select(RenderJob).where(RenderJob.state.in_(["RUNNING"]))).scalars():
            touched.append(j.id)
            j.recovery_note = f"Interrupted by an app restart at {iso(utcnow())}; completed scenes are kept."
            if auto:
                j.state, j.stage, j.started_at = "QUEUED", "queued (auto-resume after restart)", None
            else:
                j.state, j.error, j.finished_at = "FAILED", "Interrupted by restart. Use Retry to resume from checkpoints.", utcnow()
        for j in s.execute(select(RenderJob).where(RenderJob.state == "PAUSED", RenderJob.started_at.is_not(None))).scalars():
            touched.append(j.id)
            j.recovery_note = "Was paused while running when the app stopped; Retry resumes from checkpoints."
            j.state, j.error, j.finished_at = "FAILED", "Interrupted while paused.", utcnow()
    if touched:
        log_activity("job", f"Recovered {len(touched)} interrupted job(s) on startup")
    return touched


class Manager:
    def __init__(self):
        self._threads: list[threading.Thread] = []
        self._stop = threading.Event()
        self._wake = threading.Event()
        self.lanes = {"render": 1, "task": 1}

    def wake(self) -> None:
        self._wake.set()

    def start(self) -> None:
        if self._threads:
            return
        self._stop.clear()
        workers = int((get_setting("render", {}) or {}).get("workers", 1) or 1)
        self.lanes["render"] = max(1, min(2, workers))
        for lane, n in self.lanes.items():
            for i in range(n):
                t = threading.Thread(target=self._loop, args=(lane,), name=f"jobs-{lane}-{i}", daemon=True)
                t.start()
                self._threads.append(t)

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self._wake.set()
        for t in self._threads:
            t.join(timeout)
        self._threads.clear()

    def _claim(self, lane: str) -> str | None:
        with session_scope() as s:
            j = s.execute(select(RenderJob).where(RenderJob.lane == lane, RenderJob.state == "QUEUED")
                          .order_by(RenderJob.priority, RenderJob.created_at).limit(1)).scalar_one_or_none()
            if j is None:
                return None
            j.state, j.started_at, j.attempts = "RUNNING", utcnow(), (j.attempts or 0) + 1
            j.cancel_requested = j.pause_requested = False
            j.stage = "starting"
            return j.id

    def _loop(self, lane: str) -> None:
        while not self._stop.is_set():
            try:
                jid = self._claim(lane)
            except Exception:  # noqa: BLE001 - database busy; retry shortly
                jid = None
            if jid is None:
                self._wake.wait(1.0)
                self._wake.clear()
                continue
            self.run_job(jid)

    def run_job(self, jid: str) -> None:
        with session_scope() as s:
            j = s.get(RenderJob, jid)
            kind, pid, params = j.kind, j.project_id, dict(j.params or {})
        ctx = JobContext(jid, pid)
        _, fn = HANDLERS[kind]
        state, err, result = "COMPLETED", None, {}
        try:
            result = fn(ctx, params) or {}
        except RenderCancelled:
            state, err = "CANCELLED", "Cancelled by user"
        except Exception as e:  # noqa: BLE001 - recorded on the job
            state, err = "FAILED", f"{type(e).__name__}: {e}"
            log.error("job failed", extra={"job": jid, "kind": kind, "trace": traceback.format_exc()[-2000:]})
            if hasattr(e, "to_dict"):
                result = {"error_detail": e.to_dict()}
        with session_scope() as s:
            j = s.get(RenderJob, jid)
            if j:
                j.state, j.error, j.finished_at = state, (err or None) and err[:2000], utcnow()
                j.elapsed_s = (j.elapsed_s or 0.0) + ctx.elapsed
                j.result = result
                if state == "COMPLETED":
                    j.progress, j.stage = 1.0, "done"
                j.cancel_requested = j.pause_requested = False
        log_activity("job", f"{kind} {state.lower()}" + (f": {err[:200]}" if err else ""), pid)


manager = Manager()
