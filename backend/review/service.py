"""Human visual review records, tied to the exact output file (sha256) and style version.

A review can only approve when the reviewer confirms they watched the whole output at normal
speed at the intended size, and every criterion is marked. Technical QC never fills this in.
"""
from __future__ import annotations

from sqlalchemy import select

from ..core.ids import iso, new_id, sha256_file
from ..core.paths import from_root
from ..database.db import session_scope
from ..database.models import Episode, RenderOutput, ReviewRecord
from ..database.repo import log_activity
from ..story.projects import get_project, set_stage
from ..styles.registry import get_style


class ReviewError(ValueError):
    pass


def rev_dict(r: ReviewRecord) -> dict:
    return {"id": r.id, "project_id": r.project_id, "render_output_id": r.render_output_id, "output_sha256": r.output_sha256,
            "style_version": r.style_version, "target": r.target, "reviewer": r.reviewer, "result": r.result,
            "criteria": r.criteria, "failed_criteria": r.failed_criteria, "viewing": r.viewing, "notes": r.notes,
            "reviewed_at": iso(r.reviewed_at), "asset_fingerprints": r.asset_fingerprints}


def create_review(pid: str, output_id: str, data: dict) -> dict:
    proj = get_project(pid)
    style = get_style(proj["style_id"])
    with session_scope() as s:
        out = s.get(RenderOutput, output_id)
        if out is None or out.project_id != pid:
            raise KeyError(output_id)
        path, sha, kind, job_id, meta = out.path, out.sha256, out.kind, out.job_id, dict(out.meta or {})
        ep = s.execute(select(Episode).where(Episode.project_id == pid)).scalar_one_or_none()
        ep_id = ep.id if ep else None
    current = sha256_file(from_root(path))
    if current != sha:
        raise ReviewError("The output file changed after rendering; re-render before reviewing.")
    criteria = data.get("criteria") or {}
    ids = [c["id"] for c in style.visual_review_criteria()]
    missing = [i for i in ids if criteria.get(i) not in ("pass", "fail", "na")]
    result = data.get("result")
    if result not in ("approved", "changes_requested", "rejected"):
        raise ReviewError("result must be approved, changes_requested or rejected")
    viewing = data.get("viewing") or {}
    failed = [i for i in ids if criteria.get(i) == "fail"]
    if result == "approved":
        if missing:
            raise ReviewError(f"Mark every criterion before approving: {missing}")
        if failed:
            raise ReviewError(f"Cannot approve with failed criteria: {failed}")
        if not viewing.get("watched_full") or not viewing.get("normal_speed"):
            raise ReviewError("Approval requires watching the whole output at normal speed.")
        if proj["format"] == "short" and not viewing.get("phone_size"):
            raise ReviewError("Shorts must be reviewed at phone size (portrait).")
        if meta.get("flags", {}).get("not_for_publishing") and kind == "final":
            raise ReviewError("This output contains placeholder or missing narration and cannot be approved for publishing.")
    reviewer = (data.get("reviewer") or "").strip()[:100]
    if not reviewer:
        raise ReviewError("Reviewer name is required")
    with session_scope() as s:
        r = ReviewRecord(id=new_id("rev"), project_id=pid, episode_id=ep_id, render_output_id=output_id, render_job_id=job_id,
                         output_sha256=sha, style_version=proj["style_version"],
                         asset_fingerprints={"style": f"{proj['style_id']}@{proj['style_version']}", "output_kind": kind},
                         target=kind, reviewer=reviewer, result=result, criteria=criteria, failed_criteria=failed,
                         viewing=viewing, notes=(data.get("notes") or "")[:5000])
        s.add(r)
        s.flush()
        out = rev_dict(r)
    if result == "approved" and kind == "final":
        set_stage(pid, "review")
    log_activity("review", f"{kind} reviewed by {reviewer}: {result}", pid)
    return out


def list_reviews(pid: str) -> list[dict]:
    with session_scope() as s:
        return [rev_dict(r) for r in s.execute(select(ReviewRecord).where(ReviewRecord.project_id == pid)
                                                .order_by(ReviewRecord.reviewed_at.desc())).scalars()]
