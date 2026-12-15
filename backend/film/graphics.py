"""Code-drawn shots: everything that must be exact (screens, phones, clocks, words, comparisons) is drawn here.

Every function draws one frame at the design size (W x H) for a shot at local time u seconds of d seconds. They never
fail for a valid shot, which makes them the last fallback for any shot (fallback_card).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np
from PIL import ImageChops, Image, ImageDraw, ImageFilter

from ..rendering.text import get_font
from .shots import Shot

BLINK = 1.06   # cursor period, seconds (on for half)


# ------------------------------------------------------------------ look
@dataclass(frozen=True)
class Look:
    bg_top: tuple = (14, 18, 32)
    bg_bottom: tuple = (6, 8, 14)
    ink: tuple = (244, 241, 234)
    muted: tuple = (138, 148, 168)
    accent: tuple = (255, 179, 71)      # warm lamp
    cool: tuple = (120, 170, 255)       # screen light
    page: tuple = (246, 247, 249)
    select: tuple = (61, 123, 253)
    palette_words: str = "deep blue night palette with one warm lamp"


NIGHT = Look()
DAY = Look(bg_top=(232, 228, 218), bg_bottom=(206, 200, 188), ink=(34, 34, 40), muted=(110, 110, 120),
           accent=(232, 96, 60), cool=(70, 120, 220), palette_words="soft warm daylight palette")


def look_for(time_of_day: str) -> Look:
    return NIGHT if time_of_day in ("night", "dusk", "dawn") else DAY


def ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


@lru_cache(maxsize=8)
def _gradient(w: int, h: int, top: tuple, bottom: tuple) -> Image.Image:
    a = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    arr = (np.array(top, np.float32) * (1 - a) + np.array(bottom, np.float32) * a)
    arr = np.repeat(arr, w, axis=1).astype(np.uint8)
    return Image.fromarray(arr, "RGB")


@lru_cache(maxsize=8)
def _glow(w: int, h: int, color: tuple, rx: float, ry: float) -> Image.Image:
    """An RGBA soft ellipse of light, w x h."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = ((xx - w / 2) / (rx * w / 2)) ** 2 + ((yy - h / 2) / (ry * h / 2)) ** 2
    a = np.clip(1 - d, 0, 1) ** 2
    arr = np.zeros((h, w, 4), np.uint8)
    arr[..., :3] = color
    arr[..., 3] = (a * 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


@lru_cache(maxsize=4)
def vignette(w: int, h: int, strength: float = 0.38) -> Image.Image:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2) / math.sqrt(2)
    m = 1 - strength * np.clip((d - 0.45) / 0.55, 0, 1) ** 1.6
    return Image.fromarray((m * 255).astype(np.uint8), "L")


def apply_vignette(img: Image.Image) -> Image.Image:
    black = Image.new("RGB", img.size, (0, 0, 0))
    return Image.composite(img, black, vignette(*img.size))


def font(name: str, px: int, weight: int | None = None):
    return get_font(name, int(px), weight)


def _fit_font(text: str, name: str, px: int, max_w: int, weight: int | None = None):
    f = font(name, px, weight)
    while px > 24 and f.getlength(text) > max_w:
        px = int(px * 0.92)
        f = font(name, px, weight)
    return f


# ------------------------------------------------------------------ screen_doc
@dataclass
class DocState:
    text: str = ""
    selected: bool = False


@dataclass
class DocTrack:
    """The document's text over the shot's time, and the sounds it makes."""
    keys: list[tuple[float, str, bool]] = field(default_factory=list)   # (t, text, selected)
    sounds: list[tuple[float, str]] = field(default_factory=list)       # (t, sfx name)
    end: DocState = field(default_factory=DocState)

    def at(self, u: float) -> tuple[str, bool]:
        text, sel = (self.keys[0][1], self.keys[0][2]) if self.keys else ("", False)
        for t, tx, s in self.keys:
            if t > u:
                break
            text, sel = tx, s
        return text, sel


def doc_track(shot: Shot, d: float, start: DocState) -> DocTrack:
    """Lay the shot's document operations over its time: typing at a natural speed, deleting faster."""
    tr = DocTrack()
    text, sel = start.text, start.selected
    tr.keys.append((0.0, text, sel))
    ops = shot.ops or [type("O", (), {"op": "wait", "text": ""})()]
    t0, t1 = 0.12 * d, 0.88 * d
    slot = (t1 - t0) / max(1, len(ops))
    t = t0
    for o in ops:
        if o.op == "type":
            if sel:            # typing over a selection replaces it
                text, sel = "", False
            add = o.text if not text else (" " + o.text if not text.endswith(" ") else o.text)
            # natural speed, faster when the words must fit their slot (pilot 1: keys ran past the cut)
            rate = min(30.0, max(5.0, len(add) / max(0.3, slot * 0.8)))
            for i, ch in enumerate(add):
                tt = t + i / rate
                text += ch
                tr.keys.append((tt, text, False))
                if ch != " ":
                    tr.sounds.append((tt, "click"))
        elif o.op in ("backspace_all", "backspace"):
            target = "" if o.op == "backspace_all" else text.rsplit(" ", 1)[0] if " " in text.strip() else ""
            n = len(text) - len(target)
            rate = min(40.0, max(8.0, n / max(0.25, slot * 0.6)))
            for i in range(n):
                tt = t + i / rate
                text = text[:-1]
                tr.keys.append((tt, text, False))
                if i % 2 == 0:
                    tr.sounds.append((tt, "click"))
            sel = False
        elif o.op == "highlight" and text:
            sel = True
            tr.keys.append((t + 0.05, text, True))
            tr.sounds.append((t + 0.05, "blip"))
        elif o.op == "delete" and text:
            text, sel = "", False
            tr.keys.append((t + 0.05, "", False))
            tr.sounds.append((t + 0.05, "click"))
        t += slot
    tr.end = DocState(text, sel)
    return tr


@lru_cache(maxsize=4)
def _screen_base(w: int, h: int, look: Look, dark: bool) -> tuple[Image.Image, tuple]:
    """The room, the laptop and its page with no text. Returns (image, page box)."""
    img = _gradient(w, h, look.bg_top, look.bg_bottom).copy()
    night = look.bg_top[0] < 100
    sx0, sx1 = int(w * 0.06), int(w * 0.94)
    sy0 = int(h * 0.22)
    sy1 = sy0 + int((sx1 - sx0) * 0.66)
    if not dark:
        g = _glow(int(w * 1.4), int(h * 0.9), look.cool, 1.0, 1.0)
        k = 0.12 if night else 0.22
        img.paste(Image.new("RGB", g.size, look.cool), (int(-w * 0.2), int(sy0 - h * 0.25)), g.getchannel("A").point(lambda a: a * k))
    dr = ImageDraw.Draw(img)
    # keyboard deck below the screen, lit from above
    ky0 = sy1 + int(h * 0.03)
    deck = [(int(w * 0.0), ky0), (w, ky0), (w + int(w * 0.25), h), (-int(w * 0.25), h)]
    dr.polygon(deck, fill=(34, 38, 48) if not dark else (20, 22, 28))
    rows, cols = 5, 12
    for r in range(rows):
        yy0 = ky0 + int((h - ky0) * (0.10 + r * 0.16))
        yy1 = yy0 + int((h - ky0) * 0.12)
        spread = 1 + r * 0.06
        kw = (w * spread) / cols
        xoff = w / 2 - kw * cols / 2
        for c in range(cols):
            x0 = xoff + c * kw + kw * 0.12
            lit = 70 - r * 8 if not dark else 34
            dr.rounded_rectangle((x0, yy0, x0 + kw * 0.76, yy1), radius=8, fill=(lit, lit + 4, lit + 14))
    # bezel and screen
    dr.rounded_rectangle((sx0 - 22, sy0 - 22, sx1 + 22, sy1 + 22), radius=34, fill=(24, 27, 34))
    if dark:
        dr.rounded_rectangle((sx0, sy0, sx1, sy1), radius=14, fill=(8, 9, 12))
        # a glossy streak: the shut lid reflects the room
        # pilot 1: a near-black screen read as "nothing" to people and to both vision models; the dark glass now shows
        # the room in it: a soft sheen, the lamp behind the viewer as a warm blur, the window as a cool band
        streak = Image.new("L", (w, h), 0)
        ImageDraw.Draw(streak).polygon([(sx0 + 80, sy0), (sx0 + 300, sy0), (sx0 + 90, sy1), (sx0 - 130, sy1)], fill=70)
        streak = streak.filter(ImageFilter.GaussianBlur(34))
        img.paste((170, 182, 205), (0, 0), streak)
        lamp = _glow(int((sx1 - sx0) * 0.55), int((sy1 - sy0) * 0.7), look.accent, 1.0, 1.0)
        img.paste(Image.new("RGB", lamp.size, look.accent), (int(sx1 - (sx1 - sx0) * 0.5), int(sy0 + (sy1 - sy0) * 0.05)),
                  lamp.getchannel("A").point(lambda a: a * 0.30))
        # pilot 2: the dark glass still read as an empty smudge, and the words say it "reflects your tired face": a soft,
        # featureless head-and-shoulders shape in the glass, lit from behind by the lamp (code-drawn, no face to get wrong)
        # pilot 4: a lamp glow centred on the head made a ring that read as an eye; the lamp now sits off to one side,
        # high, and the head and shoulders are a clear dark shape against the lit wall behind
        sil = Image.new("L", (w, h), 0)
        sd = ImageDraw.Draw(sil)
        sw, sh = sx1 - sx0, sy1 - sy0
        cx = sx0 + int(sw * 0.44)
        hy = sy0 + int(sh * 0.30)
        hr = int(sw * 0.095)
        sd.ellipse((cx - hr, hy, cx + hr, hy + int(hr * 2.5)), fill=255)                     # head
        sd.rectangle((cx - int(hr * 0.45), hy + int(hr * 2.2), cx + int(hr * 0.45), hy + int(hr * 3.0)), fill=255)  # neck
        sd.ellipse((cx - int(sw * 0.36), hy + int(hr * 2.8), cx + int(sw * 0.36), sy1 + int(sh * 0.9)), fill=255)  # shoulders
        clip = Image.new("L", (w, h), 0)
        ImageDraw.Draw(clip).rounded_rectangle((sx0, sy0, sx1, sy1), radius=14, fill=255)
        wall = Image.new("L", (w, h), 0)    # the lit wall behind the viewer, brightest by the lamp
        ImageDraw.Draw(wall).rectangle((sx0, sy0, sx1, sy0 + int(sh * 0.75)), fill=26)
        lx, ly, lr = sx0 + int(sw * 0.80), sy0 + int(sh * 0.22), int(sw * 0.20)
        ImageDraw.Draw(wall).ellipse((lx - lr, ly - lr, lx + lr, ly + lr), fill=120)
        img.paste(look.accent, (0, 0), ImageChops.multiply(wall.filter(ImageFilter.GaussianBlur(50)), clip))
        img.paste((8, 9, 12), (0, 0), ImageChops.multiply(sil.filter(ImageFilter.GaussianBlur(5)).point(lambda a: a * 0.92), clip))
        band = Image.new("L", (w, h), 0)
        ImageDraw.Draw(band).rectangle((sx0 + int((sx1 - sx0) * 0.12), sy0 + 30, sx0 + int((sx1 - sx0) * 0.34), sy1 - 60), fill=34)
        img.paste(look.cool, (0, 0), band.filter(ImageFilter.GaussianBlur(26)))
        # the screen's edge catches a little light so the laptop's shape stays readable
        dr = ImageDraw.Draw(img)
        dr.rounded_rectangle((sx0 - 22, sy0 - 22, sx1 + 22, sy1 + 22), radius=34, outline=(58, 64, 80), width=3)
        return img, (sx0, sy0, sx1, sy1)
    # pilot 4: the full screen stayed white at night while the close screen was dark; both are dark mode at night now
    dr.rounded_rectangle((sx0, sy0, sx1, sy1), radius=14, fill=(30, 33, 41) if night else look.page)
    # toolbar
    dr.rectangle((sx0, sy0, sx1, sy0 + 70), fill=(46, 50, 60) if night else (228, 231, 236))
    for i, c in enumerate([(236, 95, 88), (245, 190, 79), (98, 197, 84)]):
        dr.ellipse((sx0 + 26 + i * 36, sy0 + 24, sx0 + 48 + i * 36, sy0 + 46), fill=c)
    for i in range(4):
        dr.rounded_rectangle((sx0 + 200 + i * 120, sy0 + 26, sx0 + 290 + i * 120, sy0 + 44), radius=6,
                             fill=(66, 71, 84) if night else (205, 209, 216))
    # faint ruled lines for the empty page body
    for i in range(5):
        y = sy0 + 300 + i * 52
        dr.line((sx0 + 70, y, sx1 - 70 - (i % 3) * 120, y), fill=(40, 44, 54) if night else (232, 234, 238), width=6)
    return img, (sx0, sy0, sx1, sy1)


def _wrap(text: str, f, maxw: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split(" "):
        t = (cur + " " + w) if cur else w
        if cur and f.getlength(t) > maxw:
            lines.append(cur)
            cur = w
        else:
            cur = t
    if cur or text.endswith(" "):
        lines.append(cur)
    return lines


def draw_screen_close(shot: Shot, u: float, d: float, W: int, H: int, look: Look, track: DocTrack) -> Image.Image:
    """Close on the screen: the page fills the frame and the line being written is big enough to read at a glance."""
    # pilot 2: a white page filling a night film flashed like a camera; at night the editor is in dark mode, as most are
    night = look.bg_top[0] < 100
    ink = (226, 230, 238) if night else (28, 30, 36)
    img = (_gradient(W, H, (34, 37, 46), (22, 24, 31)) if night else _gradient(W, H, (250, 251, 253), (232, 235, 240))).copy()
    dr = ImageDraw.Draw(img)
    for i in range(1, 9):   # faint ruled lines below the line being written
        y = int(H * 0.47) + i * int(H * 0.055)
        dr.line((int(W * 0.08), y, int(W * 0.92), y), fill=(44, 48, 58) if night else (222, 226, 233), width=3)
    dr.rectangle((0, 0, W, int(H * 0.045)), fill=(12, 13, 17) if night else (26, 28, 34))  # the laptop's bezel
    dr.ellipse((W // 2 - 9, int(H * 0.0225) - 9, W // 2 + 9, int(H * 0.0225) + 9), fill=(52, 56, 66))
    dr.rectangle((0, int(H * 0.045), W, int(H * 0.075)), fill=(46, 50, 60) if night else (238, 240, 244))  # toolbar
    for k, c in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
        x = int(W * 0.05) + k * 46
        dr.ellipse((x, int(H * 0.06) - 13, x + 26, int(H * 0.06) + 13), fill=c)
    # pilot 3: a long line shrank to a size nobody could read; it now wraps onto up to three lines at a readable size
    longest = max((tx_ for _, tx_, _ in track.keys), key=len, default="")
    maxw = int(W * 0.82)
    f = font("nunito", 150, 800)
    for px in range(150, 63, -8):
        f = font("nunito", px, 800)
        if len(_wrap(longest or "M", f, maxw)) <= (1 if px > 120 else 3):
            break
    text, sel = track.at(u)
    lines = _wrap(text, f, maxw) if text else []
    lh = int(f.size * 1.22)
    tx, ty = int(W * 0.09), int(H * 0.40) - (max(1, len(lines)) - 1) * lh // 2
    cx = tx
    for k, ln in enumerate(lines):
        y = ty + k * lh
        tw = f.getlength(ln)
        if sel:
            dr.rectangle((tx - 10, y - 14, tx + tw + 10, y + f.size + 24), fill=look.select)
        dr.text((tx, y), ln, font=f, fill=(255, 255, 255) if sel else ink)
        cx = tx + int(tw) + 10
    ty = ty + max(0, len(lines) - 1) * lh
    on = (u % BLINK) < BLINK / 2
    typing = any(abs(t - u) < 0.25 for t, _ in track.sounds)
    if on or typing:
        dr.rectangle((cx, ty - 8, cx + 12, ty + f.size + 22), fill=look.cool if night else ink)
    return img


def draw_screen_doc(shot: Shot, u: float, d: float, W: int, H: int, look: Look, track: DocTrack) -> Image.Image:
    if shot.frame == "close" and not shot.dark and shot.effect != "lid_close":
        return draw_screen_close(shot, u, d, W, H, look, track)
    dark = shot.dark
    lid = 0.0
    if shot.effect == "lid_close":
        lid = ease((u - 0.38 * d) / max(0.4, 0.34 * d))
    base, (sx0, sy0, sx1, sy1) = _screen_base(W, H, look, dark)
    img = base.copy()
    dr = ImageDraw.Draw(img)
    on = (u % BLINK) < BLINK / 2
    if dark:
        if on:  # the cursor still blinks underneath, a faint glow through the shut lid
            g = _glow(240, 240, look.cool, 1.0, 1.0)
            cx, cy = (sx0 + sx1) // 2, (sy0 + sy1) // 2
            img.paste(Image.new("RGB", g.size, look.cool), (cx - 120, cy - 120), g.getchannel("A").point(lambda a: a * 0.5))
            dr.rectangle((cx - 3, cy - 30, cx + 3, cy + 30), fill=(150, 175, 220))
    else:
        ink = (226, 230, 238) if look.bg_top[0] < 100 else (28, 30, 36)
        text, sel = track.at(u)
        f = _fit_font(text or "M", "nunito", 76, sx1 - sx0 - 160, 800)
        tx, ty = sx0 + 70, sy0 + 140
        if text:
            tw = f.getlength(text)
            if sel:
                dr.rectangle((tx - 6, ty - 8, tx + tw + 6, ty + f.size + 14), fill=look.select)
            dr.text((tx, ty), text, font=f, fill=(255, 255, 255) if sel else ink)
            cx = tx + tw + 6
        else:
            cx = tx
        typing = any(abs(t - u) < 0.25 for t, _ in track.sounds)
        if on or typing:  # a cursor stays solid while keys are pressed, like a real editor
            dr.rectangle((cx, ty - 4, cx + 6, ty + f.size + 12), fill=look.cool if ink[0] > 128 else ink)
    if lid > 0:
        # the screen goes dark from the top down as the lid tips forward; what is left is the dark glass (see dark above)
        drop = int((sy1 - sy0 + 44) * lid)
        darkbase, _ = _screen_base(W, H, look, True)
        m = Image.new("L", img.size, 0)
        ImageDraw.Draw(m).rectangle((0, 0, W, sy0 - 22 + drop), fill=255)
        img.paste(darkbase, (0, 0), m)
        if lid < 1:
            ImageDraw.Draw(img).line((sx0 - 22, sy0 - 22 + drop, sx1 + 22, sy0 - 22 + drop), fill=(120, 130, 150), width=5)
        img = Image.blend(img, Image.new("RGB", img.size, (4, 5, 8)), 0.18 * lid)
    return img


# ------------------------------------------------------------------ phone_notify
def phone_pulses(shot: Shot, d: float) -> list[float]:
    n = max(1, shot.pulses)
    first = min(0.35, d * 0.12)
    gap = max(0.55, (d * 0.75 - first) / n)
    return [first + i * gap for i in range(n)]


def draw_phone(shot: Shot, u: float, d: float, W: int, H: int, look: Look, backdrop: Image.Image | None) -> Image.Image:
    if backdrop is not None:
        img = backdrop.resize((W, H)).filter(ImageFilter.GaussianBlur(18))
        img = Image.blend(img, Image.new("RGB", (W, H), look.bg_bottom), 0.55)
    else:   # the phone lies on the same desk as the drawn character's, seen from above
        from . import figure
        img = figure.desk_top(W, H, look.bg_top, look.bg_bottom, look.cool, look.accent).copy()
    pulses = phone_pulses(shot, d)
    lit = 0.0
    for p in pulses:
        x = u - p
        if 0 <= x < 2.8:   # a phone screen stays on for a couple of seconds after it lights, as real ones do
            lit = max(lit, min(1.0, x / 0.08) * (1.0 if x < 2.2 else max(0.0, 1 - (x - 2.2) / 0.6)))
    if shot.frame == "close":
        # close: the phone fills the frame and its notification sits at eye level (pilot 2: two identical phone shots
        # in a row, and the banner too small to read on a phone)
        pw, ph = int(W * 0.96), int(W * 1.96)
        px0, py0 = (W - pw) // 2, int(H * 0.30)
    else:
        pw, ph = int(W * 0.62), int(W * 1.26)
        px0, py0 = (W - pw) // 2, int(H * 0.47 - ph / 2)
    if lit > 0:  # the screen's light on the desk: a soft band that keeps the phone's shape, not a round blob
        halo = Image.new("L", (W // 4, H // 4), 0)
        gr = int(W * 0.025)
        ImageDraw.Draw(halo).rounded_rectangle(((px0 - gr) / 4, (py0 - gr) / 4, (px0 + pw + gr) / 4, (py0 + ph + gr) / 4),
                                               radius=W // 20, fill=255)
        halo = halo.filter(ImageFilter.GaussianBlur(W / 70)).resize((W, H))
        img.paste((150, 175, 235), (0, 0), halo.point(lambda a, k=lit: int(a * 0.24 * k)))
    # shadow, body, screen
    sh = Image.new("L", (W, H), 0)
    ImageDraw.Draw(sh).rounded_rectangle((px0 + 24, py0 + 40, px0 + pw + 24, py0 + ph + 40), radius=70, fill=150)
    img.paste((0, 0, 0), (0, 0), sh.filter(ImageFilter.GaussianBlur(26)))
    dr = ImageDraw.Draw(img)
    dr.rounded_rectangle((px0, py0, px0 + pw, py0 + ph), radius=70, fill=(22, 24, 30))
    m = 18
    scr = (px0 + m, py0 + m, px0 + pw - m, py0 + ph - m)
    if lit <= 0:
        dr.rounded_rectangle(scr, radius=54, fill=(6, 7, 10))
    else:
        top = tuple(int(c * lit) for c in (40, 60, 120))
        bot = tuple(int(c * lit) for c in (18, 22, 50))
        grad = _gradient(scr[2] - scr[0], scr[3] - scr[1], top, bot)
        mask = Image.new("L", grad.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, grad.width - 1, grad.height - 1), radius=54, fill=255)
        img.paste(grad, scr[:2], mask)
        # the banner slides down from the top of the screen
        k = ease(lit * 1.4)
        bx0, bx1 = scr[0] + 26, scr[2] - 26
        k2 = pw / (W * 0.62)
        q = lambda v: int(v * k2)  # noqa: E731
        by0 = scr[1] + q(150) + int((1 - k) * -60)
        by1 = by0 + q(236)
        bann = Image.new("RGBA", (bx1 - bx0, by1 - by0), (0, 0, 0, 0))
        bd = ImageDraw.Draw(bann)
        bd.rounded_rectangle((0, 0, bann.width - 1, bann.height - 1), radius=q(34), fill=(235, 238, 244, int(235 * lit)))
        bd.rounded_rectangle((q(24), q(36), q(96), q(108)), radius=q(18), fill=look.select + (int(255 * lit),))
        tf = _fit_font(shot.title or "Messages", "nunito", q(54), bann.width - q(140), 800)
        bf = _fit_font(shot.body or "New message", "nunito", q(46), bann.width - q(140), 600)
        bd.text((q(118), q(34)), shot.title or "Messages", font=tf, fill=(30, 32, 40, int(255 * lit)))
        bd.text((q(118), q(118)), shot.body or "New message", font=bf, fill=(70, 76, 92, int(255 * lit)))
        img.paste(bann, (bx0, by0), bann)
    # camera notch
    dr.ellipse((px0 + pw // 2 - 12, py0 + 30, px0 + pw // 2 + 12, py0 + 54), fill=(12, 12, 16))
    return img


# ------------------------------------------------------------------ clock
def _minutes(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def clock_value(shot: Shot, u: float, d: float) -> tuple[str, float]:
    """(time shown, roll amount 0..1) at u."""
    if not shot.clock_to or shot.clock_to == shot.clock_from:
        return shot.clock_from, 0.0
    a, b = _minutes(shot.clock_from), _minutes(shot.clock_to)
    if b < a:
        b += 24 * 60
    k = ease((u - 0.30 * d) / max(0.4, 0.35 * d))
    v = int(round(a + (b - a) * k)) % (24 * 60)
    h = v // 60
    h12 = h % 12 or 12
    return f"{h12}:{v % 60:02d}", (0.0 if k in (0.0, 1.0) else 1.0)


def clock_ticks(shot: Shot, d: float, step: float = 1 / 30) -> list[float]:
    out, last, t = [], None, 0.0
    while t < d:
        v, _ = clock_value(shot, t, d)
        if last is not None and v != last:
            out.append(t)
        last = v
        t += step
    return out


def draw_clock(shot: Shot, u: float, d: float, W: int, H: int, look: Look) -> Image.Image:
    img = _gradient(W, H, look.bg_top, look.bg_bottom).copy()
    val, rolling = clock_value(shot, u, d)
    g = _glow(int(W * 1.3), int(W * 1.0), look.accent, 1.0, 1.0)
    img.paste(Image.new("RGB", g.size, look.accent), (int(-W * 0.15), int(H * 0.42 - W * 0.5)), g.getchannel("A").point(lambda a: a * 0.16))
    dr = ImageDraw.Draw(img)
    cx, cy = W // 2, int(H * 0.42)
    r = int(W * 0.40)
    # a ring that sweeps once while time passes
    dr.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(60, 66, 84), width=10)
    a, b = (_minutes(shot.clock_from), _minutes(shot.clock_to)) if shot.clock_to else (0, 0)
    if shot.clock_to:
        k = ease((u - 0.30 * d) / max(0.4, 0.35 * d))
        dr.arc((cx - r, cy - r, cx + r, cy + r), -90, -90 + 360 * k, fill=look.accent, width=10)
    f = _fit_font("88:88", "anton", 300, int(W * 0.66))
    tw = f.getlength(val)
    col = look.accent
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text((cx - tw / 2, cy - f.size * 0.62), val, font=f, fill=col + (255,))
    if rolling:
        layer = layer.filter(ImageFilter.BoxBlur(3))
    img.paste(layer, (0, 0), layer)
    small = font("nunito", 46, 700)
    lab = "AM" if shot.clock_from and int(shot.clock_from.split(":")[0]) < 12 else "PM"
    dr.text((cx - small.getlength(lab) / 2, cy + int(f.size * 0.55)), lab, font=small, fill=look.muted)
    if shot.clock_to and shot.clock_to != shot.clock_from:
        # pilot 1: the end time alone did not read as time passing; the minutes gone are counted under the ring
        a, b = _minutes(shot.clock_from), _minutes(shot.clock_to)
        gone = (b - a) % (24 * 60)
        shown = (_minutes(val) - a) % (12 * 60) if val else 0
        k = ease((u - 0.30 * d) / 0.25)
        if k > 0 and gone:
            mf = font("anton", 120)
            txt = f"+{min(gone, shown)} MIN" if gone < 60 else f"+{min(gone, shown) // 60}H {min(gone, shown) % 60:02d}"
            tw2 = mf.getlength(txt)
            lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(lay).text((cx - tw2 / 2, cy + r + 70), txt, font=mf, fill=look.ink + (int(235 * k),))
            img.paste(lay, (0, 0), lay)
    return img


# ------------------------------------------------------------------ kinetic_text
def draw_kinetic(shot: Shot, u: float, d: float, W: int, H: int, look: Look, words: list) -> Image.Image:
    """The words of the shot, appearing as they are spoken. words: [(text, t_local_start)]."""
    img = _gradient(W, H, look.bg_top, look.bg_bottom).copy()
    drift = 0.5 + 0.5 * math.sin(u * 0.6)
    g = _glow(int(W * 1.6), int(W * 1.6), look.accent, 1.0, 1.0)
    img.paste(Image.new("RGB", g.size, look.accent), (int(-W * 0.3 + drift * 60), int(H * 0.45 - W * 0.8)),
              g.getchannel("A").point(lambda a: a * 0.10))
    toks = [w for w in words if w[0].strip()] or [(shot.text or " ", 0.0)]
    f = font("anton", 150)
    maxw = W * 0.84
    lines: list[list[tuple[str, float]]] = [[]]
    for tok in toks:
        test = " ".join(x[0] for x in lines[-1] + [tok]).upper()
        if lines[-1] and f.getlength(test) > maxw:
            lines.append([])
        lines[-1].append(tok)
    while len(lines) > 4 and f.size > 70:
        f = font("anton", int(f.size * 0.85))
        lines, cur = [[]], None
        for tok in toks:
            test = " ".join(x[0] for x in lines[-1] + [tok]).upper()
            if lines[-1] and f.getlength(test) > maxw:
                lines.append([])
            lines[-1].append(tok)
    lh = int(f.size * 1.12)
    y0 = int(H * 0.44 - lh * len(lines) / 2)
    emph = shot.emphasis.lower().strip(".,!?") if shot.emphasis else ""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    sp = f.getlength(" ")
    for li, line in enumerate(lines):
        txts = [t.upper() for t, _ in line]
        total = sum(f.getlength(t) for t in txts) + sp * (len(txts) - 1)
        x = (W - total) / 2
        y = y0 + li * lh
        for (t, ts), up in zip(line, txts):
            k = ease((u - ts + 0.05) / 0.18)
            if k > 0:
                col = look.accent if emph and t.lower().strip(".,!?'\"") == emph else look.ink
                ld.text((x, y + (1 - k) * 26), up, font=f, fill=col + (int(255 * k),))
            x += f.getlength(up) + sp
    img.paste(layer, (0, 0), layer)
    return img


# ------------------------------------------------------------------ compare
def _pattern(kind: str, x: np.ndarray, seed: int) -> np.ndarray:
    if kind == "steady":
        return np.where((x % BLINK) < BLINK / 2, 1.0, -1.0) * 0.8
    if kind == "uneven":
        r = np.random.default_rng(seed)
        ph = r.uniform(0, 6.28, 3)
        return 0.55 * np.sin(x * 2.1 + ph[0]) + 0.3 * np.sin(x * 5.3 + ph[1]) + 0.25 * np.sin(x * 0.7 + ph[2])
    if kind == "rising":
        return np.clip((x % 6) / 3 - 1, -1, 1)
    if kind == "falling":
        return np.clip(1 - (x % 6) / 3, -1, 1)
    return np.zeros_like(x)


def draw_compare(shot: Shot, u: float, d: float, W: int, H: int, look: Look) -> Image.Image:
    img = _gradient(W, H, look.bg_top, look.bg_bottom).copy()
    dr = ImageDraw.Draw(img)
    lf = font("anton", 92)
    lanes = [(shot.left or "THIS", shot.left_pattern, look.cool, 0.28), (shot.right or "THAT", shot.right_pattern, look.accent, 0.60)]
    for i, (label, pat, col, yc) in enumerate(lanes):
        cy = int(H * yc)
        dr.text((int(W * 0.08), cy - 210), label.upper(), font=lf, fill=col)
        dr.line((int(W * 0.08), cy, int(W * 0.92), cy), fill=(48, 54, 70), width=3)
        xs = np.linspace(0, 1, 360)
        tt = u * 1.0 + xs * 4.0  # the pattern scrolls left as time passes
        ys = _pattern(pat, tt, 7 + i)
        pts = [(int(W * 0.08 + x * W * 0.84), int(cy - y * 110)) for x, y in zip(xs, ys)]
        reveal = ease(u / 0.6)
        n = max(2, int(len(pts) * reveal))
        dr.line(pts[:n], fill=col, width=9, joint="curve")
        hx, hy = pts[n - 1]
        dr.ellipse((hx - 16, hy - 16, hx + 16, hy + 16), fill=col)
    return img


# ------------------------------------------------------------------ effects and the last fallback
def apply_effect(img: Image.Image, shot: Shot, u: float, d: float) -> Image.Image:
    W, H = img.size
    if shot.effect == "eyes_close":
        k = ease((u - 0.55 * d) / max(0.3, 0.25 * d))
        if k > 0:
            dr = ImageDraw.Draw(img)
            lid = int(H * 0.52 * k)
            dr.rectangle((0, 0, W, lid), fill=(0, 0, 0))
            dr.rectangle((0, H - lid, W, H), fill=(0, 0, 0))
            img = img.filter(ImageFilter.GaussianBlur(2 + 10 * k)) if k < 1 else img
    elif shot.effect == "dim":
        k = ease(u / max(0.5, d))
        img = Image.blend(img, Image.new("RGB", img.size, (0, 0, 0)), 0.45 * k)
    elif shot.effect == "glow_pulse":
        k = 0.5 + 0.5 * math.cos(2 * math.pi * u / BLINK)
        g = _glow(W, int(H * 0.7), (170, 200, 255), 0.9, 0.9)
        img.paste(Image.new("RGB", g.size, (170, 200, 255)), (0, int(H * 0.15)), g.getchannel("A").point(lambda a, kk=k: a * 0.16 * kk))
    return img


def fallback_card(shot: Shot, u: float, d: float, W: int, H: int, look: Look, words: list) -> Image.Image:
    """Any shot whose picture could not be made: the beat's own words as kinetic text. Always renders."""
    return draw_kinetic(shot, u, d, W, H, look, words)
