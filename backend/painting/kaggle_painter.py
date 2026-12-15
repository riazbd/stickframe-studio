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
QUEUE_LIMIT_S = 20 * 60  # still waiting for a GPU after this long: give the batch to the next painter. 2026-12-13:
                         # a batch given up after 10 minutes got its GPU soon after and finished unused, while
                         # the paid-credit painter redrew all of it; the agency runs unattended, so waiting is free
LOCK_PATH = "/tmp/stickframe-kaggle.lock"  # one batch at a time: every batch reuses the same private notebook

# Filled in by the model choice (see docs/AGENCY_PLAN.md decisions log). The script reads JOBS (base64 JSON) and writes
# /kaggle/working/<name>.png for each job, plus /kaggle/working/result.json with timings.
# Model choice (2026-12-12, after the probe: 2x Tesla T4 15 GB, 31 GB RAM, torch 2.11, diffusers 0.42): SDXL base 1.0
# (CreativeML Open RAIL++-M, ungated) with ByteDance's SDXL-Lightning 8-step UNet (same licence) and the fp16-safe SDXL
# VAE (MIT). Qwen-Image-2.1, which Modal runs, needs bf16 and ~30 GB, which a T4 cannot do at a useful speed.
# One pipeline per GPU, half the jobs each; pictures are made near one megapixel at the asked shape, then resized.
MODEL_ID = "stabilityai/stable-diffusion-xl-base-1.0 + ByteDance/SDXL-Lightning (8-step UNet)"
KERNEL_TEMPLATE = r'''
import base64, json, math, os, threading, time, traceback
t_start = time.time()
JOBS = json.loads(base64.b64decode("@@JOBS_B64@@").decode())
out = {"seconds": {}, "errors": {}, "model": "sdxl-base-1.0+lightning-8step"}
try:
    import torch
    from diffusers import AutoencoderKL, EulerDiscreteScheduler, StableDiffusionXLPipeline, UNet2DConditionModel
    from huggingface_hub import hf_hub_download
    from safetensors.torch import load_file
    from PIL import Image
    n_gpu = max(1, torch.cuda.device_count())
    BASE = "stabilityai/stable-diffusion-xl-base-1.0"
    # The full Lightning UNet (not the LoRA): no PEFT needed, and it is the better of ByteDance's two releases.
    unet_sd = load_file(hf_hub_download("ByteDance/SDXL-Lightning", "sdxl_lightning_8step_unet.safetensors"))
    unet_cfg = UNet2DConditionModel.load_config(BASE, subfolder="unet")
    pipes = []
    for g in range(n_gpu):
        unet = UNet2DConditionModel.from_config(unet_cfg)
        unet.load_state_dict(unet_sd)
        unet = unet.to(torch.float16)
        vae = AutoencoderKL.from_pretrained("madebyollin/sdxl-vae-fp16-fix", torch_dtype=torch.float16)
        p = StableDiffusionXLPipeline.from_pretrained(BASE, unet=unet, vae=vae, torch_dtype=torch.float16,
                                                      variant="fp16", use_safetensors=True)
        p.scheduler = EulerDiscreteScheduler.from_config(p.scheduler.config, timestep_spacing="trailing")
        p.set_progress_bar_config(disable=True)
        pipes.append(p.to(f"cuda:{g}"))
    del unet_sd
    out["load_s"] = round(time.time() - t_start, 1)

    def size_for(w, h):
        # Cabin Short 2026-12-12: at 768x1344 SDXL stacked a tall room into three rooms one above the other.
        # A tall picture is painted at the 832x1216 bucket and its sides are trimmed to the frame's shape.
        ar = max(w / h, 0.68)
        gw = int(round(math.sqrt(1024 * 1024 * ar) / 64) * 64)
        gh = int(round(math.sqrt(1024 * 1024 / ar) / 64) * 64)
        return max(512, min(1536, gw)), max(512, min(1536, gh))

    def work(g):
        p = pipes[g]
        for i, j in enumerate(JOBS):
            if i % n_gpu != g:
                continue
            t0 = time.time()
            try:
                gw, gh = size_for(j["width"], j["height"])
                gen = torch.Generator(f"cuda:{g}").manual_seed(int(j["seed"]))
                img = p(prompt=j["prompt"], width=gw, height=gh, num_inference_steps=8, guidance_scale=0.0,
                        generator=gen).images[0]
                want = j["width"] / j["height"]
                if gw / gh > want + 0.01:  # trim the sides to the frame's shape
                    cw = int(round(gh * want))
                    img = img.crop(((gw - cw) // 2, 0, (gw - cw) // 2 + cw, gh))
                if img.size != (j["width"], j["height"]):
                    img = img.resize((j["width"], j["height"]), Image.LANCZOS)
                img.save(f"/kaggle/working/{j['name']}.png")
                out["seconds"][j["name"]] = round(time.time() - t0, 2)
            except Exception as e:
                out["errors"][j["name"]] = str(e)[:300]

    ths = [threading.Thread(target=work, args=(g,)) for g in range(n_gpu)]
    for th in ths:
        th.start()
    for th in ths:
        th.join()
except Exception:
    out["fatal"] = traceback.format_exc()[-2000:]
out["wall_s"] = round(time.time() - t_start, 1)
json.dump(out, open("/kaggle/working/result.json", "w"))
print(json.dumps(out)[:3000])
'''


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


NO_GPU_PAUSE_H = 1.0       # a run sat in Kaggle's queue past QUEUE_LIMIT_S
SLOTS_BUSY_PAUSE_H = 0.25   # "Maximum batch GPU session count of 2 reached"


def _pause(hours: float, why: str, kind: str = "busy") -> None:
    st = _state()
    st["paused_until"] = time.time() + hours * 3600
    st["why"] = why[:200]
    st["kind"] = kind
    set_setting("kaggle_painter", st)


def quota_paused_until() -> float:
    """Only a spent weekly GPU quota stops the voice; a painter's own pause (no GPU, places full) does not."""
    st = _state()
    return float(st.get("paused_until", 0.0)) if st.get("kind") == "quota" else 0.0


# ---------------------------------------------------------------- our own runs on Kaggle
# 2026-12-14: Kaggle lets the account hold two GPU runs at once, queued ones included, and its API gives no way to
# cancel a run (the stop call needs a session id that no answer carries). Runs given up on in Kaggle's queue were
# left there, a new one was pushed beside them, and two forgotten runs then held both places for hours, so the voice
# was turned away all morning. So every push is written down here, with a key for what it was asked to do, until
# Kaggle reports it ended: a kernel never pushes while its own run is still queued or running (it waits for that run,
# and takes its output when the run was asked for the same work), and the painter only uses Kaggle when no run of
# ours is there at all, which always leaves one place for the voice.
RUNS_KEY = "kaggle_runs"
RUNS_LOCK = "/tmp/stickframe-kaggle-runs.lock"
RUN_FORGET_S = 24 * 3600   # Kaggle never keeps a run queued this long; an older note is stale
ENDED = ("complete", "error", "cancelacknowledged", "cancelrequested")
# 2026-12-14: a painter run pushed at 13:40 never left Kaggle's queue, while a voice run pushed at 14:14 started at
# once and finished in 6 minutes; a voice run pushed at 15:49 then never started either. Kaggle's API says nothing
# about why (the status is empty while a run waits). A run still waiting this long is stuck, not waiting its turn.
STUCK_S = 40 * 60
STUCK_KEY = "kaggle_stuck"
CLEAR_STUCK_KEY = "kaggle_clear_stuck"   # delete and remake our own kernel to drop its stuck run
# owner 2026-12-14 23:40 Dhaka, asked whether the system may delete and remake our Kaggle scripts when a run gets
# stuck: "Yes, clear stuck runs". On unless the setting is turned off.
CLEAR_STUCK_DEFAULT = True


def _edit_runs(fn) -> dict:
    import fcntl
    with open(RUNS_LOCK, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        runs = dict(get_setting(RUNS_KEY, {}) or {})
        fn(runs)
        set_setting(RUNS_KEY, runs)
        return runs


def work_key(src: str) -> str:
    import hashlib
    return hashlib.sha1(src.encode()).hexdigest()[:16]


def record_push(slug: str, key: str) -> None:
    _edit_runs(lambda runs: runs.__setitem__(slug, {"t": time.time(), "key": key}))


def forget_run(slug: str) -> None:
    _edit_runs(lambda runs: runs.pop(slug, None))


# Our kernels. Each has run before, so Kaggle always reports its last run; a missing status means one is queued.
# They are asked even without a note: a run pushed just before a server restart is still ours and still holds a place.
OUR_SLUGS = ("stickframe-painter", "stickframe-voice")


def own_run(client: httpx.Client, slug: str) -> dict | None:
    """Our last run of this kernel while Kaggle still has it queued or running: {t, key, status}; else None.
    A run with no note (pushed before a restart) comes back with key None, so it is waited for, never taken over."""
    note = (get_setting(RUNS_KEY, {}) or {}).get(slug)
    if note and time.time() - float(note.get("t", 0)) > RUN_FORGET_S:
        forget_run(slug)
        note = None
    if not note and slug not in OUR_SLUGS:
        return None
    st = _status(client, slug)
    if st in ENDED or st == "missing":
        if note:
            forget_run(slug)
        _mark_stuck(slug, None)
        return None
    if note and st == "queued" and time.time() - float(note.get("t", 0)) > STUCK_S:
        if clear_stuck(client, slug):
            return None
        _mark_stuck(slug, float(note.get("t", 0)))
        st = "stuck"
    return {"t": None, "key": None, **(note or {}), "status": st}   # "unknown" (no answer) counts as still there


def _mark_stuck(slug: str, since: float | None) -> None:
    """Which of our runs are stuck in Kaggle's queue, and since when: read by the voice check and the daily report."""
    cur = dict(get_setting(STUCK_KEY, {}) or {})
    if since is None:
        if cur.pop(slug, None) is not None:
            set_setting(STUCK_KEY, cur)
        return
    if (cur.get(slug) or {}).get("since") != since:
        log.warning("our %s run has waited in Kaggle's queue since %s: stuck", slug,
                    time.strftime("%H:%M UTC", time.gmtime(since)))
        cur[slug] = {"since": since}
        set_setting(STUCK_KEY, cur)


def stuck_runs() -> dict[str, float]:
    return {k: float(v.get("since", 0)) for k, v in (get_setting(STUCK_KEY, {}) or {}).items()}


def clear_stuck(client: httpx.Client, slug: str) -> bool:
    """Kaggle's API can't stop a queued run (its stop call needs a session id no answer carries), but a run goes
    with its kernel. With the owner's yes, our own kernel whose run is stuck is deleted; the next push makes it
    again (its old versions go with it). Only our own kernels, and only a run that never started."""
    if slug not in OUR_SLUGS or not get_setting(CLEAR_STUCK_KEY, CLEAR_STUCK_DEFAULT):
        return False
    code, data = _call(client, "DeleteKernel", {"userName": _creds()[0], "kernelSlug": slug})
    if code >= 400 or data.get("errorMessage") or data.get("error"):
        log.warning("could not delete the %s kernel to drop its stuck run: HTTP %s %s", slug, code, str(data)[:200])
        return False
    forget_run(slug)
    _mark_stuck(slug, None)
    cleared = dict(get_setting(CLEARED_KEY, {}) or {})
    cleared[slug] = time.time()
    set_setting(CLEARED_KEY, cleared)
    log.warning("deleted our %s kernel to drop its run stuck in Kaggle's queue; the next push makes it again", slug)
    return True


CLEARED_KEY = "kaggle_cleared"
JAMMED_S = 90 * 60


def jammed(slug: str) -> float | None:
    """When our run of this kernel was last cleared as stuck, if that was in the last JAMMED_S: Kaggle is starting
    none of our runs, so a new video is not sent there to wait (2026-12-14: none started from 18:40 to past 20:30)."""
    t = float((get_setting(CLEARED_KEY, {}) or {}).get(slug) or 0)
    return t if time.time() - t < JAMMED_S else None


def active_runs(client: httpx.Client) -> dict[str, str]:
    out = {}
    for slug in dict.fromkeys([*OUR_SLUGS, *(get_setting(RUNS_KEY, {}) or {}).keys()]):
        r = own_run(client, slug)
        if r:
            out[slug] = r["status"]
    return out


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


# The look, in few enough words to sit at the very front of the 77 tokens SDXL reads.
SDXL_LEAD = "single flat 2D cartoon background art, one continuous view, thin outlines, flat colours"
SDXL_STYLE = ("flat 2D animated series background, flat colours, soft gradients, thin coloured outlines, "
              "eye-level wide shot, empty scene")


def condense(prompt: str) -> str:
    """SDXL reads only the first 77 tokens of a prompt, so the long paint-kit prompt is reordered: the place and the
    light first, then the mood, then a short version of the style lock."""
    p = str(prompt)
    m = re.search(r"Scene:\s*(.+?)\.(?:\s|$)", p)
    scene = m.group(1).strip() if m else p[:300]
    # Frames 2026-12-12 (Ohio highway Short): the kit's "paint exactly what these words name ... otherwise furnish
    # it like ..." pushed the style words past token 77, so Kaggle painted photographs and oil paintings. The
    # place keeps its own words and the stock look in short, and the style comes first.
    own = re.match(r"(.+?): paint exactly what these words name.*?otherwise furnish it like (.+)$", scene)
    if own:
        scene = f"{own.group(1).strip()}, {own.group(2).strip()}"
    mood = re.search(r"Mood:\s*([^.]+)\.", p)
    bits = [SDXL_LEAD, scene]
    low = scene.lower()
    # Frames 2026-12-12: the cast stood on a painted sofa in the middle of the room. The people are drawn on the
    # floor in the lower middle, so the painter is told, early enough to be read, to keep that floor clear.
    place = re.split(r",\s*(?:in clear daylight|at dusk|at night)", low)[0]
    place = re.sub(r"\(.*?\)", "", place) if "(an indoor place" not in place else place
    if re.search(r"\b(indoor|room|kitchen|office|classroom|hallway|corridor|lab|shop|store|basement|elevator|theater|"
                 r"cinema|gym|hospital|cafe|restaurant|library|museum|lobby|bedroom|stairwell|bathroom)\b", place):
        bits.append("furniture against the walls, bare open floor in front")
    elif re.search(r"\b(street|road|parking|car park|highway|kerb|curb|sidewalk|pavement|alley|garage)\b", place):
        # 2026-12-13 parking meter Short: cars parked along the bottom edge, so the person stood over them
        bits.append("empty pavement in front")
    else:
        bits.append("open clear ground in front")
    # SDXL warms every room to sunset unless the light is named plainly.
    if re.search(r"\b(?:at night|night ?time|midnight)\b", low):
        bits[1] = scene.replace("legible cool night colours with a few warm practical lights, never crushed black",
                                "a few warm lamps")
        bits.append("deep blue night palette, dark night sky in any window")
    elif re.search(r"\b(?:dusk|sunset)\b", low):
        bits.append("golden low sun, long shadows")
    elif re.search(r"\bdawn\b", low):
        bits.append("pale dawn light")
    # A long stock room still leaves room for the light: only the place words before the time of day are cut.
    t = re.search(r",\s*(?:in clear daylight|at dusk|at night|at dawn|at sunset)", bits[1])
    head, tail = (bits[1][:t.start()], bits[1][t.start():]) if t else (bits[1], "")
    if len(head.split()) > 24:
        cut = " ".join(head.split()[:22])
        bits[1] = (cut.rsplit(",", 1)[0] if "," in cut else cut) + tail
    if mood:
        bits.append(mood.group(1).strip() + " mood")
    bits.append(SDXL_STYLE)
    return ", ".join(bits)[:1200]


def build_source(jobs: list[dict]) -> str:
    clean = []
    for i, j in enumerate(jobs[:MAX_JOBS]):
        # raw: a film shot's prompt (backend/film/paint.py) is already short and ordered for SDXL's 77 tokens
        clean.append({"name": f"img{i:02d}", "prompt": str(j["prompt"])[:1200] if j.get("raw") else condense(j["prompt"]),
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


def _push(src: str, client: httpx.Client, slug: str = KERNEL_SLUG) -> None:
    # 2026-12-13: from 01:18 UTC every run that asked for machineShape "NvidiaTeslaT4" (one T4) sat queued for ever,
    # while the same run with no machineShape started at once on Kaggle's default GPU (2x T4). Ask for a GPU only.
    user = _creds()[0]
    body = {"slug": f"{user}/{slug}", "newTitle": slug, "text": src, "language": "python",
            "kernelType": "script", "isPrivate": True, "enableGpu": True, "enableTpu": False, "enableInternet": True,
            "datasetDataSources": [], "competitionDataSources": [], "kernelDataSources": [], "modelDataSources": [],
            "categoryIds": [], "kernelExecutionType": "SAVE_AND_RUN_ALL",
            "sessionTimeoutSeconds": int(MAX_WAIT_S)}
    code, data = _call(client, "SaveKernel", body)
    err = (data.get("error") or {}) if isinstance(data.get("error"), dict) else data.get("error")
    if isinstance(err, dict):
        err = err.get("message") or str(err)
    if not err and code >= 400:
        err = f"HTTP {code}"
    if not err:
        record_push(slug, work_key(src))
        return
    if err:
        if "quota" in str(err).lower():
            _pause(_next_quota_reset(), str(err), "quota")
        elif "session count" in str(err).lower():
            # earlier runs still hold Kaggle's two GPU places; they finish within minutes, so look again soon
            _pause(SLOTS_BUSY_PAUSE_H, str(err))
        raise PainterUnavailable(f"Kaggle refused the job: {str(err)[:200]}")


def _norm_status(raw) -> str:
    """Kaggle's run state as one word: queued, running, complete, error, cancelrequested, cancelacknowledged.
    The API leaves the field out while the run is queued (its zero value)."""
    s = str(raw or "queued").lower().replace("kernelworkerstatus.", "")
    s = s.replace("kernel_worker_status_", "").replace("_", "")
    return s or "queued"


def _status(client: httpx.Client, slug: str = KERNEL_SLUG) -> str:
    user = _creds()[0]
    code, data = _call(client, "GetKernelSessionStatus", {"userName": user, "kernelSlug": slug}, 30)
    if code in (403, 404):
        # 2026-12-14: once our kernel is deleted (clear_stuck), Kaggle answers 403 "Permission 'kernels.get' was
        # denied" for it, not 404. Either way the kernel isn't there, so neither is any run of it.
        return "missing"
    if code >= 400:
        return "unknown"
    return _norm_status(data.get("status"))


def _outputs(client: httpx.Client, slug: str = KERNEL_SLUG) -> tuple[dict[str, bytes], dict]:
    user = _creds()[0]
    code, data = _call(client, "ListKernelSessionOutput", {"userName": user, "kernelSlug": slug, "pageSize": 100})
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
    import fcntl
    with open(LOCK_PATH, "w") as lock, httpx.Client() as c:
        fcntl.flock(lock, fcntl.LOCK_EX)
        t0 = time.time()
        src = build_source(jobs)
        mine = own_run(c, KERNEL_SLUG)
        if mine and mine.get("key") == work_key(src):
            log.info("kaggle painter takes over its own earlier run of the same batch (%s)", mine["status"])
        else:
            busy = active_runs(c)
            if busy:
                # one run of ours already holds a place: the other place stays free for the voice
                raise PainterUnavailable("Kaggle already has our " + ", ".join(f"{k} run {v}" for k, v in busy.items())
                                         + "; painting elsewhere so the voice keeps a GPU place.")
            _push(src, c)
            time.sleep(POLL_S)
        st, started = "queued", False
        while time.time() - t0 < MAX_WAIT_S:
            st = _status(c)
            if st in ENDED:
                forget_run(KERNEL_SLUG)
                break
            started = started or st == "running"
            if not started and time.time() - t0 > QUEUE_LIMIT_S:
                # the run stays written down: no painter pushes beside it, and the same batch asked again takes it
                # 2026-12-13: Kaggle queued every run from 01:18 on; each video then waited 20 minutes for nothing.
                # After a run that never started, skip Kaggle for a while and let the next painter work at once
                _pause(NO_GPU_PAUSE_H, f"Kaggle had no free GPU for {QUEUE_LIMIT_S // 60} minutes")
                raise PainterUnavailable(f"Kaggle had no free GPU for {QUEUE_LIMIT_S // 60} minutes.")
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
            "load_s": meta.get("load_s"), "errors": meta.get("errors") or {}, "fatal": meta.get("fatal")}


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
    """Run PROBE_TEMPLATE on Kaggle and return its report. Every call names the probe's own kernel: the helpers'
    default slug is the painter's, so a probe that relied on it would have pushed into the painter kernel."""
    if not _creds():
        raise PainterUnavailable("Kaggle is not connected.")
    t0 = time.time()
    with httpx.Client() as c:
        _push(PROBE_TEMPLATE, c, PROBE_SLUG)
        time.sleep(POLL_S)
        st = "queued"
        while time.time() - t0 < 30 * 60:
            st = _status(c, PROBE_SLUG)
            if st in ("complete", "error", "cancelacknowledged", "cancelrequested"):
                break
            time.sleep(POLL_S)
        files, meta = _outputs(c, PROBE_SLUG) if st in ("complete", "error") else ({}, {})
    return {"status": st, "wall_s": round(time.time() - t0, 1), "report": meta}


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["probe"]:
        try:
            print(json.dumps(probe(), indent=1)[:20000])
        except (PainterUnavailable, httpx.HTTPError) as e:
            print("probe failed:", str(e)[:300])
