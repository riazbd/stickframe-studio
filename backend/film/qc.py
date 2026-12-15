"""Checks on a finished film. Three kinds, and any failure blocks:

hard      measured facts: shot lengths, variety, repeats, coverage, captions, safe area, encoding, loudness, black,
          frozen picture, fallbacks
temporal  the picture and sound arrive with the words: cuts against first words, sounds against the frames that show them
semantic  two free vision models look at one frame of every shot at full size and say whether it fits the words

No score is ever used as proof (audit F18); every result is a list of named checks with the evidence beside it.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
from PIL import Image

from ..rendering import encoder
from . import graphics as g
from . import vision
from .editor import Timeline, shot_words

MIN_SHOT, MAX_SHOT, LONG_SHOT = 1.0, 6.0, 4.6
SAFE_BOTTOM = 0.86      # Shorts: the title, buttons and progress bar cover the bottom ~14%
SAFE_SIDE = 0.05


def _check(name: str, ok: bool, detail: str = "", level: str = "fail") -> dict:
    return {"check": name, "ok": bool(ok), "level": "ok" if ok else level, "detail": detail}


def dhash(img: Image.Image, size: int = 12) -> int:
    a = np.asarray(img.convert("L").resize((size + 1, size + 1), Image.BILINEAR), dtype=np.int16)
    bits = np.concatenate([(a[:-1, 1:] > a[:-1, :-1]).flatten(), (a[1:, :-1] > a[:-1, :-1]).flatten()])
    return int("".join("1" if b else "0" for b in bits), 2)


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def sample_time(tl: Timeline, s) -> float:
    """The moment that best shows a shot: late enough that its typing, banner or clock change has happened."""
    d = s.end - s.start
    k = {"screen_doc": 0.80, "phone_notify": 0.45, "clock": 0.85, "kinetic_text": 0.90, "compare": 0.70}.get(s.type, 0.55)
    from .editor import FADE_OUT
    return min(s.end - 1 / 30, s.start + d * k, tl.end - FADE_OUT - 0.15)


def frames(video: Path, tl: Timeline, out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    res = {}
    for s in tl.shots:
        p = out_dir / f"{s.id}.png"
        encoder.extract_frame(video, sample_time(tl, s), p)
        res[s.id] = p
    return res


# ------------------------------------------------------------------ hard
def hard(tl: Timeline, video: Path, shot_frames: dict[str, Path], audio_report: dict, caption_box: tuple) -> list[dict]:
    out = []
    W, H = tl.W, tl.H
    # lengths
    short = [f"{s.id} {s.end - s.start:.2f}s" for s in tl.shots if s.end - s.start < MIN_SHOT]
    long_ = [f"{s.id} {s.end - s.start:.2f}s" for s in tl.shots if s.end - s.start > MAX_SHOT]
    out.append(_check("shot lengths within 1.0 to 6.0 s", not short and not long_, ", ".join(short + long_) or
                      f"{min(s.end - s.start for s in tl.shots):.2f} to {max(s.end - s.start for s in tl.shots):.2f} s"))
    slow = [f"{s.id} {s.end - s.start:.1f}s" for s in tl.shots if s.end - s.start > LONG_SHOT and s.kind == "paint" and s.camera == "still"]
    out.append(_check("no long still painted shot", not slow, ", ".join(slow), "warn"))
    # variety
    key = lambda s: (s.type, s.frame if s.type == "screen_doc" else "")  # noqa: E731
    runs = [tl.shots[i].id for i in range(2, len(tl.shots)) if key(tl.shots[i]) == key(tl.shots[i - 1]) == key(tl.shots[i - 2])]
    out.append(_check("no three same shots in a row", not runs, ", ".join(runs)))
    types = {s.type for s in tl.shots}
    out.append(_check("at least four shot types", len(types) >= min(4, len(tl.shots)), ", ".join(sorted(types))))
    # repeats: neighbouring shots must look different (a cut nobody can see is a jump)
    hashes = {sid: dhash(Image.open(p)) for sid, p in shot_frames.items()}
    same = []
    for a, b in zip(tl.shots, tl.shots[1:]):
        dist = hamming(hashes[a.id], hashes[b.id])
        if dist < 24:
            same.append(f"{a.id}/{b.id} differ by {dist}")
    out.append(_check("neighbouring shots look different", not same, ", ".join(same) or "all differ"))
    uses = [(s.picture, tuple(s.checks.get("crop") or ())) for s in tl.shots if s.picture]
    dup = len(uses) - len(set(uses))
    out.append(_check("a painting is shown at most once in the same framing", dup == 0, f"{dup} repeated" if dup else ""))
    # coverage
    beat_ids = [b for s in tl.shots for b in s.beat_ids]
    out.append(_check("every beat has exactly one shot", sorted(beat_ids) == sorted(b.id for b in tl.beats)
                      and len(beat_ids) == len(set(beat_ids)), f"{len(beat_ids)} of {len(tl.beats)}"))
    out.append(_check("shots cover the whole film without gaps",
                      tl.shots[0].start == 0 and all(abs(a.end - b.start) < 1e-6 for a, b in zip(tl.shots, tl.shots[1:]))
                      and abs(tl.shots[-1].end - tl.end) < 1e-6, ""))
    # captions
    said = [w for w in tl.words]
    in_cues = sum(len(c.words) for c in tl.cues)
    out.append(_check("every spoken word is in a caption", in_cues == len(said), f"{in_cues} of {len(said)} words"))
    x0, y0, x1, y1 = caption_box
    out.append(_check("captions inside the safe area", y1 <= H * SAFE_BOTTOM and x0 >= W * SAFE_SIDE and x1 <= W * (1 - SAFE_SIDE),
                      f"caption box {caption_box} in {W}x{H}"))
    # fallbacks
    painted = [s for s in tl.shots if s.kind == "paint"]
    cards = [s.id for s in painted if not s.picture]
    out.append(_check("painted shots have a passing picture (at most a third fall back)", len(cards) <= len(painted) / 3,
                      f"{len(cards)} of {len(painted)} fell back to text cards: {', '.join(cards)}" if cards else f"{len(painted)} painted"))
    unchecked = [s.id for s in painted if s.picture and s.checks.get("painting", {}).get("unchecked")]
    out.append(_check("every painting was checked by a vision model", not unchecked, ", ".join(unchecked)))
    # encoding
    pr = encoder.probe_summary(video)
    v, a = pr.get("video") or {}, pr.get("audio") or {}
    tech = (v.get("codec") == "h264" and v.get("width") == W and v.get("height") == H and v.get("pix_fmt") == "yuv420p"
            and abs((v.get("fps") or 0) - 30) < 0.01 and a.get("codec") == "aac" and a.get("sample_rate") == 48000
            and a.get("channels") == 2 and abs(pr["duration"] - tl.end) < 0.25)
    out.append(_check("encoding: H.264 yuv420p 30 fps, AAC 48 kHz stereo, right size and length", tech,
                      f"{v.get('codec')} {v.get('width')}x{v.get('height')} {v.get('pix_fmt')} {v.get('fps')} fps; "
                      f"{a.get('codec')} {a.get('sample_rate')} Hz {a.get('channels')} ch; {pr['duration']:.2f}s of {tl.end:.2f}s"))
    lufs, tp = audio_report.get("integrated_lufs"), audio_report.get("true_peak_dbtp")
    out.append(_check("loudness -14 LUFS (plus or minus 1), true peak at most -1 dBTP",
                      lufs is not None and abs(lufs + 14) <= 1 and tp is not None and tp <= -1.0, f"{lufs} LUFS, {tp} dBTP"))
    vb = audio_report.get("voice_to_bed_db")
    out.append(_check("narration clearly above music and room (at least 10 dB)", vb is None or vb >= 10, f"{vb} dB"))
    # black and frozen picture (the planned dark shots are allowed to be dark)
    dark_ok = [(s.start, s.end) for s in tl.shots if s.dark or s.effect in ("lid_close", "eyes_close")]
    blacks = [b for b in encoder.detect(video, "black")
              if b.get("start", 0) > 0.6 and b.get("end", 0) < tl.end - 1.2
              and not any(st - 0.2 <= b["start"] and b.get("end", 0) <= en + 0.6 for st, en in dark_ok)]
    out.append(_check("no unplanned black picture", not blacks, str(blacks)))
    frozen = encoder.detect(video, "freeze")
    out.append(_check("no frozen picture longer than 3.2 s", not frozen, str(frozen)))
    return out


# ------------------------------------------------------------------ temporal
def temporal(tl: Timeline, sound_plan: dict) -> list[dict]:
    out = []
    by = {b.id: b for b in tl.beats}
    late, early = [], []
    for s in tl.shots[1:]:
        w0 = by[s.beat_ids[0]].start
        if s.start > w0 + 0.02:
            late.append(f"{s.id} cuts {s.start - w0:.2f}s after its first word")
        if s.start < w0 - 0.6:
            early.append(f"{s.id} cuts {w0 - s.start:.2f}s before its first word")
    out.append(_check("every cut lands just before its first word (0 to 0.6 s)", not late and not early, "; ".join(late + early)))
    spill = []
    for s in tl.shots:
        last = by[s.beat_ids[-1]].end
        if last > s.end + 0.15:
            spill.append(f"{s.id} words run {last - s.end:.2f}s past its cut")
    out.append(_check("a shot's words end before the next cut", not spill, "; ".join(spill)))
    clips = sorted(tl.clips, key=lambda c: c["start"])
    overlap = [c["segment_id"] for a, c in zip(clips, clips[1:]) if a["start"] + a["duration"] > c["start"] + 0.01]
    out.append(_check("narration clips never overlap", not overlap, ", ".join(overlap)))
    # sounds belong to the shot that shows them
    stray = []
    for x in sound_plan.get("sfx", []):
        if x["sfx"] in ("click", "ui_blip", "phone_buzz", "clock_tick", "chime", "thud_soft"):
            s = next((s for s in tl.shots if s.start - 0.01 <= x["at"] < s.end), None)
            want = {"click": "screen_doc", "ui_blip": "screen_doc", "thud_soft": "screen_doc", "phone_buzz": "phone_notify",
                    "chime": "phone_notify", "clock_tick": "clock"}[x["sfx"]]
            if not s or s.type != want:
                stray.append(f"{x['sfx']} at {x['at']:.2f}s")
    out.append(_check("every key, buzz and tick sound happens over the shot that shows it", not stray, ", ".join(stray[:8])))
    cue_off = [f"{c.text[:20]!r} {abs(c.start - c.words[0].start):.2f}s" for c in tl.cues if c.words and abs(c.start - c.words[0].start) > 0.15]
    out.append(_check("captions start with their first word (within 0.15 s)", not cue_off, "; ".join(cue_off[:5])))
    return out


# ------------------------------------------------------------------ semantic
def intended(s, tl: Timeline) -> tuple[str, str]:
    """(what the shot is meant to show, the exact words on screen if any) at its sample time."""
    if s.type == "screen_doc":
        if s.dark:
            return "a closed laptop in the dark with a faint glow where the cursor blinks", ""
        u = sample_time(tl, s) - s.start
        text, sel = tl.tracks[s.id].at(u)
        what = "a laptop screen with a nearly empty document" + (f" where the text reads '{text}'" if text else ", and a blinking cursor")
        if sel:
            what += ", highlighted"
        if s.effect == "lid_close":
            what = "a laptop whose lid is closing, the screen going dark"
            text = ""
        return what + (" (close up on the line)" if s.frame == "close" else ""), text
    if s.type == "phone_notify":
        return "a phone lying on a desk at night, its screen lit by a notification", ""
    if s.type == "clock":
        val, _ = g.clock_value(s, sample_time(tl, s) - s.start, s.end - s.start)
        return f"a digital clock showing {val}", val
    if s.type == "compare":
        return f"two labelled lanes: '{s.left}' with a {s.left_pattern} line and '{s.right}' with a {s.right_pattern} line", f"{s.left} {s.right}"
    if s.type == "figure":
        from . import figure
        u = sample_time(tl, s) - s.start
        return figure.describe(figure.state_at(s, u, shot_words(tl, s)).pose), ""
    if s.type == "kinetic_text" or (s.kind == "paint" and not s.picture):
        u = sample_time(tl, s) - s.start   # the words come up as they are spoken: only those out by the sample
        words = " ".join(w for w, t in shot_words(tl, s) if t <= u + 0.05)
        return "the narrator's words in large type", words.upper()
    return s.subject, ""


def _norm(s: str) -> list[str]:
    return re.findall(r"[a-z0-9:]+", (s or "").lower())


def semantic(tl: Timeline, shot_frames: dict[str, Path], ask=vision.ask) -> list[dict]:
    out = []
    by = {b.id: b for b in tl.beats}
    for s in tl.shots:
        spoken = " ".join(by[b].text for b in s.beat_ids)
        what, words = intended(s, tl)
        img = Image.open(shot_frames[s.id]).convert("RGB")
        ans = ask(img, vision.frame_prompt(spoken, what, words), vision.FRAME_KEYS, want=2)
        s.checks["frame"] = {"answers": ans, "intended": what}
        if not ans:
            out.append(_check(f"{s.id} fits the words ({s.type})", False, "no free vision model answered: not verified", "unchecked"))
            continue
        why = []
        for a in ans:
            if not a["matches"]:
                why.append(f"{a['model']}: does not fit")
            if not a["readable"]:
                why.append(f"{a['model']}: words not readable")
            if a["defect"]:
                why.append(f"{a['model']}: defect")
            if words and "words" in a:
                want, got = set(_norm(words)), set(_norm(a["words"]))
                if want and len(want & got) < max(1, int(len(want) * 0.6)):
                    why.append(f"{a['model']}: read {a['words'][:40]!r}, expected {words[:40]!r}")
        out.append(_check(f"{s.id} fits the words ({s.type})", not why,
                          "; ".join(why) or f"{len(ans)} model(s) agree: {what[:80]}"))
    return out


def summary(results: list[dict]) -> dict:
    fails = [r for r in results if r["level"] == "fail"]
    unchecked = [r for r in results if r["level"] == "unchecked"]
    warns = [r for r in results if r["level"] == "warn"]
    return {"passed": not fails and not unchecked, "fails": len(fails), "unchecked": len(unchecked), "warnings": len(warns),
            "total": len(results)}
