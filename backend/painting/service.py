"""Scene painting: plan which places need a picture, paint them in one batch, store them, attach them at render.

A painting belongs to a project and a *place key*: (location or background template, time of day). Every scene at
that place shares the picture, so a location looks the same in every shot. A place painted for one time of day is
used as the reference for its other times of day (Modal only), keeping the layout.

Painter order (settings; default since 2026-12-12): Kaggle SDXL-Lightning on the owner's free weekly GPU hours ->
Cloudflare flux-1-schnell (free neurons) -> Modal (budget-guarded) -> the painting library -> the hand-built set. Scenes
can opt out with background.paint = false.
"""
from __future__ import annotations

import hashlib
import io
import re
from pathlib import Path

from PIL import Image, ImageFilter
from sqlalchemy import select

from ..core.ids import new_id, sha256_file
from ..core.logging_setup import get_logger
from ..core.paths import PROJECTS_DIR, project_dir, rel_to_root, from_root, resolve_inside
from ..database.db import session_scope
from ..database.models import Asset, AssetLicense
from ..database.repo import log_activity
from ..rendering.mood import scene_look
from ..styles.registry import canonical, get_style
from . import budget, cloudflare_painter, floor_mask, kaggle_painter, modal_app, modal_client, picture_check, scene_fit
from .kit import story_world

log = get_logger("stickframe.painter")

PORTRAIT = (1152, 2048)
LANDSCAPE = (2048, 1152)
LICENSES = {
    "kaggle": ("Generated on the owner's free Kaggle GPU with Stable Diffusion XL base 1.0 and ByteDance SDXL-Lightning "
               "(CreativeML Open RAIL++-M licence)", "https://huggingface.co/ByteDance/SDXL-Lightning"),
    "modal": ("Generated on the owner's Modal account (MiniMax-H3-Image or Qwen-Image-2.1; see the painting's model)",
              "https://huggingface.co/MiniMaxAI/MiniMax-H3-Image"),
    "cloudflare": ("Generated with FLUX.1 [schnell] on Cloudflare Workers AI (Apache-2.0 model licence)",
                   "https://developers.cloudflare.com/workers-ai/models/flux-1-schnell/"),
}


def kit_for(style_id: str):
    style = get_style(style_id)
    fn = getattr(style, "paint_kit", None)
    return fn() if fn else None


def place_key(bg: dict) -> str:
    loc = re.sub(r"[^a-z0-9]+", "-", (bg.get("location") or "").lower()).strip("-")[:60]
    return f"{loc or bg.get('template', 'blank')}@{bg.get('time_of_day', 'day')}"


def _wants_paint(scene: dict) -> bool:
    bg = scene.get("background") or {}
    return bg.get("paint", True) is not False and bg.get("template", "blank") != "blank"


# ----------------------------------------------------------------------------------------------- records
def _asset_dict(a: Asset) -> dict:
    m = dict(a.meta or {})
    return {"id": a.id, "path": a.path, "key": m.get("key"), "active": m.get("active", True), "painter": m.get("painter"),
            "template": m.get("template"), "location": m.get("location"), "time_of_day": m.get("time_of_day"),
            "width": m.get("width"), "height": m.get("height"), "seed": m.get("seed"), "cost_usd": m.get("cost_usd"),
            "neurons": m.get("neurons"), "prompt": m.get("prompt"), "floor": m.get("floor") or {},
            "floor_top": m.get("floor_top") or {},
            "created_at": a.created_at.isoformat() if a.created_at else None}


def list_paintings(pid: str, active_only: bool = False) -> list[dict]:
    with session_scope() as s:
        rows = s.execute(select(Asset).where(Asset.project_id == pid, Asset.kind == "painting")
                         .order_by(Asset.created_at)).scalars().all()
        out = [_asset_dict(a) for a in rows]
    return [p for p in out if p["active"]] if active_only else out


def active_map(pid: str) -> dict[str, dict]:
    m: dict[str, dict] = {}
    for p in list_paintings(pid, active_only=True):
        m[p["key"]] = p  # later rows win
    return m


MAX_VIEWS = 3


def views_for(n_scenes: int, max_views: int | None = None) -> int:
    """How many viewpoints of one place a video gets (main, reverse angle, corner), at most painter.max_views.
    On 2026-12-11 MiniMax-H3 repainted a reference almost unchanged, so views are now asked in words alone (each its
    own composition of the place). Default 3: the owner saw whole videos sit on one picture."""
    cap = int(budget.settings().get("max_views", MAX_VIEWS)) if max_views is None else max_views
    return max(1, min(MAX_VIEWS, cap, n_scenes))


def view_key(base: str, view: int) -> str:
    return base if view == 0 else f"{base}~{view}"


def _scene_views(scenes: list[dict]) -> dict[int, tuple[str, int]]:
    """scene index -> (base place key, view number), alternating the views over the scenes of each place."""
    count: dict[str, int] = {}
    for sc in scenes:
        if _wants_paint(sc):
            k = place_key(sc.get("background") or {})
            count[k] = count.get(k, 0) + 1
    seen: dict[str, int] = {}
    out = {}
    for i, sc in enumerate(scenes):
        if not _wants_paint(sc):
            continue
        k = place_key(sc.get("background") or {})
        out[i] = (k, seen.get(k, 0) % views_for(count[k]))
        seen[k] = seen.get(k, 0) + 1
    return out


def plan(pid: str, scenes: list[dict], style_id: str) -> list[dict]:
    """Places (and viewpoints of each place) that the scenes need, with their current painting (if any)."""
    if kit_for(style_id) is None:
        return []
    have = active_map(pid)
    groups: dict[str, dict] = {}
    for i, (base, view) in _scene_views(scenes).items():
        sc = scenes[i]
        bg = sc.get("background") or {}
        k = view_key(base, view)
        g = groups.setdefault(k, {"key": k, "base": base, "view": view, "template": bg.get("template", "blank"),
                                  "location": bg.get("location", ""), "time_of_day": bg.get("time_of_day", "day"),
                                  "mood": bg.get("mood", "neutral"), "scene_ids": [], "features": [],
                                  "painting": have.get(k)})
        g["scene_ids"].append(sc.get("scene_id"))
        for w in scene_fit.landmark_words([sc]) + scene_fit.set_piece_words([sc]):
            if w not in g["features"]:
                g["features"].append(w)
    return sorted(groups.values(), key=lambda g: (g["view"], g["key"]))


def _save(pid: str, style_id: str, g: dict, img: Image.Image, painter: str, extra: dict) -> dict:
    pdir = resolve_inside(project_dir(pid), "paintings")
    pdir.mkdir(parents=True, exist_ok=True)
    aid = new_id("pnt")
    path = resolve_inside(pdir, f"{aid}.png")
    img.convert("RGB").save(path, "PNG", optimize=False)
    meta = {"key": g["key"], "template": g["template"], "location": g["location"], "time_of_day": g["time_of_day"],
            "mood": g["mood"], "style_id": style_id, "painter": painter, "width": img.width, "height": img.height,
            "active": True, **extra}
    lic, src = LICENSES[painter]
    with session_scope() as s:
        for old in s.execute(select(Asset).where(Asset.project_id == pid, Asset.kind == "painting")).scalars():
            om = dict(old.meta or {})
            if om.get("key") == g["key"] and om.get("active", True):
                om["active"] = False
                old.meta = om
        s.add(Asset(id=aid, project_id=pid, kind="painting", name=f"{g['key']}", path=rel_to_root(path),
                    sha256=sha256_file(path), origin="generated-image", meta=meta))
        s.flush()
        s.add(AssetLicense(asset_id=aid, license=lic, source=src, attribution=None, verified=True,
                           notes="Scenery painted for this project; no people, text or logos requested."))
    return {"id": aid, "path": rel_to_root(path), **meta}


def activate(pid: str, asset_id: str) -> dict:
    """Make an earlier painting of a place the one that renders again (the others of that place are kept, inactive)."""
    with session_scope() as s:
        rows = s.execute(select(Asset).where(Asset.project_id == pid, Asset.kind == "painting")).scalars().all()
        target = next((a for a in rows if a.id == asset_id), None)
        if target is None:
            raise KeyError(asset_id)
        key = (target.meta or {}).get("key")
        for a in rows:
            m = dict(a.meta or {})
            if m.get("key") == key:
                m["active"] = a.id == asset_id
                a.meta = m
        return _asset_dict(target)


def _seed(pid: str, key: str, attempt: int) -> int:
    return int(hashlib.sha256(f"{pid}|{key}|{attempt}".encode()).hexdigest()[:8], 16)


def _png(path: str) -> bytes:
    p = from_root(path)
    buf = io.BytesIO()
    Image.open(p).convert("RGB").save(buf, "PNG")
    return buf.getvalue()


# ----------------------------------------------------------------------------------------------- painting
def paint_project(pid: str, scenes: list[dict], style_id: str, fmt: str, keys: list[str] | None = None,
                  force: bool = False, progress=None) -> dict:
    kit = kit_for(style_id)
    cfg = budget.settings()
    if kit is None:
        return {"painted": [], "skipped": "This style keeps its hand-built backgrounds (no painting kit)."}
    if not cfg.get("enabled", True):
        return {"painted": [], "skipped": "Painting is turned off in Settings."}
    groups = plan(pid, scenes, style_id)
    if keys:
        groups = [g for g in groups if g["key"] in keys]
    todo = [g for g in groups if force or g["painting"] is None]
    if not todo:
        return {"painted": [], "skipped": "Every place already has a painting."}
    portrait = fmt != "long"
    w, h = PORTRAIT if portrait else LANDSCAPE
    attempts: dict[str, int] = {}
    for p in list_paintings(pid):
        attempts[p["key"]] = attempts.get(p["key"], 0) + 1
    order = [p for p in cfg.get("order", list(budget.DEFAULT_ORDER)) if p in budget.PAINTERS]
    painted, errors, notes = [], [], []
    stats = {"rejected": 0}

    world = story_world([g["location"] for g in groups])

    def job(g: dict, ref: dict | None) -> dict:
        prompt = kit.prompt(g["template"], g["location"], g["time_of_day"], g["mood"], portrait,
                            same_place_as_reference=bool(ref) and not g["view"], features=g.get("features"),
                            view=g["view"], view_ref=False, world=world)
        return {"group": g, "prompt": prompt, "seed": _seed(pid, g["key"], attempts.get(g["key"], 0)), "ref": ref}

    # Main views first (a place painted earlier at another time of day is the reference, keeping the layout), then
    # the other viewpoints, asked in words alone, in the same batch: one model load, and if a limit runs out the
    # main views are already done (scenes of a missing view fall back to the main view).
    by_loc = {}
    for p in list_paintings(pid, active_only=True):
        if "~" not in p["key"]:
            by_loc.setdefault(p["key"].split("@")[0], p)
    jobs = []
    for g in sorted(todo, key=lambda g: (g["view"], g["key"])):
        ref = by_loc.get(g["key"].split("@")[0]) if g["view"] == 0 else None
        jobs.append(job(g, ref if ref and ref["key"] != g["key"] else None))
    models = budget.best_model(len(todo))
    _run_painters(pid, style_id, jobs, order, w, h, painted, errors, notes, stats, progress, allow_cloudflare_refs=True,
                  models=models)
    if stats["rejected"]:
        notes.append(f"{stats['rejected']} painting(s) showed a person or writing and were not used.")
    if painted:
        log_activity("painting", f"Painted {len(painted)} view(s)" + (f"; {len(errors)} left hand-built" if errors else ""), pid)
    return {"painted": painted, "unpainted": errors, "notes": notes}


def _modal_rounds(pid, style_id, remaining, model, cl, w, h, painted, notes, stats, progress):
    """Paint on one Modal model; round 2 repaints, on new seeds, what the inspector rejected. Returns what is left."""
    gpu = "H200" if model == "h3" else modal_app.GPU
    for rnd in range(2):
        if not remaining:
            break
        est = budget.estimate_usd(len(remaining), gpu, warm=rnd > 0, model=model)
        budget.check(est, modal_client.workspace_metered_usd(cl))
        if progress:
            progress(0.1 + 0.3 * rnd, f"Painting {len(remaining)} view(s) on Modal ({model})")
        if rnd:
            for j in remaining:
                j["seed"] = _seed(pid, j["group"]["key"], 1000 + rnd)
        batch = [{"prompt": j["prompt"], "width": w, "height": h, "seed": j["seed"],
                  "refs": [_png(j["ref"]["path"])] if j["ref"] else []} for j in remaining]
        res = modal_client.paint(batch, cl, model=model)
        cost = round((res["wall_s"] + budget.IDLE_S) / 3600.0 * budget.rate(res.get("gpu", gpu)), 4)
        budget.record_spend(cost, model)
        per = round(cost / max(1, len(res["images"])), 4)
        left = remaining[len(res["images"]):]
        for j, im in zip(remaining, res["images"]):
            img = Image.open(io.BytesIO(im["png"])).convert("RGB")
            ok, why = picture_check.acceptable(img)
            if not ok:
                stats["rejected"] += 1
                log.info("painting of %s rejected (%s)", j["group"]["key"], why)
                left.append(j)
                continue
            painted.append(_save(pid, style_id, j["group"], img, "modal",
                                 {"model": res.get("model"), "gpu": res.get("gpu"), "seed": j["seed"],
                                  "prompt": j["prompt"], "cost_usd": per, "seconds": im["seconds"],
                                  "ref": (j["ref"] or {}).get("id"), "check": why}))
        notes.append(f"Modal {model} painted {len(res['images'])} in {res['wall_s']:.0f} s (about ${cost:.3f}, model load "
                     f"{res.get('load_s', 0):.0f} s).")
        remaining = left
    return remaining


# Kaggle paints each place twice, with two seeds, in the same batch: the model is already loaded, a second picture
# costs a few GPU seconds, and when the inspector rejects the first the second usually passes. Before this
# (2026-12-13, parking meter Short) the inspector turned down 6 of 8 Kaggle pictures and the paid-credit painter
# redrew 5 of them.
KAGGLE_TAKES = 2
KAGGLE_SEED_STEP = 1_000_003


def _kaggle_rounds(pid, style_id, remaining, w, h, painted, notes, stats, progress):
    """Paint on Kaggle in batches of up to MAX_JOBS pictures (one model load per batch), KAGGLE_TAKES takes per place.
    The first take the inspector accepts is kept; places with no accepted take go to the next painter. Words only:
    Kaggle gets no reference picture."""
    left = []
    per = max(1, kaggle_painter.MAX_JOBS // KAGGLE_TAKES)
    for b0 in range(0, len(remaining), per):
        chunk = remaining[b0:b0 + per]
        if progress:
            progress(0.1 + 0.4 * b0 / max(1, len(remaining)), f"Painting {len(chunk)} view(s) on Kaggle")
        batch = [{"prompt": j["prompt"], "width": w, "height": h, "seed": int(j["seed"]) + t * KAGGLE_SEED_STEP}
                 for j in chunk for t in range(KAGGLE_TAKES)]
        try:
            res = kaggle_painter.paint(batch)
        except Exception as e:  # noqa: BLE001 - quota, queue, network or API error: the next painter takes the rest
            notes.append(f"Kaggle: {str(e)[:200]}")
            log.info("Kaggle painter failed: %s", e)
            return left + remaining[b0:]
        images = list(res["images"]) + [None] * (len(batch) - len(res["images"]))
        n_ok = 0
        for k, j in enumerate(chunk):
            kept = False
            for t in range(KAGGLE_TAKES):
                im = images[k * KAGGLE_TAKES + t]
                if not im:
                    continue
                img = Image.open(io.BytesIO(im["png"])).convert("RGB")
                if img.size != (w, h):
                    img = img.resize((w, h), Image.LANCZOS)
                ok, why = picture_check.acceptable(img)
                if not ok:
                    stats["rejected"] += 1
                    log.info("painting of %s take %d rejected (%s)", j["group"]["key"], t + 1, why)
                    continue
                n_ok += 1
                painted.append(_save(pid, style_id, j["group"], img, "kaggle",
                                     {"model": res.get("model"), "gpu": res.get("gpu"),
                                      "seed": batch[k * KAGGLE_TAKES + t]["seed"],
                                      "prompt": kaggle_painter.condense(j["prompt"]), "seconds": im.get("seconds"),
                                      "check": why, "take": t + 1}))
                kept = True
                break
            if not kept:
                left.append(j)
        notes.append(f"Kaggle painted {n_ok} of {len(chunk)} places ({len(batch)} pictures) in {res['wall_s']:.0f} s "
                     f"(free GPU, model load {res.get('load_s') or 0:.0f} s).")
    return left


def _run_painters(pid, style_id, jobs, order, w, h, painted, errors, notes, stats, progress, allow_cloudflare_refs,
                  models=("qwen",)):
    remaining = list(jobs)
    for name in order:
        if not remaining:
            break
        if name == "kaggle" and kaggle_painter.available():
            remaining = _kaggle_rounds(pid, style_id, remaining, w, h, painted, notes, stats, progress)
        elif name == "cloudflare":
            remaining = _cloudflare(pid, style_id, remaining, painted, notes, stats, progress, allow_cloudflare_refs)
        elif name == "modal":
            remaining = _modal(pid, style_id, remaining, w, h, painted, notes, stats, progress, models)
    for j in remaining:
        if not _from_library(pid, style_id, j["group"], w, h, painted, notes):
            errors.append(j["group"]["key"])


def _modal(pid, style_id, remaining, w, h, painted, notes, stats, progress, models):
    if not modal_client.configured():
        return remaining
    try:
        cl = modal_client.client()
        for model in models:
            try:
                remaining = _modal_rounds(pid, style_id, remaining, model, cl, w, h, painted, notes, stats, progress)
            except modal_client.PainterUnavailable as e:  # this model failed: the next one takes the rest
                notes.append(f"{model}: {str(e)[:200]}")
                log.info("Modal painter %s failed: %s", model, e)
            if not remaining:
                break
    except (budget.BudgetRefused, modal_client.PainterUnavailable) as e:
        notes.append(str(e))
        log.info("Modal painter skipped: %s", e)
    return remaining


def _cloudflare(pid, style_id, remaining, painted, notes, stats, progress, allow_cloudflare_refs):
    if not cloudflare_painter.configured():
        return remaining
    left = []
    for i, j in enumerate(remaining):
        if j["ref"] and not allow_cloudflare_refs:
            left.append(j)
            continue
        if progress:
            progress(0.6 + 0.4 * i / max(1, len(remaining)), f"Painting {j['group']['key']} on Cloudflare")
        try:
            img, neurons = cloudflare_painter.paint(j["prompt"], j["seed"])
        except Exception as e:  # noqa: BLE001 - quota or provider error: stop using Cloudflare for this batch
            if "nsfw" in str(e).lower():
                # parking-meter Short 2026-12-13: one ordinary street prompt tripped Cloudflare's filter and the whole
                # batch stopped. A refused prompt is about that picture only: the others still go to Cloudflare.
                log.info("cloudflare refused one prompt as unsafe: %s", j["prompt"][:240])
                notes.append(f"Cloudflare refused the {j['group']['key']} prompt (filter); the next painter takes it")
                left.append(j)
                continue
            notes.append(f"Cloudflare painting stopped: {str(e)[:200]}")
            left += remaining[i:]
            break
        ok, why = picture_check.acceptable(img)
        if not ok:
            stats["rejected"] += 1
            left.append(j)
            continue
        painted.append(_save(pid, style_id, j["group"], img, "cloudflare",
                             {"model": cloudflare_painter.MODEL, "seed": j["seed"], "prompt": j["prompt"],
                              "neurons": round(neurons, 1), "check": why}))
    remaining = left
    return remaining


# Paintings made after rooms were framed as sets (commit 65908e4): earlier ones often showed a corridor under a sky.
LIBRARY_SINCE = "2026-12-12T10:30:00"


def _from_library(pid: str, style_id: str, g: dict, w: int, h: int, painted: list, notes: list) -> bool:
    """No painter could paint this place now (free quota spent, provider down): reuse a good painting of the same
    place, or else of the same kind of place, made for another project in this style and orientation. The project's
    own seed picks among several, so videos don't all share one picture. Returns whether one was used."""
    want_portrait = h > w
    best: list[tuple[int, Asset]] = []
    with session_scope() as s:
        rows = s.execute(select(Asset).where(Asset.kind == "painting", Asset.project_id != pid)).scalars().all()
        for a in rows:
            m = dict(a.meta or {})
            if canonical(m.get("style_id")) != canonical(style_id) or not m.get("active", True) or m.get("library_from"):
                continue
            if scene_look({"time_of_day": m.get("time_of_day"), "mood": m.get("mood")}) != scene_look(g):
                continue  # a bright painting never stands in for a tense scene, or the other way round
            if a.created_at is None or a.created_at.isoformat() < LIBRARY_SINCE:
                continue
            if bool((m.get("height") or 0) > (m.get("width") or 0)) != want_portrait:
                continue
            if m.get("time_of_day") != g["time_of_day"] or m.get("template") != g["template"]:
                continue
            key = str(m.get("key") or "")
            view = int(key.split("~")[1]) if "~" in key and key.split("~")[1].isdigit() else 0
            score = 3 if key == g["key"] else (2 if key.split("@")[0] == g["key"].split("@")[0] else (1 if view == g["view"] else 0))
            best.append((score, a))
        if not best:
            return False
        top = max(sc for sc, _ in best)
        cands = sorted((a for sc, a in best if sc == top), key=lambda a: a.id)
        pick = cands[_seed(pid, g["key"], 0) % len(cands)]
        src = from_root(pick.path)
        pm = dict(pick.meta or {})
    if not Path(src).exists():
        return False
    img = Image.open(src).convert("RGB")
    painted.append(_save(pid, style_id, g, img, pm.get("painter") or "cloudflare",
                         {"library_from": pick.id, "model": pm.get("model"), "prompt": pm.get("prompt")}))
    notes.append(f"{g['key']}: reused a painting of {pm.get('location') or pm.get('template')} from the library")
    return True


# ----------------------------------------------------------------------------------------------- rendering
FLOOR_TRIES = 2
FLOOR_FRAME = {"short": (540, 960), "long": (960, 540)}


def measure_floors(pid: str, fmt: str, limit: int = 40) -> int:
    """Read where people can stand in each active painting, as the frame shows it (the painting is cover-cropped to
    the video's shape, so a square picture loses its top and bottom in a wide video). Cached in the asset's meta, so
    each picture is read once per shape. 2026-12-12: figures stood in the air because every room got the same feet
    line whatever the picture showed. Returns how many pictures were read."""
    w, h = FLOOR_FRAME.get(fmt, FLOOR_FRAME["long"])
    done = 0
    for p in list_paintings(pid, active_only=True):
        # 2026-12-13: also where furniture stands on the floor, read from the pixels (floor_mask), for every picture:
        # it needs no model, so it is there even when the vision reading failed
        need_profile = (p.get("floor_top") or {}).get(fmt) is None
        need_read = done < limit and (p.get("floor") or {}).get(fmt) is None
        if need_read:
            with session_scope() as s:
                a = s.get(Asset, p["id"])
                tries = int(((a.meta or {}).get("floor_tries") or {}).get(fmt, 0)) if a else FLOOR_TRIES
            need_read = tries < FLOOR_TRIES
        if not (need_read or need_profile):
            continue
        img = load_for_render(p, w, h)
        reading = None
        if need_read:
            reading = picture_check.floor(img) if img is not None else None
            done += 1
        profile = floor_mask.floor_profile(img) if need_profile and img is not None else None
        with session_scope() as s:
            a = s.get(Asset, p["id"])
            if a is None:
                continue
            m = dict(a.meta or {})
            if need_read:
                if reading:
                    m["floor"] = {**(m.get("floor") or {}), fmt: reading}
                else:
                    m["floor_tries"] = {**(m.get("floor_tries") or {}), fmt: tries + 1}
            if need_profile and img is not None:
                m["floor_top"] = {**(m.get("floor_top") or {}), fmt: profile or []}
            a.meta = m
    return done


def attach(pid: str, scenes: list[dict], style_id: str, fmt: str | None = None) -> list[dict]:
    """Return scenes with background.painting set to the active painting's id and path (used by the compositor).
    The id is part of the scene, so a new painting invalidates that scene's render checkpoint."""
    if kit_for(style_id) is None:  # never trust a painting reference that arrived inside a scene
        return [{**sc, "background": {k: v for k, v in (sc.get("background") or {}).items() if k != "painting"}} for sc in scenes]
    have = active_map(pid)
    views = _scene_views(scenes)
    out = []
    for i, sc in enumerate(scenes):
        sc = dict(sc)
        bg = dict(sc.get("background") or {})
        p = None
        if i in views:
            base, view = views[i]
            p = have.get(view_key(base, view)) or have.get(base)
        if p:
            bg["painting"] = {"id": p["id"], "path": p["path"]}
            fl = (p.get("floor") or {}).get(fmt) if fmt else None
            if fl:  # where people stand in this picture, as the frame shows it (scene_runtime fits the cast to it)
                bg["painting"]["floor"] = {k: fl[k] for k in ("feet_y", "person_h", "horizon", "clear_left", "clear_right")
                                           if k in fl}
            top = (p.get("floor_top") or {}).get(fmt) if fmt else None
            if top:  # how far up the open floor reaches across the picture (floor_fit keeps people off furniture)
                bg["painting"]["floor_top"] = list(top)
        else:
            bg.pop("painting", None)
        sc["background"] = bg
        out.append(sc)
    return out


def load_for_render(painting: dict, w: int, h: int) -> Image.Image | None:
    """Cover-fit the painting to (w, h). Returns None if the file is missing (the procedural background is used)."""
    try:
        p = from_root(str(painting["path"]))
        # only a project's own paintings folder: projects/<pid>/paintings/<file>.png
        if p.parent.name != "paintings" or PROJECTS_DIR.resolve() not in p.parents or p.suffix.lower() != ".png":
            return None
    except Exception:  # noqa: BLE001
        return None
    if not Path(p).exists():
        return None
    img = Image.open(p).convert("RGB")
    sc = max(w / img.width, h / img.height)
    nw, nh = max(w, round(img.width * sc)), max(h, round(img.height * sc))
    img = img.resize((nw, nh), Image.Resampling.LANCZOS)
    x0, y0 = (nw - w) // 2, (nh - h) // 2
    img = img.crop((x0, y0, x0 + w, y0 + h))
    if sc > 1.3:  # upscaled: restore a little edge crispness
        img = img.filter(ImageFilter.UnsharpMask(radius=1.6, percent=60, threshold=2))
    return img
