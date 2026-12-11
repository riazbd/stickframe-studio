"""Restart recovery: jobs that were running when the app stopped are never left 'RUNNING'."""
from backend.database.db import session_scope
from backend.database.models import RenderJob
from backend.database.repo import set_setting
from backend.jobs import queue
from backend.core.ids import new_id
from backend.core.ids import utcnow


def _job(state, started=True):
    with session_scope() as s:
        j = RenderJob(id=new_id("job"), project_id=None, kind="render_preview", lane="render", state=state, priority=100,
                      params={}, result={}, progress=0.4, started_at=utcnow() if started else None)
        s.add(j)
        return j.id


def test_interrupted_jobs_fail_with_retry_note():
    set_setting("render", {"auto_resume_interrupted": False})
    a, b, q = _job("RUNNING"), _job("PAUSED"), _job("QUEUED", started=False)
    touched = queue.recover_on_startup()
    assert a in touched and b in touched and q not in touched
    ja, jb, jq = queue.get_job(a), queue.get_job(b), queue.get_job(q)
    assert ja["state"] == "FAILED" and "Retry" in ja["error"] and ja["recovery_note"]
    assert jb["state"] == "FAILED"
    assert jq["state"] == "QUEUED"
    queue.action(q, "cancel")


def test_auto_resume_requeues():
    set_setting("render", {"auto_resume_interrupted": True})
    a = _job("RUNNING")
    queue.recover_on_startup()
    assert queue.get_job(a)["state"] == "QUEUED"
    queue.action(a, "cancel")
    set_setting("render", {"auto_resume_interrupted": False})


def test_retry_failed_job_requeues():
    a = _job("FAILED")
    assert queue.action(a, "retry")["state"] == "QUEUED"
    queue.action(a, "cancel")
    assert queue.get_job(a)["state"] in ("CANCELLED", "QUEUED")


def test_database_backup_is_readable(work):
    import sqlite3
    from backend.database.backup import backup_database
    dst = backup_database(force=True)
    assert dst is not None and dst.exists()
    with sqlite3.connect(str(dst)) as con:
        assert con.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        assert con.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] >= 1
