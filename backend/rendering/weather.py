"""Weather and light in the air: rain, storms with lightning, snow, fog, wind-blown leaves, sun glare with lens flare,
moonlight. Drawn over the finished frame (after the characters and the scene light), the way a real camera sees
weather between it and the actors.

Everything is deterministic for (scene, time): a particle's place is a function of its seed and t, so any frame can
be rendered on its own (scene checkpoints, previews) and the same frame always comes out the same.

Kinds:
    clear   nothing in the air (default indoors)
    sun     daylight glare from a sun just out of frame, soft rays, a few lens-flare ghosts
    moon    cool moonlight wash and a soft glow from the moon's side (night, outdoors)
    rain    falling streaks in three depths, splashes on the ground, a grey wet grade
    drizzle light rain
    storm   heavy slanted rain, darker grade, lightning flashes (with a bolt when the sky is in view)
    snow    flakes that drift and swirl, a cold bright grade
    fog     slow drifting banks of mist, thicker low down
    wind    leaves and dust blowing across, outdoors
Indoors only the light reaches the room: a storm's flashes through the windows, a rainy day's grey, fog as haze."""
from __future__ import annotations

import math
import re
import zlib

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

KINDS = ("clear", "sun", "moon", "rain", "drizzle", "storm", "snow", "fog", "wind")
WET = ("rain", "drizzle", "storm")


def _rng(*parts) -> np.random.Generator:
    return np.random.default_rng(zlib.crc32("|".join(str(p) for p in parts).encode()))


def lightning_times(key: str, duration: float) -> list[float]:
    """When the lightning strikes in a storm scene: shared with the sound plan so the thunder follows each flash."""
    r = _rng("bolt", key)
    out, t = [], 0.8 + r.random() * 1.6
    while t < duration - 0.4:
        out.append(round(t, 3))
        t += 3.5 + r.random() * 4.5
    return out


# the sound each weather adds under the place's own bed: (ambience, volume outdoors dB); indoors it is quieter
SOUND = {"rain": ("amb_rain", -27.0), "drizzle": ("amb_rain", -34.0), "storm": ("amb_storm", -24.0),
         "snow": ("amb_wind", -38.0), "wind": ("amb_wind", -29.0)}
INDOOR_DB = -9.0
THUNDER_DELAY = (0.5, 2.2)  # light arrives first: thunder follows each flash by a storm-distance delay


def thunder_cues(key: str, duration: float, outdoor: bool) -> list[dict]:
    r = _rng("thunderdelay", key)
    out = []
    for b in lightning_times(key, duration):
        at = b + THUNDER_DELAY[0] + r.random() * (THUNDER_DELAY[1] - THUNDER_DELAY[0])
        if at < duration:
            out.append({"sfx": "thunder", "at": round(at, 3), "volume_db": -13.0 if outdoor else -19.0,
                        "reason": "lightning", "event_id": f"thunder@{b}"})
    return out


def default_kind(spec: dict, outdoor: bool, key: str) -> str:
    """A scene that names no weather still gets the light of its hour outdoors: most sunny days glare, nights have
    moonlight, and some country places have a breeze carrying leaves."""
    if not outdoor:
        return "clear"
    tod = (spec or {}).get("time_of_day", "day")
    tpl = (spec or {}).get("template", "")
    if tpl == "space":
        return "clear"
    r = _rng("wx", key).random()
    if tod == "night":
        return "moon"
    if tpl in ("forest", "field") and r < 0.35:
        return "wind"
    return "sun" if r < 0.8 else "clear"


class Weather:
    """Per-scene weather layer. Build once per scene, call apply(img, t) for every frame."""

    def __init__(self, kind: str, tod: str, outdoor: bool, key: str, w: int, h: int, ground: float = 0.8,
                 bolt_key: str | None = None, open_sky: bool = False):
        self.kind = kind if kind in KINDS else "clear"
        self.tod = tod or "day"
        self.outdoor = outdoor
        self.key = key
        self.w, self.h = w, h
        self.k = h / 1080.0  # pixel scale against a 1080-high frame
        self.ground = ground
        self.open_sky = open_sky  # the sky is in the picture: a storm shows its lightning bolts, not only the flash
        r = _rng("wx", key, kind)
        self.r = r
        self.night = self.tod == "night"
        if self.kind in WET:
            n = {"drizzle": 220, "rain": 520, "storm": 900}[self.kind]
            self.drops = r.random((n, 3))  # u, v, depth
            self.slant = {"drizzle": 0.06, "rain": 0.12, "storm": 0.32}[self.kind] * (1 if r.random() < 0.5 else -1)
            self.splash = r.random((int(n * 0.12), 3))  # u, ground depth, phase
            self.bolts = lightning_times(bolt_key or key, 3600.0) if self.kind == "storm" else []
        if self.kind == "snow":
            self.flakes = r.random((420, 4))  # u, v, depth, phase
        if self.kind == "wind":
            self.leaves = r.random((46, 5))  # u, v, depth, phase, colour
            self.dust = r.random((160, 3))
        sl = getattr(self, "slant", 0.0)
        self.wind_dir = 1.0 if (self.kind == "wind" or sl >= 0) else -1.0  # leaves blow to +x; rain leans with its slant
        self._glow: Image.Image | None = None
        self._fog: Image.Image | None = None
        self._grade = self._make_grade()
        self._grade_lut = None
        if self._grade is not None:
            self._grade_lut = [min(255, int(v * g)) for g in self._grade for v in range(256)]

    # ------------------------------------------------------------------ static layers
    def _make_grade(self) -> np.ndarray | None:
        """Per-channel multiply for the whole frame: how the weather tints the light."""
        g = {
            "rain": (0.80, 0.84, 0.92), "drizzle": (0.88, 0.91, 0.96), "storm": (0.62, 0.66, 0.78),
            "snow": (0.98, 1.0, 1.06), "fog": (0.95, 0.97, 1.0), "moon": (0.92, 0.97, 1.10),
        }.get(self.kind)
        if g is None:
            return None
        if not self.outdoor:  # through windows: a softer version of the outside light
            g = tuple(1 - (1 - c) * 0.5 for c in g)
        return np.array(g, dtype=np.float32)

    def _sun_layer(self) -> np.ndarray:
        """Additive light (float RGB) for glare: the sun sits just outside a top corner."""
        w, h = self.w, self.h
        r = _rng("sun", self.key)
        left = r.random() < 0.5
        dusk = self.tod in ("dusk", "dawn", "evening", "sunset")
        sx = (-0.05 if left else 1.05) * w
        sy = (0.30 if dusk else -0.08) * h
        col = np.array((255, 170, 90) if dusk else (255, 236, 190), dtype=np.float32)
        sw, sh = max(8, w // 4), max(8, h // 4)
        yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
        px, py = xx * w / sw, yy * h / sh
        d = np.hypot(px - sx, py - sy) / max(w, h)
        glow = np.exp(-d * 4.2) * 0.55 + np.exp(-d * 14.0) * 0.5
        # rays: a few soft spokes from the sun
        ang = np.arctan2(py - sy, px - sx)
        spokes = 0.5 + 0.5 * np.cos(ang * (9 + int(r.random() * 5)) + r.random() * 6)
        glow = glow * (0.75 + 0.25 * spokes ** 3)
        layer = glow[..., None] * col[None, None, :] / 255.0
        img = Image.fromarray(np.clip(layer * 255, 0, 255).astype(np.uint8)).resize((w, h), Image.BILINEAR)
        out = np.asarray(img).astype(np.float32) / 255.0
        # lens-flare ghosts on the line from the sun through the frame's centre
        ghost = Image.new("RGB", (w, h), (0, 0, 0))
        dr = ImageDraw.Draw(ghost)
        cx, cy = w / 2, h / 2
        for i, (f, rad, c) in enumerate(((0.55, 0.020, (90, 120, 70)), (0.95, 0.045, (60, 70, 110)), (1.25, 0.012, (120, 90, 60)),
                                          (1.55, 0.070, (40, 60, 90)), (1.8, 0.03, (80, 60, 100)))):
            gx, gy = sx + (cx - sx) * f, sy + (cy - sy) * f
            rr = rad * h
            dr.ellipse((gx - rr, gy - rr, gx + rr, gy + rr), fill=c)
        ghost = ghost.filter(ImageFilter.GaussianBlur(max(1.0, 3 * self.k)))
        # faint: at full strength the ghosts read as floating orbs over faces and knees (Swing Set Short 2026-12-13)
        out += np.asarray(ghost).astype(np.float32) / 255.0 * (0.22 if not dusk else 0.3)
        return out * (0.95 if dusk else 0.8)

    def _moon_layer(self) -> np.ndarray:
        w, h = self.w, self.h
        r = _rng("moon", self.key)
        mx, my = (0.15 + 0.7 * r.random()) * w, 0.12 * h
        sw, sh = max(8, w // 4), max(8, h // 4)
        yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
        d = np.hypot(xx * w / sw - mx, yy * h / sh - my) / max(w, h)
        glow = np.exp(-d * 5.0) * 0.16
        col = np.array((150, 180, 255), dtype=np.float32) / 255.0
        img = Image.fromarray(np.clip(glow[..., None] * col * 255, 0, 255).astype(np.uint8)).resize((w, h), Image.BILINEAR)
        return np.asarray(img).astype(np.float32) / 255.0

    def _fog_layer(self) -> np.ndarray:
        """A tileable mist alpha wider than the frame, scrolled sideways over time."""
        r = _rng("fog", self.key)
        w2, h = int(self.w * 1.6), self.h
        small = r.random((10, 16)).astype(np.float32)
        a = np.asarray(Image.fromarray((small * 255).astype(np.uint8)).resize((w2 // 8, h // 8), Image.BICUBIC)).astype(np.float32) / 255
        fine = r.random((20, 32)).astype(np.float32)
        b = np.asarray(Image.fromarray((fine * 255).astype(np.uint8)).resize((w2 // 8, h // 8), Image.BICUBIC)).astype(np.float32) / 255
        m = np.clip(a * 0.7 + b * 0.3, 0, 1)
        y = np.linspace(0, 1, h // 8)[:, None]
        band = np.exp(-((y - 0.72) / 0.32) ** 2) * 0.9 + 0.18
        m = np.clip((m - 0.25) * 1.6, 0, 1) * band
        big = Image.fromarray((np.clip(m, 0, 1) * 255).astype(np.uint8)).resize((w2, h), Image.BILINEAR)
        return np.asarray(big.filter(ImageFilter.GaussianBlur(6 * self.k))).astype(np.float32) / 255

    # ------------------------------------------------------------------ per frame
    def flash(self, t: float) -> float:
        """Lightning brightness 0..1 at t: a bright strike and a weaker after-flash."""
        f = 0.0
        for b in self.bolts:
            dt = t - b
            if dt < -0.01:
                break
            if dt > 0.6:
                continue
            f = max(f, math.exp(-max(0.0, dt) / 0.05) if dt < 0.1 else 0.0, 0.7 * math.exp(-max(0.0, dt - 0.16) / 0.08) if dt >= 0.14 else 0.0)
        return f

    def apply(self, img: Image.Image, t: float) -> Image.Image:
        if self.kind == "clear":
            return img
        if self.kind in ("wind",) and not self.outdoor:
            return img
        out = img.convert("RGB")
        if self._grade is not None:
            if self.kind in WET or self.kind == "snow":
                sat = 0.78 if self.kind == "storm" else 0.88
                out = ImageEnhance.Color(out).enhance(sat if self.outdoor else (1 + sat) / 2)
            out = out.point(self._grade_lut)
        if self.kind in ("sun", "moon") and self.outdoor:
            if self._glow is None:
                g = self._sun_layer() if self.kind == "sun" else self._moon_layer()
                self._glow = Image.fromarray(np.clip(g * 255, 0, 255).astype(np.uint8))
            out = ImageChops.screen(out, self._glow)
        elif self.kind == "fog":
            if self._fog is None:
                self._fog = Image.fromarray((self._fog_layer() * (0.75 if self.outdoor else 0.35) * 255).astype(np.uint8))
                self._fog_col = Image.new("RGB", (self.w, self.h), (70, 80, 96) if self.night else (214, 220, 226))
            off = int((t * 0.018 * self.w) % (self._fog.width - self.w))
            out = Image.composite(self._fog_col, out, self._fog.crop((off, 0, off + self.w, self.h)))
        if self.kind == "storm":
            f = self.flash(t)
            if f > 0.01:
                k = f if self.outdoor else f * 0.45
                lut = []
                for add in (60, 70, 95):
                    lut += [min(255, int(v * (1 + 0.8 * k) + add * k)) for v in range(256)]
                out = out.point(lut)
        if not self.outdoor:
            return out
        if self.kind in WET:
            out = self._rain(out, t)
        elif self.kind == "snow":
            out = self._snow(out, t)
        elif self.kind == "wind":
            out = self._wind(out, t)
        return out

    def wind_at(self, t: float) -> float:
        """Signed wind at the characters, about -1..1 (+ toward screen right), for hair, scarves and skirts.
        Indoors, or on a still day, it is 0."""
        if not self.outdoor:
            return 0.0
        k = self.kind
        if k == "wind":
            return self.wind_dir * 0.8 * (0.6 + 0.4 * math.sin(t * 0.9))
        if k == "storm":
            return self.wind_dir * (0.7 + 0.3 * math.sin(t * 1.7))
        if k in ("rain", "drizzle"):
            return self.wind_dir * (0.32 if k == "rain" else 0.14) * (0.8 + 0.2 * math.sin(t * 1.1))
        if k == "snow":
            return 0.18 * math.sin(t * 0.6)
        return 0.0

    def _rain(self, img: Image.Image, t: float) -> Image.Image:
        w, h, k = self.w, self.h, self.k
        mask = Image.new("L", (w, h), 0)
        dr = ImageDraw.Draw(mask)
        speed = {"drizzle": 1.1, "rain": 1.7, "storm": 2.3}[self.kind]
        base = (200, 212, 232) if not self.night else (140, 155, 185)
        for u, v, z in self.drops:
            z = 0.35 + 0.65 * z
            ln = (0.03 + 0.06 * z) * h * (1.4 if self.kind == "storm" else 1.0)
            y = ((v + t * speed * z) % 1.15 - 0.1) * h
            x = ((u + t * speed * z * self.slant) % 1.0) * w
            dx = -self.slant * ln
            al = int((70 + 120 * z) * (0.7 if self.kind == "drizzle" else 1.0))
            dr.line((x, y, x + dx, y - ln), fill=al, width=max(1, int(round((1.0 + 2.0 * z) * k))))
        # splashes: little rings and spray where drops land on the ground
        gy0 = self.ground * h
        for u, gz, ph in self.splash:
            per = 0.45 + ph * 0.3
            s = ((t + ph * 3.1) % per) / per
            if s > 0.5:
                continue
            gy = gy0 + gz * (h - gy0) * 0.95
            x = ((u + math.floor((t + ph * 3.1) / per) * 0.371) % 1.0) * w
            sc = (0.5 + gz) * k
            rw, rh = (6 + 22 * s) * sc, (2 + 6 * s) * sc
            al = int(150 * (1 - s * 2))
            dr.ellipse((x - rw, gy - rh, x + rw, gy + rh), outline=al, width=max(1, int(k)))
            if s < 0.25:
                for side in (-1, 1):
                    dr.line((x, gy, x + side * 6 * sc, gy - (10 - 20 * s) * sc), fill=al, width=1)
        img = Image.composite(Image.new("RGB", (w, h), base), img, mask)
        if self.kind == "storm":
            f = self.flash(t)
            if f > 0.3 and self.open_sky:
                img = self._bolt(img, t, f)
        return img

    def _bolt(self, img: Image.Image, t: float, f: float) -> Image.Image:
        b = max([x for x in self.bolts if x <= t + 0.01] or [0.0])
        r = _rng("boltpath", self.key, b)
        w, h, k = self.w, self.h, self.k
        x, y = (0.15 + 0.7 * r.random()) * w, -0.02 * h
        pts, forks = [(x, y)], []
        end = (0.32 + 0.2 * r.random()) * h
        while y < end:
            y += (0.025 + 0.03 * r.random()) * h
            x += (r.random() - 0.5) * 0.06 * w
            pts.append((x, y))
            if r.random() < 0.25:  # a fork
                fx, fy = x, y
                fork = [(fx, fy)]
                for _ in range(3):
                    fy += 0.025 * h
                    fx += (r.random() - 0.3) * 0.05 * w * (1 if r.random() < 0.5 else -1)
                    fork.append((fx, fy))
                forks.append(fork)
        glow = Image.new("L", (w, h), 0)
        core = Image.new("L", (w, h), 0)
        dg, dc = ImageDraw.Draw(glow), ImageDraw.Draw(core)
        dg.line(pts, fill=int(120 * f), width=max(2, int(9 * k)))
        for fork in forks:
            dc.line(fork, fill=int(150 * f), width=max(1, int(2 * k)))
        dc.line(pts, fill=int(255 * f), width=max(1, int(3 * k)))
        img = Image.composite(Image.new("RGB", (w, h), (170, 190, 255)), img, glow)
        return Image.composite(Image.new("RGB", (w, h), (245, 248, 255)), img, core)

    def _snow(self, img: Image.Image, t: float) -> Image.Image:
        w, h, k = self.w, self.h, self.k
        mask = Image.new("L", (w, h), 0)
        dr = ImageDraw.Draw(mask)
        for u, v, z, ph in self.flakes:
            z = 0.3 + 0.7 * z
            y = ((v + t * (0.05 + 0.11 * z)) % 1.08 - 0.04) * h
            x = ((u + 0.025 * math.sin(t * (0.8 + ph) + ph * 9) + t * 0.01 * z) % 1.0) * w
            rr = (1.2 + 3.6 * z) * k
            al = int((120 + 120 * z) * (0.6 if self.night else 1.0))
            dr.ellipse((x - rr, y - rr, x + rr, y + rr), fill=al)
        col = (196, 206, 226) if self.night else (250, 252, 255)
        return Image.composite(Image.new("RGB", (w, h), col), img, mask)

    def _wind(self, img: Image.Image, t: float) -> Image.Image:
        w, h, k = self.w, self.h, self.k
        img = img.copy()
        dr = ImageDraw.Draw(img)
        dark = 0.55 if self.night else 1.0
        cols = ((176, 120, 50), (198, 150, 60), (120, 140, 60), (160, 90, 40))
        gust = 0.6 + 0.4 * math.sin(t * 0.9)
        for u, v, z, ph, c in self.leaves:
            z = 0.35 + 0.65 * z
            x = ((u + t * (0.10 + 0.16 * z) * gust) % 1.1 - 0.05) * w
            y = (v * 0.85 + 0.06 * math.sin(t * (1.3 + ph) + ph * 7) + 0.02 * math.sin(t * 5 + ph)) * h
            ang = t * (3 + 4 * ph) + ph * 10
            s = (9 + 14 * z) * k
            ca, sa = math.cos(ang), math.sin(ang)
            squash = 0.35 + 0.65 * abs(math.sin(ang * 0.7))
            pts = [(x + ca * s * dx - sa * s * dy * squash, y + sa * s * dx + ca * s * dy * squash)
                   for dx, dy in ((-1, 0), (0, -0.45), (1, 0), (0, 0.45))]
            col = cols[int(c * 4) % 4]
            dr.polygon(pts, fill=tuple(int(v * dark * (0.7 + 0.3 * z)) for v in col))
        for u, v, z in self.dust:
            x = ((u + t * (0.2 + 0.3 * z) * gust) % 1.0) * w
            y = (self.ground - 0.05 + v * (1.05 - self.ground)) * h
            px = img.getpixel((min(w - 1, max(0, int(x))), min(h - 1, max(0, int(y)))))
            col = tuple(int(p + (q - p) * (0.25 + 0.3 * z)) for p, q in zip(px, (220, 210, 190)))
            dr.line((x, y, x - 14 * z * k, y), fill=col, width=1)
        return img


_INSIDE = re.compile(r"\b(?:kitchen|office|bedroom|bathroom|living room|room|hall|hallway|corridor|lobby|classroom|"
                     r"lab|basement|cellar|attic|elevator|stairwell|inside|interior|indoors?|cubicle|library|museum|"
                     r"theater|cinema|gym|hospital|ward|apartment|flat|cabin|diner|restaurant|cafe|bar|shop|store|"
                     r"supermarket|mall|bank|station hall|garage|warehouse|church|studio)\b", re.I)
_OUTSIDE = re.compile(r"\b(?:outside|front|storefront|outdoors?|front of|exterior|street|sidewalk|patio|terrace|porch|yard|garden|"
                      r"park|parking lot|roof|rooftop|field|road|highway|beach|forest|courtyard|plaza|square)\b", re.I)


def indoor_words(location: str) -> bool:
    """Inflation Short 2026-12-13: the storyboard said "street" for a scene whose location was a kitchen, the painter
    painted the kitchen, and rain fell inside it. The place's own words decide whether it is under a roof."""
    return bool(_INSIDE.search(location)) and not _OUTSIDE.search(location)


def for_scene(scene: dict, style, fmt: str, w: int, h: int, ground: float | None = None) -> "Weather":
    """The weather layer of one scene, the same for the compositor (drawing) and the runtime (wind on hair)."""
    from .sets import EXTERIORS
    spec = scene.get("background") or {}
    tpl = spec.get("template", "blank")
    outdoor = tpl in EXTERIORS and not indoor_words(str(spec.get("location") or ""))
    place = "|".join(str(spec.get(k, "")) for k in ("template", "location", "view")) + "|" + str(scene.get("cast_seed", ""))
    kind = spec.get("weather") or default_kind(spec, outdoor, place)
    if not getattr(style.traits, "weather", True):
        kind = "clear"
    if ground is None:
        gfn = getattr(style, "ground_y", None)
        ground = float(gfn(fmt)) if callable(gfn) else (0.68 if h > w else 0.84)
    tod = spec.get("time_of_day") or getattr(style.traits, "default_time_of_day", "day")
    return Weather(kind, tod, outdoor, place, w, h, ground, bolt_key=str(scene.get("scene_id", "scene")),
                   open_sky=tpl in ("field", "beach", "forest", "rooftop", "road"))
