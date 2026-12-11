"""Free GPU painter on the owner's Kaggle account (30 GPU hours a week, T4).

Kaggle runs batch jobs ("kernels"): we push a private script, Kaggle queues and runs it on a GPU, and we download the
pictures it writes. A job takes minutes to start, so this suits the agency (unattended) better than the studio UI.

Safety:
- The kernel source is our own template (KERNEL_TEMPLATE). Prompts and sizes travel inside it as base64 JSON that the
  script decodes as data; nothing from an AI reply is ever placed into code.
- The token is sent only in the Authorization header, never logged and never put in a URL.
- Output files are accepted only as PNGs with the names we asked for; anything else is ignored.
- When Kaggle reports the weekly quota is used, the painter pauses itself until the quota resets.
"""
from __future__ import annotations

import base64
import io
import json
import re
import time
from datetime import datetime, timedelta, timezone

import httpx
from PIL import Image

from ..core import secrets
from ..core.logging_setup import get_logger
from ..database.repo import get_setting, set_setting

log = get_logger("stickframe.painter")

API = "https://www.kaggle.com/api/v1"
KERNEL_SLUG = "stickframe-painter"
POLL_S = 20
MAX_WAIT_S = 45 * 60
MAX_JOBS = 24

# Filled in by the model choice (see docs/AGENCY_PLAN.md decisions log). The script reads JOBS (base64 JSON) and writes
# /kaggle/working/<name>.png for each job, plus /kaggle/working/result.json with timings.
MODEL_ID = ""
KERNEL_TEMPLATE = ""


class PainterUnavailable(Exception):
    pass


def _creds() -> tuple[str, str] | None:
    u, t = secrets.get_secret("KAGGLE_USERNAME"), secrets.get_secret("KAGGLE_API_TOKEN")
    return (u, t) if u and t else None


def configured() -> bool:
    return bool(_creds()) and bool(KERNEL_TEMPLATE)


def _state() -> dict:
    return dict(get_setting("kaggle_painter", {}) or {})


def paused_until() -> float:
    return float(_state().get("paused_until", 0.0))


def _pause(hours: float, why: str) -> None:
    st = _state()
    st["paused_until"] = time.time() + hours * 3600
    st["why"] = why[:200]
    set_setting("kaggle_painter", st)


def _next_quota_reset(now: datetime | None = None) -> float:
    """Kaggle's GPU week restarts on Saturday 00:00 UTC; resume a little after it."""
    now = now or datetime.now(timezone.utc)
    days = (5 - now.weekday()) % 7 or 7
    reset = (now + timedelta(days=days)).replace(hour=0, minute=30, second=0, microsecond=0)
    return (reset - now).total_seconds() / 3600


def available() -> bool:
    return configured() and time.time() >= paused_until()


def _headers() -> dict:
    c = _creds()
    if not c:
        raise PainterUnavailable("Kaggle is not connected.")
    return {"Authorization": f"Bearer {c[1]}"}


def build_source(jobs: list[dict]) -> str:
    clean = []
    for i, j in enumerate(jobs[:MAX_JOBS]):
        clean.append({"name": f"img{i:02d}", "prompt": str(j["prompt"])[:2000],
                      "width": max(256, min(2048, int(j["width"]) // 16 * 16)),
                      "height": max(256, min(2048, int(j["height"]) // 16 * 16)),
                      "seed": int(j.get("seed", 0)) % (2 ** 31)})
    payload = base64.b64encode(json.dumps(clean).encode()).decode()
    assert re.fullmatch(r"[A-Za-z0-9+/=]*", payload)
    return KERNEL_TEMPLATE.replace("@@JOBS_B64@@", payload)


def _push(src: str, client: httpx.Client) -> None:
    user = _creds()[0]
    body = {"slug": f"{user}/{KERNEL_SLUG}", "newTitle": KERNEL_SLUG, "text": src, "language": "python",
            "kernelType": "script", "isPrivate": True, "enableGpu": True, "enableInternet": True,
            "datasetDataSources": [], "competitionDataSources": [], "kernelDataSources": [], "modelDataSources": [],
            "categoryIds": [], "machineShape": "NvidiaTeslaT4"}
    r = client.post(f"{API}/kernels/push", json=body, headers=_headers(), timeout=60)
    data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    err = data.get("error") or (None if r.status_code < 400 else f"HTTP {r.status_code}")
    if err:
        if "quota" in str(err).lower():
            _pause(_next_quota_reset(), str(err))
        raise PainterUnavailable(f"Kaggle refused the job: {str(err)[:200]}")


def _status(client: httpx.Client) -> str:
    user = _creds()[0]
    r = client.get(f"{API}/kernels/status", params={"userName": user, "kernelSlug": KERNEL_SLUG}, headers=_headers(),
                   timeout=30)
    if r.status_code >= 400:
        return "unknown"
    return str(r.json().get("status") or "unknown").lower()


def _outputs(client: httpx.Client) -> tuple[dict[str, bytes], dict]:
    user = _creds()[0]
    r = client.get(f"{API}/kernels/output", params={"userName": user, "kernelSlug": KERNEL_SLUG}, headers=_headers(),
                   timeout=60)
    r.raise_for_status()
    files, meta = {}, {}
    for f in r.json().get("files") or []:
        name, url = str(f.get("fileName", "")), str(f.get("url", ""))
        if not url.startswith("https://"):
            continue
        if re.fullmatch(r"img\d{2}\.png", name):
            files[name] = client.get(url, timeout=120, follow_redirects=True).content
        elif name == "result.json":
            try:
                meta = json.loads(client.get(url, timeout=60, follow_redirects=True).content)
            except ValueError:
                meta = {}
    return files, meta


def paint(jobs: list[dict]) -> dict:
    """Run one batch on Kaggle. Returns {images: [{png, seconds}], model, gpu, wall_s} in job order; a missing picture
    is None (the caller falls back for that place)."""
    if not available():
        raise PainterUnavailable("Kaggle painter is paused (weekly GPU quota) or not set up.")
    t0 = time.time()
    with httpx.Client() as c:
        _push(build_source(jobs), c)
        time.sleep(POLL_S)
        st = "queued"
        while time.time() - t0 < MAX_WAIT_S:
            st = _status(c)
            if st in ("complete", "error", "cancelacknowledged", "cancelrequested"):
                break
            time.sleep(POLL_S)
        if st != "complete":
            raise PainterUnavailable(f"Kaggle job ended as '{st}' after {time.time() - t0:.0f} s.")
        files, meta = _outputs(c)
    images = []
    for i in range(min(len(jobs), MAX_JOBS)):
        b = files.get(f"img{i:02d}.png")
        ok = False
        if b:
            try:
                Image.open(io.BytesIO(b)).verify()
                ok = True
            except Exception:  # noqa: BLE001 - not a picture: ignore it
                ok = False
        images.append({"png": b, "seconds": (meta.get("seconds") or {}).get(f"img{i:02d}")} if ok else None)
    return {"images": images, "model": MODEL_ID, "gpu": "Kaggle T4", "wall_s": round(time.time() - t0, 1),
            "load_s": meta.get("load_s")}
