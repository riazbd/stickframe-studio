"""Scene painter API: status, the per-project place plan, painting jobs and the pictures themselves."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import FileResponse

from ..core.paths import assert_allowed, from_root
from ..jobs.queue import submit
from ..painting import budget, cloudflare_painter, kaggle_painter, modal_app, modal_client, service
from ..story import projects, workflow

router = APIRouter(tags=["painting"])


@router.get("/painter/status")
def painter_status(live: bool = False):
    """Never returns credentials. `live=true` also reads Modal's billing (a network call)."""
    cfg = budget.settings()
    out = {"enabled": cfg.get("enabled", True), "order": cfg.get("order", list(budget.DEFAULT_ORDER)),
           "kaggle": {"configured": kaggle_painter.configured(), "model": kaggle_painter.MODEL_ID,
                      "paused_until": kaggle_painter.paused_until() or None},
           "modal": {"configured": modal_client.configured(), "credentials": modal_client.credential_source(),
                     "app": modal_app.APP_NAME, "model": modal_app.MODEL_ID, "gpu": modal_app.GPU,
                     "spent_this_month_usd": round(budget.spent_this_month(), 3),
                     "cap_usd_month": float(cfg.get("modal_cap_usd_month", 26.0)),
                     "workspace_ceiling_usd": float(cfg.get("workspace_ceiling_usd", 28.0)),
                     "estimate_per_short_usd": budget.estimate_usd(8, modal_app.GPU)},
           "cloudflare": {"configured": cloudflare_painter.configured(), "model": cloudflare_painter.MODEL,
                          "images_today": cloudflare_painter.images_today(),
                          "images_per_day": int(cfg.get("cloudflare_images_per_day", 20))}}
    if live and out["modal"]["configured"]:
        try:
            out["modal"]["workspace_metered_usd"] = modal_client.workspace_metered_usd()
        except modal_client.PainterUnavailable as e:
            out["modal"]["error"] = str(e)
    return out


def _scenes(pid: str) -> tuple[dict, list[dict]]:
    proj = projects.get_project(pid)
    sb = workflow.latest_storyboard(pid)
    if sb is None:
        raise ValueError("Create a storyboard first")
    return proj, sb["storyboard"]["scenes"]


@router.get("/projects/{pid}/paintings")
def project_paintings(pid: str):
    projects.require(pid)
    proj = projects.get_project(pid)
    sb = workflow.latest_storyboard(pid)
    places = service.plan(pid, sb["storyboard"]["scenes"], proj["style_id"]) if sb else []
    return {"paintable": service.kit_for(proj["style_id"]) is not None, "places": places,
            "paintings": service.list_paintings(pid)}


@router.post("/projects/{pid}/paintings/paint")
def paint(pid: str, body: dict | None = None):
    """Paint every place that has no picture yet; `keys` limits it, `force` paints a new version."""
    b = body or {}
    proj, _ = _scenes(pid)
    if service.kit_for(proj["style_id"]) is None:
        raise ValueError(f"Style {proj['style_id']} keeps its hand-built backgrounds; it has no painting kit.")
    keys = [str(k)[:100] for k in (b.get("keys") or [])][:60] or None
    return submit("paint_scenes", pid, {"keys": keys, "force": bool(b.get("force"))})


@router.get("/projects/{pid}/paintings/{asset_id}/image")
def painting_image(pid: str, asset_id: str):
    for p in service.list_paintings(pid):
        if p["id"] == asset_id:
            return FileResponse(assert_allowed(from_root(p["path"])), media_type="image/png")
    raise KeyError(asset_id)


@router.post("/projects/{pid}/paintings/{asset_id}/activate")
def painting_activate(pid: str, asset_id: str):
    projects.require(pid)
    return service.activate(pid, asset_id)
