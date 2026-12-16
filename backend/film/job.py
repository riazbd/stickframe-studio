"""The studio job that makes a film from a project's script and narration ("render_film").

Settings (the owner's switches; both default to the safe side):
  video_engine               "film" (this engine) or "puppet" (the old one, kept only as evidence; audit F1 to F20)
  film_publishing_approved   False until the owner has watched a pilot and approved it. While False every film is
                             flagged not_for_publishing, so the agency cannot upload it.
"""
from __future__ import annotations

from pathlib import Path

from ..core.ids import new_id, sha256_file
from ..core.paths import rel_to_root, render_dir
from ..database.db import session_scope
from ..database.models import QualityReport, RenderOutput
from ..database.repo import get_setting, log_activity
from ..jobs.queue import handler
from ..story import projects, workflow


def engine() -> str:
    return "puppet" if str(get_setting("video_engine", "film")).lower() == "puppet" else "film"


def publishing_approved() -> bool:
    return get_setting("film_publishing_approved", False) is True


def film_segments(pid: str) -> tuple[str, list[dict]]:
    """(title, [{id, text, path, note}]) from the project's narration and the latest script's picture notes."""
    sc = workflow.latest_script(pid) or {}
    doc = sc.get("doc") or {}
    notes = {s.get("id"): str(s.get("visual") or "") for s in (doc.get("segments") or []) if isinstance(s, dict)}
    segs = []
    for key, s in workflow.segments_for_render(pid).items():
        if not s.get("path"):
            raise ValueError(f"segment {key} has no narration")
        segs.append({"id": key, "text": s["text"], "path": s["path"], "note": notes.get(key, ""),
                     "voice": {"source": s.get("source")}})
    return str(sc.get("title") or doc.get("title") or "Untitled"), segs


@handler("render_film", "render")
def render_film(ctx, params):
    from .pipeline import make_film
    pid = ctx.project_id
    proj = projects.require(pid)
    title, segs = film_segments(pid)
    out = render_dir(pid, ctx.job_id)
    ctx.progress("film", 0.02, "Planning shots from the narration")
    rep = make_film(title, segs, out, fmt=proj.format, log_fn=lambda m: ctx.progress("film", 0.5, m[:200]))
    video = Path(rep["video"])
    sha = sha256_file(video)
    approved = publishing_approved()
    flags = {"engine": "film", "not_for_publishing": not approved,
             "hold_reason": "" if approved else "the film engine is waiting for the owner's approval of a pilot"}
    out_id = new_id("out")
    with session_scope() as s:
        s.add(RenderOutput(id=out_id, job_id=ctx.job_id, project_id=pid, kind="film", path=rel_to_root(video), sha256=sha,
                           meta={"duration": rep["duration"], "flags": flags, "engine": rep["engine"],
                                 "report": rel_to_root(out / "report.json"), "contact_sheet": rel_to_root(rep["contact_sheet"]),
                                 "resources": rep["resources"]}))
        s.add(QualityReport(id=new_id("qcr"), project_id=pid, render_output_id=out_id, output_sha256=sha,
                            style_id=proj.style_id, style_version=rep["engine"][:20],
                            technical={"summary": rep["summary"], "checks": rep["checks"]}, style_checks={},
                            technical_passed=rep["summary"]["passed"], report_path=rel_to_root(out / "report.json")))
    projects.set_stage(pid, "final")
    log_activity("render", f"film made ({rep['duration']:.1f}s, checks {'passed' if rep['summary']['passed'] else 'failed'})", pid)
    failed = [f"{c['check']}: {c['detail']}"[:200] for c in rep["checks"] if c["level"] in ("fail", "unchecked")]
    return {"output_id": out_id, "video": rel_to_root(video), "sha256": sha, "qc_passed": rep["summary"]["passed"],
            "flags": flags, "qc_failed": failed, "duration": rep["duration"], "engine": "film",
            "contact_sheet": rel_to_root(rep["contact_sheet"]), "report": rel_to_root(out / "report.json")}
