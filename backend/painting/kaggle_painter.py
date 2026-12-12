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
API2 = "https://api.kaggle.com/v1"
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


def _call(client: httpx.Client, name: str, body: dict, timeout: float = 60) -> tuple[int, dict]:
    """One call to Kaggle's current API (the one the official `kaggle` client uses). The old www.kaggle.com/api/v1
    kernels/push only saves a version and never starts a run, so a job pushed there waits as "queued" for ever."""
    r = client.post(f"{API2}/kernels.KernelsApiService/{name}", json=body,
                    headers={**_headers(), "Content-Type": "application/json"}, timeout=timeout)
    try:
        data = r.json()
    except ValueError:
        data = {}
    return r.status_code, data if isinstance(data, dict) else {}


def _push(src: str, client: httpx.Client) -> None:
    user = _creds()[0]
    body = {"slug": f"{user}/{KERNEL_SLUG}", "newTitle": KERNEL_SLUG, "text": src, "language": "python",
            "kernelType": "script", "isPrivate": True, "enableGpu": True, "enableTpu": False, "enableInternet": True,
            "datasetDataSources": [], "competitionDataSources": [], "kernelDataSources": [], "modelDataSources": [],
            "categoryIds": [], "machineShape": "NvidiaTeslaT4", "kernelExecutionType": "SAVE_AND_RUN_ALL",
            "sessionTimeoutSeconds": int(MAX_WAIT_S)}
    code, data = _call(client, "SaveKernel", body)
    err = (data.get("error") or {}) if isinstance(data.get("error"), dict) else data.get("error")
    if isinstance(err, dict):
        err = err.get("message") or str(err)
    if not err and code >= 400:
        err = f"HTTP {code}"
    if err:
        if "quota" in str(err).lower():
            _pause(_next_quota_reset(), str(err))
        raise PainterUnavailable(f"Kaggle refused the job: {str(err)[:200]}")


def _norm_status(raw) -> str:
    """Kaggle's run state as one word: queued, running, complete, error, cancelrequested, cancelacknowledged.
    The API leaves the field out while the run is queued (its zero value)."""
    s = str(raw or "queued").lower().replace("kernelworkerstatus.", "")
    s = s.replace("kernel_worker_status_", "").replace("_", "")
    return s or "queued"


def _status(client: httpx.Client) -> str:
    user = _creds()[0]
    code, data = _call(client, "GetKernelSessionStatus", {"userName": user, "kernelSlug": KERNEL_SLUG}, 30)
    if code >= 400:
        return "unknown"
    return _norm_status(data.get("status"))


def _outputs(client: httpx.Client) -> tuple[dict[str, bytes], dict]:
    user = _creds()[0]
    code, data = _call(client, "ListKernelSessionOutput", {"userName": user, "kernelSlug": KERNEL_SLUG, "pageSize": 100})
    if code >= 400:
        raise httpx.HTTPError(f"Kaggle output list failed: HTTP {code}")
    files, meta = {}, {}
    for f in data.get("files") or []:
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
    if not meta and data.get("log"):
        meta = {"log_tail": str(data["log"])[-3000:]}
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


# ---------------------------------------------------------------- probe: what the Kaggle machine offers
# A short GPU job that reports the machine (GPUs, memory, disk, library versions) and the sizes of the candidate model
# files, so the painter script is built to fit. It paints nothing and reads no secrets.
PROBE_SLUG = "stickframe-probe"
PROBE_TEMPLATE = r'''
import json, os, shutil, subprocess, time
out = {"t0": time.time()}
def run(c):
    try:
        return subprocess.run(c, shell=True, capture_output=True, text=True, timeout=300).stdout[-3000:]
    except Exception as e:
        return "ERR " + str(e)[:200]
out["gpu"] = run("nvidia-smi --query-gpu=name,memory.total --format=csv,noheader")
out["disk"] = {p: [round(x / 2**30, 1) for x in shutil.disk_usage(p)] for p in ("/", "/kaggle/working", "/kaggle/tmp", "/tmp") if os.path.exists(p)}
out["ram_gb"] = round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1)
out["cpus"] = os.cpu_count()
out["py"] = run("python -V; pip list 2>/dev/null | grep -iE '^(torch|diffusers|transformers|accelerate|bitsandbytes|gguf|huggingface)' ")
try:
    import torch
    out["torch"] = [torch.__version__, torch.version.cuda, torch.cuda.device_count(), bool(torch.cuda.is_bf16_supported())]
except Exception as e:
    out["torch"] = "ERR " + str(e)[:200]
try:
    from huggingface_hub import HfApi
    api = HfApi()
    rep = {}
    for rid in ("Qwen/Qwen-Image-2.1", "lightx2v/Qwen-Image-2.1-Lightning-v2-RL", "Qwen/Qwen-Image",
                "stabilityai/stable-diffusion-xl-base-1.0", "black-forest-labs/FLUX.1-schnell"):
        try:
            mi = api.model_info(rid, files_metadata=True)
            files = {s.rfilename: round((s.size or 0) / 2**30, 2) for s in (mi.siblings or []) if (s.size or 0) > 2**28}
            rep[rid] = {"gated": getattr(mi, "gated", None), "license": (mi.card_data or {}).get("license") if mi.card_data else None, "big_files_gb": files}
        except Exception as e:
            rep[rid] = "ERR " + str(e)[:160]
    out["repos"] = rep
    found = {}
    for q in ("Qwen-Image-2.1 gguf", "Qwen-Image-2.1 nunchaku", "Qwen-Image-2.1 Lightning", "Qwen-Image-2.1 nf4", "Qwen-Image-2.1 fp8"):
        try:
            found[q] = [(m.id, getattr(m, "downloads", None)) for m in api.list_models(search=q, sort="downloads", limit=12)]
        except Exception as e:
            found[q] = "ERR " + str(e)[:160]
    out["search"] = found
except Exception as e:
    out["hf"] = "ERR " + str(e)[:200]
out["secs"] = round(time.time() - out["t0"], 1)
json.dump(out, open("/kaggle/working/result.json", "w"), indent=1)
print(json.dumps(out)[:5000])
'''


def probe() -> dict:
    """Run PROBE_TEMPLATE on Kaggle and return its report."""
    global KERNEL_SLUG
    if not _creds():
        raise PainterUnavailable("Kaggle is not connected.")
    saved = KERNEL_SLUG
    KERNEL_SLUG = PROBE_SLUG
    t0 = time.time()
    try:
        with httpx.Client() as c:
            _push(PROBE_TEMPLATE, c)
            time.sleep(POLL_S)
            st = "queued"
            while time.time() - t0 < 30 * 60:
                st = _status(c)
                if st in ("complete", "error", "cancelacknowledged", "cancelrequested"):
                    break
                time.sleep(POLL_S)
            files, meta = _outputs(c) if st in ("complete", "error") else ({}, {})
    finally:
        KERNEL_SLUG = saved
    return {"status": st, "wall_s": round(time.time() - t0, 1), "report": meta}


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["probe"]:
        try:
            print(json.dumps(probe(), indent=1)[:20000])
        except (PainterUnavailable, httpx.HTTPError) as e:
            print("probe failed:", str(e)[:300])
