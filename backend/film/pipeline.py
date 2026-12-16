"""Script + narration -> a checked film, a contact sheet and a report.

    make_film(title, segments, workdir)

segments: [{"id", "text", "path" (narration audio), "note" (the writer's picture note, optional)}] in order.
Nothing here publishes or writes to the database; the caller decides what to do with the report.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from PIL import Image, ImageDraw

from ..core.logging_setup import get_logger
from . import editor, planner, qc
from . import timeline as film_timeline
from .beats import make_beats, place_clips, shot_bounds, words_for
from .graphics import look_for
from .paint import Painter
from .shots import TIMES_OF_DAY, sanitize

log = get_logger("stickframe.film")
ENGINE_VERSION = "film-1.0.0"


def contact_sheet(tl: editor.Timeline, shot_frames: dict[str, Path], out: Path, cols: int = 4) -> Path:
    """Every shot's sample frame with its id, type, time and the words spoken over it."""
    from ..rendering.text import get_font
    by = {b.id: b for b in tl.beats}
    tw = 300
    th = int(tw * tl.H / tl.W)
    cap_h = 118
    rows = (len(tl.shots) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (tw + 16) + 16, rows * (th + cap_h + 16) + 16), (24, 24, 28))
    d = ImageDraw.Draw(sheet)
    f1, f2 = get_font("nunito", 19, 800), get_font("nunito", 16, 500)
    for i, s in enumerate(tl.shots):
        x, y = 16 + (i % cols) * (tw + 16), 16 + (i // cols) * (th + cap_h + 16)
        im = Image.open(shot_frames[s.id]).convert("RGB").resize((tw, th), Image.LANCZOS)
        sheet.paste(im, (x, y))
        src = "fallback" if s.source.startswith("fallback") else ("code" if s.kind == "code" else "painted")
        d.text((x, y + th + 4), f"{s.id}  {s.type}  {s.start:.1f}-{s.end:.1f}s  [{src}]", font=f1, fill=(240, 240, 240))
        words = " ".join(by[b].text for b in s.beat_ids)
        lines, cur = [], ""
        for w in words.split():
            if f2.getlength(cur + " " + w) > tw and cur:
                lines.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        lines.append(cur)
        for k, ln in enumerate(lines[:4]):
            d.text((x, y + th + 30 + k * 21), ln, font=f2, fill=(190, 190, 200))
    sheet.save(out, quality=88)
    return out


def make_film(title: str, segments: list[dict], workdir: Path, fmt: str = "short", use_model: bool = True,
              paint: bool = True, semantic_check: bool = True, seed: int = 4100, log_fn=None,
              fixed_plan: dict | None = None) -> dict:
    """fixed_plan: a plan written by hand (the same shape a model returns, with "place" and "time_of_day"); used for
    controlled comparisons, where only the shots under test change between two renders. It is sanitized like any plan."""
    t0 = time.time()
    say = log_fn or (lambda m: log.info(m))
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    W, H = (1080, 1920) if fmt == "short" else (1920, 1080)
    # 1. narration -> beats
    clips, end = place_clips(segments)
    words = words_for(clips)
    beats = make_beats(clips, words)
    say(f"{len(clips)} narration clips, {len(words)} words, {len(beats)} beats, {end:.1f}s")
    # 2. beats -> shots
    notes = {s["id"]: s.get("note", "") for s in segments}
    if fixed_plan:
        fshots, fnotes = sanitize(fixed_plan, [b.id for b in beats], {b.id: b.text for b in beats})
        pl = {"place": str(fixed_plan.get("place") or "a small home office")[:110],
              "time_of_day": fixed_plan.get("time_of_day") if fixed_plan.get("time_of_day") in TIMES_OF_DAY else "night",
              "shots": fshots, "notes": fnotes, "planner": "fixed plan", "raw": fixed_plan}
    else:
        pl = planner.plan(title, beats, notes, use_model=use_model)
    shots = pl["shots"]
    for s, (a, b) in zip(shots, shot_bounds(beats, [s.beat_ids for s in shots], end)):
        s.start, s.end = a, b
    say(f"plan by {pl['planner']}: {len(shots)} shots; place {pl['place']!r}, {pl['time_of_day']}")
    # 3. pictures
    look = look_for(pl["time_of_day"])
    pw, ph = (768, 1344) if fmt == "short" else (1344, 768)
    painter = Painter(workdir / "paint", pw, ph, seed, use_kaggle=paint, use_cloudflare=paint, log_fn=say)
    t_paint = time.time()
    painter.paint(shots, pl["place"], pl["time_of_day"], look.palette_words)
    paint_s = time.time() - t_paint
    # 4. edit
    tl = editor.Timeline(shots=shots, beats=beats, words=words, clips=clips, end=end, W=W, H=H, time_of_day=pl["time_of_day"])
    editor.prepare(tl, fmt)
    # Phase C: one film timeline holds every picture, caption, voice, music, ambience and sound event; the render reads
    # only the copy saved in timeline.json
    voices = {s["id"]: s["voice"] for s in segments if s.get("voice")}
    ft = film_timeline.build(tl, fmt, voices=voices or None, title=title, seed=seed)
    t_render = time.time()
    rr = editor.render(tl, workdir, "film", ft=ft)
    render_s = time.time() - t_render
    video = Path(rr["path"])
    # 5. checks
    fr = qc.frames(video, tl, workdir / "frames")
    results = qc.hard(tl, video, fr, rr["audio"], rr["video"]["caption_box"]) + qc.temporal(tl, rr["sound_plan"])
    vision_calls = 0
    if semantic_check:
        sem = qc.semantic(tl, fr)
        vision_calls = sum(len(s.checks.get("frame", {}).get("answers", [])) for s in shots)
        results += sem
    sheet = contact_sheet(tl, fr, workdir / "contact_sheet.jpg")
    report = {
        "engine": ENGINE_VERSION, "title": title, "video": str(video), "contact_sheet": str(sheet), "duration": end,
        "planner": pl["planner"], "place": pl["place"], "time_of_day": pl["time_of_day"], "plan_notes": pl["notes"],
        "beats": [b.to_dict() for b in beats], "shots": [s.to_dict() for s in shots], "checks": results,
        "summary": qc.summary(results), "painter": painter.stats,
        "resources": {"paint_s": round(paint_s, 1), "render_s": round(render_s, 1), "total_s": round(time.time() - t0, 1),
                      "frame_vision_answers": vision_calls, "painting_vision_checks": painter.stats.get("vision_calls", 0)},
        "audio": {k: rr["audio"].get(k) for k in ("integrated_lufs", "true_peak_dbtp", "voice_to_bed_db")},
        "raw_plan": pl["raw"], "timeline": rr["timeline"],
    }
    (workdir / "report.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    say(f"film done: {report['summary']}")
    return report


def replan(raw_plan: dict, beats, end: float):
    """Re-sanitize a saved or hand-corrected plan against the same beats (used when a check finds a planning fault)."""
    shots, notes = sanitize(raw_plan, [b.id for b in beats], {b.id: b.text for b in beats})
    for s, (a, b) in zip(shots, shot_bounds(beats, [s.beat_ids for s in shots], end)):
        s.start, s.end = a, b
    return shots, notes
