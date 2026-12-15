"""Painted shots and their fallback chain.

Order for each painted shot (all free):
  1. Kaggle SDXL-Lightning, all of a film's shots in one batch;
  2. a second Kaggle batch for the shots that failed the vision check (new seed);
  3. Cloudflare FLUX schnell for what is still missing (within its daily cap);
  4. another passing picture of the same film whose subject is close (reuse), only for place shots;
  5. the code-drawn fallback card (the beat's words), which always renders.
Every picture is checked by vision.judge_painting before it is used. Modal is never called here.
"""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

from PIL import Image

from ..core.logging_setup import get_logger
from . import vision
from .shots import Shot

log = get_logger("stickframe.film.paint")

LEAD = "flat 2D illustration, animated film still, clean shapes, soft gradients, thin outlines, no people"
STYLE = "cinematic composition, gentle film grain, high detail, no text"
FRAMING = {
    "place_wide": "wide establishing view of",
    "detail_insert": "close-up still life of",
    "pov": "first-person view of",
    "metaphor": "symbolic illustration of",
}
LIGHT = {"night": "at night, deep blue shadows, one warm lamp, glow of a screen", "dusk": "at dusk, warm low light",
         "dawn": "at dawn, pale light", "day": "in soft daylight"}


def prompt_for(shot: Shot, place: str, time_of_day: str, palette_words: str) -> str:
    """SDXL reads the first 77 tokens: framing and subject first, then place and light, then the look."""
    lead = FRAMING.get(shot.type, "")
    subj = shot.subject
    parts = [LEAD, f"{lead} {subj}".strip()]
    if place and place.lower() not in subj.lower() and shot.type != "metaphor":
        parts.append(f"in {place}")
    parts += [LIGHT.get(time_of_day, LIGHT["night"]), palette_words, STYLE]
    return ", ".join(p for p in parts if p)


def _key(prompt: str, seed: int, w: int, h: int) -> str:
    return hashlib.sha256(f"{prompt}|{seed}|{w}x{h}".encode()).hexdigest()[:20]


class Painter:
    """Paints a film's shots into `cache_dir` and records where each picture came from."""

    def __init__(self, cache_dir: Path, w: int, h: int, seed_base: int, use_kaggle: bool = True,
                 use_cloudflare: bool = True, check=vision.judge_painting, log_fn=None):
        self.dir = Path(cache_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.w, self.h = w, h
        self.seed_base = seed_base
        self.use_kaggle, self.use_cloudflare = use_kaggle, use_cloudflare
        self.check = check
        self.log = log_fn or (lambda m: log.info(m))
        self.stats = {"kaggle_batches": 0, "kaggle_pictures": 0, "kaggle_wall_s": 0.0, "cloudflare_pictures": 0,
                      "rejected": 0, "reused": 0, "fallback_cards": 0, "vision_calls": 0}

    # ------------------------------------------------------------------ cache
    def _path(self, key: str) -> Path:
        return self.dir / f"{key}.png"

    def _meta(self, key: str) -> dict:
        p = self.dir / f"{key}.json"
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _store(self, key: str, img: Image.Image, meta: dict) -> Path:
        p = self._path(key)
        img.save(p)
        (self.dir / f"{key}.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        return p

    # ------------------------------------------------------------------ main
    def paint(self, shots: list[Shot], place: str, time_of_day: str, palette_words: str) -> None:
        todo = [s for s in shots if s.kind == "paint"]
        jobs = {s.id: {"prompt": prompt_for(s, place, time_of_day, palette_words), "attempt": 0} for s in todo}
        # cached and already checked
        for s in todo:
            j = jobs[s.id]
            key = _key(j["prompt"], self.seed_base + int(s.id[-2:]), self.w, self.h)
            if self._path(key).exists() and self._meta(key).get("check", {}).get("ok"):
                self._accept(s, self._path(key), self._meta(key))
        for attempt in (0, 1):
            left = [s for s in todo if not s.picture]
            if not left or not self.use_kaggle:
                break
            self._kaggle(left, jobs, attempt)
        left = [s for s in todo if not s.picture]
        if left and self.use_cloudflare:
            self._cloudflare(left, jobs)
        left = [s for s in todo if not s.picture]
        for s in left:
            self._reuse_or_card(s, todo)

    def _accept(self, s: Shot, path: Path, meta: dict) -> None:
        s.picture = str(path)
        s.source = meta.get("painter", "painted")
        s.checks["painting"] = meta.get("check", {})

    def _judge(self, s: Shot, img: Image.Image) -> dict:
        self.stats["vision_calls"] += 1
        try:
            r = self.check(img, s.subject)
        except Exception as e:  # noqa: BLE001 - a broken check is not a pass
            r = {"ok": False, "unchecked": True, "why": [f"check failed: {type(e).__name__}"], "answers": []}
        if not r.get("ok"):
            self.stats["rejected"] += 1
        return r

    def _kaggle(self, left: list[Shot], jobs: dict, attempt: int) -> None:
        from ..painting import kaggle_painter as kp
        if not kp.configured() or not kp.available():
            self.log("Kaggle painter not available; skipping it")
            self.use_kaggle = False
            return
        batch = left[: kp.MAX_JOBS]
        seeds = [self.seed_base + int(s.id[-2:]) + 1000 * attempt for s in batch]
        req = [{"prompt": jobs[s.id]["prompt"], "width": self.w, "height": self.h, "seed": sd, "raw": True}
               for s, sd in zip(batch, seeds)]
        self.log(f"Kaggle: painting {len(req)} shot(s), attempt {attempt + 1}")
        try:
            res = kp.paint(req)
        except Exception as e:  # noqa: BLE001 - unavailable, quota, timeout: the next painter
            self.log(f"Kaggle failed: {type(e).__name__}: {str(e)[:200]}")
            self.use_kaggle = False
            return
        self.stats["kaggle_batches"] += 1
        self.stats["kaggle_wall_s"] += float(res.get("wall_s") or 0)
        for s, sd, item in zip(batch, seeds, res["images"]):
            if not item or not item.get("png"):
                continue
            self.stats["kaggle_pictures"] += 1
            img = Image.open(io.BytesIO(item["png"])).convert("RGB")
            chk = self._judge(s, img)
            key = _key(jobs[s.id]["prompt"], sd, self.w, self.h)
            meta = {"painter": "kaggle-sdxl-lightning", "prompt": jobs[s.id]["prompt"], "seed": sd, "check": chk,
                    "shot": s.id}
            p = self._store(key, img, meta)
            s.checks.setdefault("rejected", [])
            if chk.get("ok"):
                self._accept(s, p, meta)
            else:
                s.checks["rejected"].append({"painter": "kaggle", "why": chk.get("why"), "file": p.name})

    def _cloudflare(self, left: list[Shot], jobs: dict) -> None:
        from ..painting import cloudflare_painter as cf
        if not cf.configured():
            return
        for s in left:
            try:
                img, _ = cf.paint(jobs[s.id]["prompt"])
            except Exception as e:  # noqa: BLE001 - daily cap or error: stop asking
                self.log(f"Cloudflare stopped: {type(e).__name__}")
                return
            self.stats["cloudflare_pictures"] += 1
            img = _cover(img, self.w, self.h)
            chk = self._judge(s, img)
            key = _key(jobs[s.id]["prompt"], -1, self.w, self.h) + "_cf"
            meta = {"painter": "cloudflare-flux-schnell", "prompt": jobs[s.id]["prompt"], "check": chk, "shot": s.id}
            p = self._store(key, img, meta)
            if chk.get("ok"):
                self._accept(s, p, meta)
            else:
                s.checks.setdefault("rejected", []).append({"painter": "cloudflare", "why": chk.get("why"), "file": p.name})

    def _reuse_or_card(self, s: Shot, todo: list[Shot]) -> None:
        if s.type in ("place_wide", "pov"):
            donor = next((o for o in todo if o.picture and o.type == "place_wide" and o is not s), None)
            if donor:
                s.picture, s.source = donor.picture, f"fallback:reused {donor.id}"
                s.checks["painting"] = donor.checks.get("painting", {})
                self.stats["reused"] += 1
                return
        s.source = "fallback:card (no passing picture)"
        self.stats["fallback_cards"] += 1


def _cover(img: Image.Image, w: int, h: int) -> Image.Image:
    s = max(w / img.width, h / img.height)
    im = img.resize((max(w, int(img.width * s + 0.5)), max(h, int(img.height * s + 0.5))), Image.LANCZOS)
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))
