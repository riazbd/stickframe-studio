"""The film engine's render and sound plan exactly as they were before the film timeline (Phase C), frozen from commit
bb776ab (the code that made cut 8). Tests compare the timeline renderer with this, frame for frame and sample for
sample. Not used by the product."""
from __future__ import annotations

from pathlib import Path

from PIL import Image

from backend.film import graphics as g
from backend.film.editor import (FADE_IN, FADE_OUT, FPS, SFX_NAME, Captions as _NewCaptions, FrameEncoder, Timeline,
                                 VideoParams, _Pictures, frame_at, shot_at)
from backend.captions.engine import Cue, _cue_image  # noqa: F401  (used by the frozen caption drawer)
from backend.film.shots import Shot  # noqa: F401
from backend.film.editor import CAPTION_Y  # noqa: F401


class Captions(_NewCaptions):
    """The caption drawer as it was: the caption is chosen from the time of the frame."""

    def active(self, t: float) -> tuple[int, Cue] | None:
        for i, c in enumerate(self.tl.cues):
            if c.start - 0.04 <= t < c.end + 0.10:
                return i, c
        return None

    def draw(self, img: Image.Image, t: float, s: Shot) -> None:
        if s.type == "kinetic_text" or (s.kind == "paint" and not s.picture):
            return
        a = self.active(t)
        if not a:
            return
        i, c = a
        if i not in self.cache:
            self.cache[i] = _cue_image(c.text, "nunito", 800, self.px, "#FFFFFF", None, 0, (0, 3), (0, 0, 0, 140),
                                       int(self.tl.W * 0.84), 6, plate=(10, 12, 18, 178))
        im = self.cache[i]
        x = (self.tl.W - im.width) // 2
        y = int(self.tl.H * CAPTION_Y - im.height / 2)
        img.paste(im, (x, y), im)



def render_video_legacy(tl: Timeline, out: Path, progress=None) -> dict:
    look = g.look_for(tl.time_of_day)
    pics = _Pictures(tl.W, tl.H)
    bd_src = next((s.picture for s in tl.shots if s.kind == "paint" and s.picture and s.type in ("place_wide", "detail_insert")), None)
    backdrop = Image.open(bd_src).convert("RGB") if bd_src else None
    caps = Captions(tl)
    n = int(round(tl.end * FPS))
    enc = FrameEncoder(out, VideoParams(tl.W, tl.H, FPS, crf=18, preset="veryfast", threads=2))  # the dev box gives a render 1.2 GB; "medium" x264 alone took ~470 MB of it
    black = Image.new("RGB", (tl.W, tl.H), (0, 0, 0))
    try:
        for i in range(n):
            t = i / FPS
            s = shot_at(tl, t)
            img = frame_at(tl, s, t, pics, look, backdrop)
            caps.draw(img, t, s)
            if t < FADE_IN:
                img = Image.blend(black, img, g.ease(t / FADE_IN))
            elif t > tl.end - FADE_OUT:
                img = Image.blend(img, black, g.ease((t - (tl.end - FADE_OUT)) / FADE_OUT))
            enc.write(img)
            if progress and i % 60 == 0:
                progress(i / n)
        enc.close()
    except Exception:
        enc.abort()
        raise
    return {"frames": n, "fps": FPS, "caption_box": caps.box()}


# ------------------------------------------------------------------ sound
def sound_plan_legacy(tl: Timeline, music_profile: str = "tiptoe", seed: str = "film") -> dict:
    sfx: list[dict] = []

    def add(name: str, at: float, db: float, dur: float | None = None):
        item = {"sfx": name, "at": round(max(0.0, at), 3), "volume_db": db}
        if dur:
            item["duration"] = dur
        sfx.append(item)

    for i, s in enumerate(tl.shots):
        d = s.end - s.start
        if s.type == "screen_doc":
            last = -1.0
            for t, name in tl.tracks[s.id].sounds:
                if t - last < 0.055:      # a key every frame or two is enough; more sounds like rain
                    continue
                last = t
                add(SFX_NAME.get(name, name) if name != "click" else "click", s.start + t, -27 if name == "click" else -22, 0.12)
            if s.effect == "lid_close":
                add("thud_soft", s.start + 0.38 * d + max(0.4, 0.34 * d) * 0.92, -16)
        elif s.type == "phone_notify":
            for k, p in enumerate(g.phone_pulses(s, d)):
                add("phone_buzz", s.start + p, -20, 0.55)
                if k == 0 and s.sfx == "chime":
                    add("chime", s.start + p + 0.05, -22)
        elif s.type == "clock":
            for t in g.clock_ticks(s, d):
                add("clock_tick", s.start + t, -21, 0.2)
        elif s.sfx in SFX_NAME and s.sfx not in ("buzz", "tick", "click", "blip", "chime", "thud"):
            # a key, buzz, tick or thud is heard only over the thing that makes it (pilot 2: a UI blip over the end card)
            add(SFX_NAME[s.sfx], s.start + 0.05, -22)
        # a soft air movement on cuts into a painted shot from a code shot, so the change of world is heard
        if i > 0 and s.kind == "paint" and tl.shots[i - 1].kind == "code":
            add("whoosh_small", s.start - 0.12, -30)
    narr = [{"path": c["path"], "start": c["start"], "volume_db": 0.0} for c in tl.clips]
    return {"duration": round(tl.end, 3), "narration": narr,
            "music": {"profile": music_profile, "seed": seed, "volume_db": -19, "duck_db": -9, "fade_in": 1.5, "fade_out": 2.5},
            "ambience": [{"name": "amb_room_night" if tl.time_of_day != "day" else "amb_room_soft", "start": 0.0,
                          "duration": round(tl.end, 3), "volume_db": -33}],
            "sfx": sfx, "target_lufs": -14.0, "true_peak_db": -1.0}


