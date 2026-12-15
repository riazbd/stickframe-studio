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
    if shot.type == "detail_insert":
        # SDXL draws the whole desk unless the object comes first (first pilot: 4 of 4 close-ups came back as wide desks)
        parts = [f"close-up of {subj}, the object fills the frame, shallow depth of field", LEAD]
    else:
        parts = [LEAD, f"{lead} {subj}".strip()]
    if place and place.lower() not in subj.lower() and shot.type != "metaphor":
        parts.append(f"in {place}")
    parts += [LIGHT.get(time_of_day, LIGHT["night"]), palette_words, STYLE]
    return ", ".join(p for p in parts if p)


def _key(prompt: str, seed: int, w: int, h: int) -> str:
    return hashlib.sha256(f"{prompt}|{seed}|{w}x{h}".encode()).hexdigest()[:20]


CANDIDATES = 2   # pictures per shot in each Kaggle run


class Painter:
    """Paints a film's shots into `cache_dir` and records where each picture came from."""

    def __init__(self, cache_dir: Path, w: int, h: int, seed_base: int, use_kaggle: bool = True,
                 use_cloudflare: bool = True, check=vision.judge_painting, log_fn=None, recheck: bool = True):
        self.dir = Path(cache_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.w, self.h = w, h
        self.seed_base = seed_base
        self.use_kaggle, self.use_cloudflare = use_kaggle, use_cloudflare
        self.check = check
        self.recheck = recheck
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
            n = self.seed_base + int(s.id[-2:])
            for key in [_key(j["prompt"], n + 1000 * k, self.w, self.h) for k in range(2 * CANDIDATES)] + \
                       [_key(j["prompt"], -1, self.w, self.h) + "_cf"]:
                if not self._path(key).exists():
                    continue
                meta = self._meta(key)
                chk = meta.get("check", {})
                stale = chk.get("v") != vision.JUDGE_VERSION and not chk.get("unchecked", False) and "answers" in chk
                if self.recheck and ((not chk.get("ok") and not meta.get("rechecked")) or (chk.get("ok") and stale)):
                    # judged again under the current rules (cheap), so a better check can rescue a good picture
                    img = Image.open(self._path(key)).convert("RGB")
                    meta["check"], meta["rechecked"] = self._judge(s, img), True
                    self._store(key, img, meta)
                if meta.get("check", {}).get("ok"):
                    self._accept(s, self._path(key), meta)
                    break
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
        """One Kaggle run paints CANDIDATES pictures per shot (the run's start-up is most of its time, the pictures are
        seconds each); the first candidate that passes the check is used, so later ones are not even judged."""
        from ..painting import kaggle_painter as kp
        if not kp.configured() or not kp.available():
            self.log("Kaggle painter not available; skipping it")
            self.use_kaggle = False
            return
        batch = left[: max(1, kp.MAX_JOBS // CANDIDATES)]
        slots = [(s, self.seed_base + int(s.id[-2:]) + 1000 * (attempt * CANDIDATES + c)) for s in batch for c in range(CANDIDATES)]
        req = [{"prompt": jobs[s.id]["prompt"], "width": self.w, "height": self.h, "seed": sd, "raw": True} for s, sd in slots]
        self.log(f"Kaggle: painting {len(req)} picture(s) for {len(batch)} shot(s), round {attempt + 1}")
        try:
            res = kp.paint(req)
        except Exception as e:  # noqa: BLE001 - unavailable, quota, timeout: the next painter
            self.log(f"Kaggle failed: {type(e).__name__}: {str(e)[:200]}")
            self.use_kaggle = False
            return
        self.stats["kaggle_batches"] += 1
        self.stats["kaggle_wall_s"] += float(res.get("wall_s") or 0)
        for (s, sd), item in zip(slots, res["images"]):
            if not item or not item.get("png"):
                continue
            self.stats["kaggle_pictures"] += 1
            img = Image.open(io.BytesIO(item["png"])).convert("RGB")
            key = _key(jobs[s.id]["prompt"], sd, self.w, self.h)
            meta = {"painter": "kaggle-sdxl-lightning", "prompt": jobs[s.id]["prompt"], "seed": sd, "shot": s.id, "check": {}}
            if s.picture:              # an earlier candidate passed: keep this one unjudged for later runs
                self._store(key, img, meta)
                continue
            meta["check"] = chk = self._judge(s, img)
            p = self._store(key, img, meta)
            if chk.get("ok"):
                self._accept(s, p, meta)
            else:
                s.checks.setdefault("rejected", []).append({"painter": "kaggle", "why": chk.get("why"), "file": p.name})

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
        """No passing picture of its own: cut the shot out of a painting of the same room that passed (the object found by
        a vision model, so the close-up shows what the words name), else show the beat's words (a text card)."""
        donors = sorted((o for o in todo if o.picture and not o.source.startswith("fallback")),
                        key=lambda o: (o.type != "place_wide", o.id))
        used = [tuple(o.checks.get("crop") or ()) for o in todo if o.picture]
        for donor in donors[:3]:
            img = Image.open(donor.picture).convert("RGB")
            box = None
            if s.type != "place_wide":
                self.stats["vision_calls"] += 1
                try:
                    box = vision.locate(img, s.subject)
                except Exception:  # noqa: BLE001
                    box = None
                if box is None:
                    continue
            crop = region(box, img.width, img.height, self.w / self.h)
            if crop in used:
                continue
            s.picture, s.source = donor.picture, f"fallback:crop of {donor.id}"
            s.checks["crop"] = list(crop)
            s.checks["painting"] = donor.checks.get("painting", {})
            self.stats["reused"] += 1
            return
        s.source = "fallback:card (no passing picture)"
        self.stats["fallback_cards"] += 1


def region(box, iw: int, ih: int, aspect: float, min_share: float = 0.5) -> tuple[float, float, float, float]:
    """A crop of the output's shape around box (shares of the picture), at least min_share of the picture's width so a
    768-pixel painting is never blown up more than about 2.6 times. box None: a different part of the room."""
    if box is None:
        x0, y0, x1, y1 = 0.0, 0.25, 0.62, 1.0
    else:
        x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2 * iw, (y0 + y1) / 2 * ih
    w = max((x1 - x0) * iw * 1.5, (y1 - y0) * ih * 1.5 * aspect, iw * min_share)
    w = min(w, iw, ih * aspect)
    h = w / aspect
    left = min(max(0.0, cx - w / 2), iw - w)
    top = min(max(0.0, cy - h / 2), ih - h)
    return (round(left / iw, 4), round(top / ih, 4), round((left + w) / iw, 4), round((top + h) / ih, 4))


def _cover(img: Image.Image, w: int, h: int) -> Image.Image:
    s = max(w / img.width, h / img.height)
    im = img.resize((max(w, int(img.width * s + 0.5)), max(h, int(img.height * s + 0.5))), Image.LANCZOS)
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))
