"""The edit: a shot plan with times -> frames, captions and a sound plan -> one MP4.

Painted shots get a slow camera move (sub-pixel crop, so it never jitters); code shots are drawn per frame by
graphics.py. Cuts land just before each shot's first word (beats.shot_bounds). The sound plan is built from the same
timeline as the pictures, so every key click, buzz and clock tick happens on the frame that shows it.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from ..captions.engine import Cue, _cue_image, limits_for, phrase_cues
from ..rendering.encoder import FrameEncoder, VideoParams, mux
from . import figure, graphics as g
from .beats import Beat
from .shots import Shot

FPS = 30
FADE_IN = 0.30
FADE_OUT = 0.90
CAPTION_Y = 0.80          # centre of the caption block, share of the height (clear of the Shorts UI at the bottom)
OVERSCAN = 1.16           # painted pictures are scaled up this much so the camera has room to move

# shot sfx -> synth.SFX name
SFX_NAME = {"click": "click", "chime": "chime", "buzz": "phone_buzz", "tick": "clock_tick", "whoosh": "whoosh_small",
            "thud": "thud_soft", "blip": "ui_blip", "sting": "sting_soft"}


@dataclass
class Timeline:
    shots: list[Shot]
    beats: list[Beat]
    words: list                      # captions.engine.Word, absolute times
    clips: list[dict]                # placed narration clips
    end: float
    W: int = 1080
    H: int = 1920
    time_of_day: str = "night"
    tracks: dict = field(default_factory=dict)       # shot id -> graphics.DocTrack
    cues: list[Cue] = field(default_factory=list)


def prepare(tl: Timeline, fmt: str = "short") -> None:
    """Document tracks (the text carries over from one screen shot to the next) and caption cues."""
    state = g.DocState()
    for s in tl.shots:
        if s.type == "screen_doc":
            tr = g.doc_track(s, s.end - s.start, state)
            tl.tracks[s.id] = tr
            state = tr.end
    mc, mw = limits_for(fmt)
    tl.cues = phrase_cues(list(tl.words), mc, mw)


def shot_words(tl: Timeline, s: Shot) -> list[tuple[str, float]]:
    """(word, local start) for the words spoken during a shot's beats."""
    ids = set(s.beat_ids)
    out = []
    for b in tl.beats:
        if b.id in ids:
            out.extend((w.text, max(0.0, w.start - s.start)) for w in b.words)
    return out


# ------------------------------------------------------------------ painted shots
class _Pictures:
    def __init__(self, W: int, H: int):
        self.W, self.H = W, H
        self.cache: dict[str, Image.Image] = {}

    def get(self, path: str) -> Image.Image:
        if path not in self.cache:
            im = Image.open(path).convert("RGB")
            sc = max(self.W * OVERSCAN / im.width, self.H * OVERSCAN / im.height)
            self.cache[path] = im.resize((math.ceil(im.width * sc), math.ceil(im.height * sc)), Image.LANCZOS)
        return self.cache[path]


def camera_box(camera: str, k: float, iw: int, ih: int, W: int, H: int) -> tuple[float, float, float, float]:
    """The crop window (in the overscanned picture) for camera progress k in 0..1. The window keeps the output's shape."""
    k = g.ease(k) * 0.85 + k * 0.15        # mostly eased, never quite still
    full = min(iw / W, ih / H)             # the largest window of the output's shape
    tight = full / 1.10
    if camera == "push_in":
        sc = full + (tight - full) * k
        cx, cy = iw / 2, ih / 2
    elif camera == "pull_out":
        sc = tight + (full - tight) * k
        cx, cy = iw / 2, ih / 2
    else:
        sc = tight
        cw, ch = W * sc, H * sc
        mx, my = (iw - cw) / 2, (ih - ch) / 2
        dx = {"pan_left": mx * (1 - 2 * k), "pan_right": -mx * (1 - 2 * k)}.get(camera, 0.0)
        dy = {"drift_up": my * (1 - 2 * k) * 0.8, "drift_down": -my * (1 - 2 * k) * 0.8}.get(camera, 0.0)
        cx, cy = iw / 2 + dx * 0.9, ih / 2 + dy
    cw, ch = W * sc, H * sc
    x0 = min(max(0.0, cx - cw / 2), iw - cw)
    y0 = min(max(0.0, cy - ch / 2), ih - ch)
    return (x0, y0, x0 + cw, y0 + ch)


def draw_painted(s: Shot, u: float, d: float, W: int, H: int, pics: _Pictures) -> Image.Image:
    im = pics.get(s.picture)
    crop = s.checks.get("crop")
    if crop:   # a close-up cut out of another shot's painting: the camera moves inside that part of the picture
        rx0, ry0 = crop[0] * im.width, crop[1] * im.height
        rw, rh = (crop[2] - crop[0]) * im.width, (crop[3] - crop[1]) * im.height
        x0, y0, x1, y1 = camera_box(s.camera, u / max(0.01, d), max(1, int(rw)), max(1, int(rh)), W, H)
        box = (rx0 + x0, ry0 + y0, rx0 + x1, ry0 + y1)
    else:
        box = camera_box(s.camera, u / max(0.01, d), im.width, im.height, W, H)
    return im.resize((W, H), Image.BICUBIC, box=box)


# ------------------------------------------------------------------ one frame
def frame_at(tl: Timeline, s: Shot, t: float, pics: _Pictures, look: g.Look, backdrop: Image.Image | None) -> Image.Image:
    W, H = tl.W, tl.H
    u, d = t - s.start, s.end - s.start
    if s.kind == "paint":
        img = draw_painted(s, u, d, W, H, pics) if s.picture else g.fallback_card(s, u, d, W, H, look, shot_words(tl, s))
    elif s.type == "screen_doc":
        img = g.draw_screen_doc(s, u, d, W, H, look, tl.tracks[s.id])
    elif s.type == "phone_notify":
        img = g.draw_phone(s, u, d, W, H, look, backdrop)
    elif s.type == "clock":
        img = g.draw_clock(s, u, d, W, H, look)
    elif s.type == "compare":
        img = g.draw_compare(s, u, d, W, H, look)
    elif s.type == "figure":
        img = figure.draw_figure(s, u, d, W, H, look, shot_words(tl, s), camera_box)
    else:
        img = g.draw_kinetic(s, u, d, W, H, look, shot_words(tl, s))
    img = g.apply_effect(img, s, u, d)
    return g.apply_vignette(img)


class Captions:
    """Phrase captions on a dark plate, hidden while a shot already shows the words (kinetic text)."""

    def __init__(self, tl: Timeline):
        self.tl = tl
        self.cache: dict[int, Image.Image] = {}
        self.px = int(tl.W * 0.060)

    def active(self, t: float) -> tuple[int, Cue] | None:
        for i, c in enumerate(self.tl.cues):
            if c.start - 0.04 <= t < c.end + 0.10:
                return i, c
        return None

    def draw(self, img: Image.Image, t: float, s: Shot) -> None:
        a = self.active(t)
        if a:
            self.draw_cue(img, a[0], s)

    def draw_cue(self, img: Image.Image, i: int, s: Shot) -> None:
        if s.type == "kinetic_text" or (s.kind == "paint" and not s.picture):
            return
        c = self.tl.cues[i]
        if i not in self.cache:
            self.cache[i] = _cue_image(c.text, "nunito", 800, self.px, "#FFFFFF", None, 0, (0, 3), (0, 0, 0, 140),
                                       int(self.tl.W * 0.84), 6, plate=(10, 12, 18, 178))
        im = self.cache[i]
        x = (self.tl.W - im.width) // 2
        y = int(self.tl.H * CAPTION_Y - im.height / 2)
        img.paste(im, (x, y), im)

    def box(self) -> tuple[int, int, int, int]:
        """The largest caption's box, for the safe-area check."""
        boxes = []
        for i in range(len(self.tl.cues)):
            c = self.tl.cues[i]
            im = self.cache.get(i) or _cue_image(c.text, "nunito", 800, self.px, "#FFFFFF", None, 0, (0, 3), (0, 0, 0, 140),
                                                 int(self.tl.W * 0.84), 6, plate=(10, 12, 18, 178))
            x = (self.tl.W - im.width) // 2
            y = int(self.tl.H * CAPTION_Y - im.height / 2)
            boxes.append((x, y, x + im.width, y + im.height))
        if not boxes:
            return (0, 0, 0, 0)
        return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def shot_at(tl: Timeline, t: float) -> Shot:
    for s in tl.shots:
        if s.start <= t < s.end:
            return s
    return tl.shots[-1]


def render_video(tl: Timeline, out: Path, progress=None, ft=None) -> dict:
    """Draw every frame the film timeline lists. `tl` is the timeline's working view (film.timeline.view); which shot,
    which caption and which fade each frame gets come from the timeline's frame ranges, never from adding up times."""
    from . import timeline as ftl
    ft = ft if ft is not None else ftl.build(tl)
    look = g.look_for(tl.time_of_day)
    pics = _Pictures(tl.W, tl.H)
    bd_src = next((s.picture for s in tl.shots if s.kind == "paint" and s.picture and s.type in ("place_wide", "detail_insert")), None)
    backdrop = Image.open(bd_src).convert("RGB") if bd_src else None
    caps = Captions(tl)
    n = ft.frames
    owner = ftl.frame_owner(ft)
    shown = ftl.frame_caption(ft)
    fades = {e.id: e.data for e in ft.track("transitions")}
    fin = fades.get("fade_in") or {}
    fout = fades.get("fade_out") or {}
    end = ftl.seconds(ft.duration)
    enc = FrameEncoder(out, VideoParams(tl.W, tl.H, FPS, crf=18, preset="veryfast", threads=2))  # the dev box gives a render 1.2 GB; "medium" x264 alone took ~470 MB of it
    black = Image.new("RGB", (tl.W, tl.H), (0, 0, 0))
    try:
        for i in range(n):
            t = i / FPS
            s = tl.shots[owner[i]]
            img = frame_at(tl, s, t, pics, look, backdrop)
            if shown[i] is not None:
                caps.draw_cue(img, shown[i], s)
            if fin.get("first_frame") is not None and fin["first_frame"] <= i <= fin["last_frame"]:
                img = Image.blend(black, img, g.ease(t / FADE_IN))
            elif fout.get("first_frame") is not None and fout["first_frame"] <= i <= fout["last_frame"]:
                img = Image.blend(img, black, g.ease((t - (end - FADE_OUT)) / FADE_OUT))
            enc.write(img)
            if progress and i % 60 == 0:
                progress(i / n)
        enc.close()
    except Exception:
        enc.abort()
        raise
    return {"frames": n, "fps": FPS, "caption_box": caps.box()}


# ------------------------------------------------------------------ sound
def sound_plan(tl: Timeline, music_profile: str = "tiptoe", seed: str = "film") -> dict:
    """The mixer's plan for an edit. It is read from the film timeline (film.timeline), where every sound is an event
    anchored to the shot or action that makes it; this wrapper keeps the old call working."""
    from . import timeline as ftl
    return ftl.mix_plan(ftl.build(tl, music_profile=music_profile, music_seed=seed))


def render(tl: Timeline, workdir: Path, name: str = "film", progress=None, ft=None) -> dict:
    """Build the film timeline (unless given), save it, read it back, check it, and render picture and sound from the
    copy that was read back, so the saved file is exactly what was rendered."""
    from ..audio.mixer import render_mix
    from . import timeline as ftl
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    video = workdir / f"{name}_video.mp4"
    audio = workdir / f"{name}_mix.wav"
    final = workdir / f"{name}.mp4"
    tl_path = workdir / ("timeline.json" if name == "film" else f"{name}_timeline.json")
    ft = ft if ft is not None else ftl.build(tl)
    checksum = ftl.save(ft, tl_path)
    ft = ftl.load(tl_path)
    problems = ftl.validate(ft)
    if problems:
        raise ftl.TimelineError("the film timeline is inconsistent: " + "; ".join(problems[:8]))
    view = ftl.view(ft)
    drift = ftl.rebuild_differences(ft)
    if drift:
        raise ftl.TimelineError("the drawers would not follow the film timeline: " + "; ".join(drift[:8]))
    vr = render_video(view, video, progress, ft)
    plan = ftl.mix_plan(ft)
    ar = render_mix(plan, audio)
    mux(video, audio, final, duration=ftl.seconds(ft.duration))
    video.unlink(missing_ok=True)
    return {"path": str(final), "video": vr, "audio": ar, "sound_plan": plan,
            "timeline": {"path": str(tl_path), "checksum": checksum, "problems": problems, **ftl.summary(ft)}}
