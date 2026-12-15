"""Episode render pipeline (deterministic, resumable, cancellable).

Stages: timeline -> captions -> audio mix -> scene segments (checkpointed by content hash)
-> concat -> mux -> probe/validate.

Each scene is encoded to its own MP4 segment named by a hash of everything that affects its
pixels (scene JSON, style id+version, size, fps, frame range, caption cues in range, renderer
version). A resumed or re-run job reuses every segment whose hash and file checksum match, so
only changed scenes are re-rendered.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ..animation.timeline import build_timeline
from ..audio import lipsync, mixer
from ..captions.engine import CaptionDrawer, build_captions, glyph_report, to_srt, to_vtt
from ..config.settings import FORMATS
from ..core.ids import sha256_file, sha256_json
from ..core.logging_setup import get_logger
from ..styles.registry import get_style
from . import brand, encoder, frame_check, treatment, weather
from .compositor import SceneRenderer

log = get_logger("pipeline")
RENDERER_VERSION = "1.0.123"
OPENING_SECONDS = 20.0


class RenderCancelled(Exception):
    pass


@dataclass
class Hooks:
    progress: Callable[[str, float, str], None] = lambda stage, frac, detail="": None
    check: Callable[[], None] = lambda: None  # raises RenderCancelled; blocks while paused
    checkpoint_get: Callable[[str], dict | None] = lambda key: None
    checkpoint_put: Callable[[str, dict], None] = lambda key, data: None


@dataclass
class RenderRequest:
    project_id: str
    style_id: str
    fmt: str
    scenes: list[dict]
    segments: dict[str, dict]               # id -> {text, path, duration, estimated_duration, lead_pad, gap_after, source, volume_db}
    out_dir: Path
    mode: str = "final"                      # final | preview | opening
    burn_captions: bool = True
    music: dict | None = None                # overrides the style music profile {enabled, profile, volume_db, duck_db, path}
    extra_tracks: list[dict] = field(default_factory=list)  # AudioTrack rows: kind music/sfx/ambience
    auto_sfx: bool = True
    auto_ambience: bool = True
    crf: int = 20
    preset: str = "veryfast"
    preview_scale: float = 0.4444
    audio_bitrate: str = "192k"
    cache_dir: Path | None = None
    segments_dir: Path | None = None         # shared per project so identical scenes are reused across jobs
    style_variant: str = ""                  # the project's style variant ("" = the style's default)
    treatment: dict | None = None            # this video's own look: grade, caption look, camera (treatment.py)
    bumpers: bool = False                    # the channel's intro (long, after the hook) or outro (Short): brand.py


def _scale_for(req: RenderRequest) -> float:
    return req.preview_scale if req.mode == "preview" else 1.0


def _mouth_sig(track, s0: float, dur: float) -> list:
    """The lip-sync cues inside one scene, so a re-voiced line re-renders the scene it falls in."""
    if track is None:
        return []
    return [(round(t, 3), sh) for t, sh in zip(track.times, track.shapes) if s0 - 1.0 <= t <= s0 + dur]


def plan_audio(req: RenderRequest, tl, end_time: float) -> dict:
    style = get_style(req.style_id, req.style_variant)
    narration = []
    for p in tl.placements:
        seg = req.segments.get(p.segment_id) or {}
        if seg.get("path") and Path(seg["path"]).exists() and p.start < end_time:
            narration.append({"path": seg["path"], "start": p.start, "volume_db": float(seg.get("volume_db", 0) or 0),
                              "segment_id": p.segment_id})
    prof = dict(style.music_profile(tl.scenes))
    music = {"enabled": True, "profile": prof["profile"], "volume_db": prof["volume_db"], "duck_db": prof["duck_db"],
             "fade_in": prof.get("fade_in", 1.0), "fade_out": prof.get("fade_out", 2.0), "seed": req.project_id}
    if req.music:
        music.update({k: v for k, v in req.music.items() if v is not None})
    ambience, sfx = [], []
    for sc in tl.scenes:
        s0 = sc["_start"]
        if s0 >= end_time:
            break
        d = min(sc["duration"], end_time - s0)
        if req.auto_ambience:
            tmpl = sc.get("background", {}).get("template", "blank")
            name, vol = style.ambience_for(tmpl, sc.get("background") or {})
            last = next((a for a in reversed(ambience) if not a.get("weather")), None)
            if last and last["name"] == name and abs(last["start"] + last["duration"] - s0) < 1e-3:
                last["duration"] += d
            else:
                ambience.append({"name": name, "start": s0, "duration": d, "volume_db": vol, "fade_in": 0.4, "fade_out": 0.4,
                                 "duck": True, "scene_id": sc["scene_id"]})
            wx = (sc.get("background") or {}).get("weather")
            if wx in weather.SOUND:
                from .sets import EXTERIORS
                wname, wvol = weather.SOUND[wx]
                outdoor = tmpl in EXTERIORS
                wvol += 0.0 if outdoor else weather.INDOOR_DB
                prev = next((a for a in reversed(ambience) if a.get("weather")), None)
                if prev and prev["name"] == wname and prev["volume_db"] == wvol and abs(prev["start"] + prev["duration"] - s0) < 1e-3:
                    prev["duration"] += d
                else:
                    ambience.append({"name": wname, "start": s0, "duration": d, "volume_db": wvol, "fade_in": 1.0,
                                     "fade_out": 1.0, "duck": True, "scene_id": sc["scene_id"], "weather": wx})
        cues = list(sc.get("audio_cues", []))
        if req.auto_ambience and (sc.get("background") or {}).get("weather") == "storm":
            from .sets import EXTERIORS
            cues += weather.thunder_cues(str(sc.get("scene_id", "scene")), d,
                                         (sc.get("background") or {}).get("template") in EXTERIORS)
        if req.auto_sfx:
            have = {c.get("event_id") for c in cues if c.get("event_id")}
            cues += [c for c in style.sound_plan(sc, s0, req.fmt) if c.get("event_id") not in have]
        for c in cues:
            at = s0 + float(c.get("at", 0))
            if at < end_time:
                sfx.append({"sfx": c["sfx"], "at": at, "volume_db": float(c.get("volume_db", -18)), "duration": c.get("duration"),
                            "reason": c.get("reason"), "scene_id": sc["scene_id"]})
    for tr in req.extra_tracks:
        if tr.get("muted"):
            continue
        kind = tr.get("kind")
        src = tr.get("source") or {}
        if kind == "music":
            music.update({"path": src.get("path"), "profile": src.get("profile", music["profile"]),
                          "volume_db": tr.get("volume_db", music["volume_db"])})
        elif kind == "ambience":
            ambience.append({"name": src.get("name"), "path": src.get("path"), "start": float(tr.get("start", 0)),
                             "duration": float(tr.get("duration") or (end_time - float(tr.get("start", 0)))),
                             "volume_db": float(tr.get("volume_db", -32)), "duck": bool(tr.get("duck", True))})
        elif kind == "sfx":
            sfx.append({"sfx": src.get("name"), "path": src.get("path"), "at": float(tr.get("start", 0)),
                        "volume_db": float(tr.get("volume_db", -18)), "duration": tr.get("duration")})
    return {"duration": end_time, "narration": narration, "music": music, "ambience": ambience, "sfx": sfx,
            "target_lufs": -14.0, "true_peak_db": -1.0}


def _apply_transition(img, t: float, sc: dict, prev: dict | None, nxt: dict | None):
    """Dip transitions computed inside each scene so segments stay independent."""
    from PIL import Image
    dur = sc["duration"]
    amt = 0.0
    color = None
    tin = (prev or {}).get("transition", {}) if prev else {}
    tout = sc.get("transition", {}) if nxt else {}
    if tin and tin.get("type") in ("fade", "dip_black", "dip_white", "wipe"):
        half = max(0.05, float(tin.get("duration", 0.3)) / 2)
        if t < half:
            amt = max(amt, 1 - t / half)
            color = (255, 255, 255) if tin.get("type") == "dip_white" else (0, 0, 0)
            if tin.get("type") == "wipe":
                color = None
                w = int(img.width * (t / half))
                cover = Image.new("RGB", (img.width - w, img.height), (0, 0, 0))
                img.paste(cover, (w, 0))
                return img
    if tout and tout.get("type") in ("fade", "dip_black", "dip_white"):
        half = max(0.05, float(tout.get("duration", 0.3)) / 2)
        if t > dur - half:
            amt = max(amt, 1 - (dur - t) / half)
            color = (255, 255, 255) if tout.get("type") == "dip_white" else (0, 0, 0)
    if amt > 0.001 and color is not None:
        img = Image.blend(img, Image.new("RGB", img.size, color), min(1.0, amt))
    return img


def episode_timeline(req: RenderRequest, style=None, spec=None):
    """Timeline as rendered: scenes retimed to the measured narration, linked, then re-densified.
    Retiming stretches event starts but not their lengths, so still windows grow; QC must measure these same scenes."""
    style = style or get_style(req.style_id, req.style_variant)
    spec = spec or FORMATS[req.fmt]
    tl = build_timeline(req.scenes, req.segments, spec)
    for sc in tl.scenes:
        style.ensure_motion_density(sc, req.fmt)
        fill_measured_gaps(sc, req.style_id, req.fmt)
    return tl


_GAP_ACTIONS = ("react", "step_back", "shrug")
_SEATED_GAP_ACTIONS = ("react", "look", "nod")


def fill_measured_gaps(sc: dict, style_id: str, fmt: str, rounds: int = 6) -> dict:
    """The planners count events as motion; QC measures the compiled animation, where a clock flip or a glow
    can move almost nothing. Measure with QC's own ruler and add a clearly visible local action into any
    window that is still too long, until the scene passes."""
    from ..quality.technical import compiled_motion
    dur = float(sc.get("duration") or 0)
    evs = sc.setdefault("animation_events", [])
    for i in range(rounds):
        m = compiled_motion([sc], style_id, fmt)[0]
        if m["passed"]:
            break
        a, b = m["window"]
        t = round(min(max(0.0, dur - 0.9), a + min(m["limit_s"] * 0.6, max(0.3, (b - a) / 2))), 2)
        seen = _on_screen_at(sc, style_id, fmt, t)
        cands = [("char", c) for c in sc.get("characters", []) if c.get("ref") in seen]
        cands += [("prop", p) for p in sc.get("props", []) if p.get("ref") in seen and not p.get("held_by")]
        cands += [("light", lt) for lt in sc.get("lights", [])]
        if not cands:
            # nobody and nothing on screen to move (a place shot): a light drifts across it, as from a passing
            # car or a lamp swaying, rather than the whole video failing the still-picture check
            lt = {"ref": f"gap_light_{i}", "kind": "point", "x": 0.3, "y": 0.35, "radius": 0.32, "intensity": 0.7,
                  "color": "#ffd9a0", "on": True}
            sc.setdefault("lights", []).append(lt)
            cands = [("light", lt)]
        kind, obj = cands[i % len(cands)]
        if kind == "char":
            acts = _SEATED_GAP_ACTIONS if obj.get("in_vehicle") else _GAP_ACTIONS  # a driver stays in the seat
            ev = {"action": acts[i % len(acts)], "target": obj["ref"], "params": {}, "duration": 0.8}
        elif kind == "prop":
            ev = {"action": "prop_shake" if i % 2 == 0 else "prop_bounce", "target": obj["ref"], "params": {}, "duration": 0.7}
        else:
            ev = {"action": "light_move", "target": obj["ref"], "params": {"dx": 0.06 if i % 2 else -0.06, "dangle": 14},
                  "duration": 1.0}
        ev.update(id=f"gap_{len(evs)}", start=t, ease="ease_in_out", intent="auto: measured still window filled")
        evs.append(ev)
        evs.sort(key=lambda e: e.get("start", 0))
    return sc


def _on_screen_at(sc: dict, style_id: str, fmt: str, t: float) -> set[str]:
    """Refs of the people and props actually visible at time t (someone who walked out is not a candidate)."""
    from ..animation.scene_runtime import SceneRuntime
    spec = FORMATS[fmt]
    try:
        rt = SceneRuntime(sc, get_style(style_id), fmt, spec.width, spec.height, spec.fps)
        out = {r for r, ch in rt.chars.items() if ch.state(t, include_ik=False).opacity > 0.5}
        out |= {r for r, pr in rt.props.items() if pr.state(t).opacity > 0.5}
        return out
    except Exception:  # noqa: BLE001 - fall back to the scene's own visible flags
        return {x.get("ref") for k in ("characters", "props") for x in sc.get(k, []) or [] if x.get("visible", True)}


def render_episode(req: RenderRequest, hooks: Hooks | None = None) -> dict:
    hooks = hooks or Hooks()
    t_start = time.perf_counter()
    style = get_style(req.style_id, req.style_variant)
    spec = FORMATS[req.fmt]
    out_dir = Path(req.out_dir)
    seg_dir = Path(req.segments_dir) if req.segments_dir else out_dir / "segments"
    seg_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    hooks.progress("timeline", 0.0, "Building timeline from narration")
    tl = episode_timeline(req, style, spec)
    end_time = tl.duration if req.mode != "opening" else min(OPENING_SECONDS, tl.duration)
    synthetic = any((req.segments.get(p.segment_id) or {}).get("source") == "synthetic-test" for p in tl.placements)
    missing_audio = [p.segment_id for p in tl.placements if not p.measured]

    # captions -------------------------------------------------------------------
    hooks.check()
    disabled = [(sc["_start"], sc["_start"] + sc["duration"]) for sc in tl.scenes if not sc.get("caption", {}).get("enabled", True)]
    cues = build_captions(tl.placements, req.segments, req.fmt, disabled)
    cues = [c for c in cues if c.start < end_time]
    look = treatment.valid(req.treatment)
    cs = treatment.caption_style(style.caption_style(req.fmt, spec.width, spec.height), (look or {}).get("captions"),
                                 req.fmt, spec.width, spec.height)
    missing_glyphs = glyph_report(cues, cs.font)
    (out_dir / "captions.srt").write_text(to_srt(cues), encoding="utf-8")
    (out_dir / "captions.vtt").write_text(to_vtt(cues), encoding="utf-8")
    (out_dir / "captions.json").write_text(json.dumps([c.to_dict() for c in cues], indent=1), encoding="utf-8")
    (out_dir / "timeline.json").write_text(json.dumps(tl.to_dict(), indent=1), encoding="utf-8")

    # audio ----------------------------------------------------------------------------
    hooks.progress("audio", 0.02, "Mixing narration, music, ambience and effects")
    hooks.check()
    plan = plan_audio(req, tl, end_time)
    plan_hash = sha256_json({k: v for k, v in plan.items()})[:16]
    mix_path = out_dir / f"mix_{plan_hash}.wav"
    mix_report_path = out_dir / f"mix_{plan_hash}.json"
    if mix_path.exists() and mix_report_path.exists():
        mix_report = json.loads(mix_report_path.read_text(encoding="utf-8"))
    else:
        mix_report = mixer.render_mix(plan, mix_path, stems_dir=out_dir / "stems" if req.mode == "final" else None,
                                      cache_dir=req.cache_dir)
        mix_report_path.write_text(json.dumps(mix_report, indent=1), encoding="utf-8")
    (out_dir / "audio_plan.json").write_text(json.dumps(plan, indent=1, default=str), encoding="utf-8")
    # lip sync: every talking character's mouth follows the narration's words and voice
    mouth = None
    try:
        mouth = lipsync.episode_track(plan.get("narration") or [],
                                      {sid: (seg or {}).get("text", "") for sid, seg in req.segments.items()},
                                      Path(req.cache_dir) if req.cache_dir else None)
    except Exception:  # noqa: BLE001 - without a track the mouths fall back to the voice-level flap
        mouth = None

    # video segments ------------------------------------------------------------------------
    scale = _scale_for(req)
    out_w = int(round(spec.width * scale)) // 2 * 2
    fps = spec.fps
    crf = req.crf if req.mode != "preview" else 28
    preset = req.preset if req.mode != "preview" else "ultrafast"
    drawer = CaptionDrawer(cues, style, req.fmt, spec.width, spec.height, caption_style=cs) if req.burn_captions else None
    total_frames = int(round(end_time * fps))
    done_frames = 0
    segments: list[Path] = []
    seg_starts: list[float] = []
    scene_stats = []
    scenes = tl.scenes
    # every scene's layout is measured and repaired before its frames are drawn, then the film's end pictures are
    # compared so no pose repeats too often (frame_check, 2026-12-13)
    frame_report: list[dict] = []
    hooks.progress("render", 0.0, "Checking every scene's layout")
    for idx, sc in enumerate(scenes):
        if sc["_start"] >= end_time - 1e-6:
            break
        hooks.check()
        sc, made, left = frame_check.repair(sc, style, req.fmt, spec.width, spec.height)
        scenes[idx] = sc
        if made or left:
            frame_report.append({"scene_id": sc.get("scene_id"), "repaired": made,
                                 "left": [{"code": i["code"], "message": i["message"]} for i in left]})
    shown = [sc for sc in scenes if sc["_start"] < end_time - 1e-6]
    varied, film_report = frame_check.vary_film(shown, style, req.fmt, spec.width, spec.height)
    scenes[:len(varied)] = varied
    for v in film_report:
        frame_report.append({"scene_id": v["scene_id"], "repaired": [f"pose_varied:{v['gesture']}"] if v["gesture"] else [],
                             "left": [] if v["gesture"] else [{"code": "same_pose", "message": f"{v['scene_id']}: ends in the same pose as {v['like']}"}]})
    for idx, sc in enumerate(scenes):
        s0 = sc["_start"]
        if s0 >= end_time - 1e-6:
            break
        f0 = int(round(s0 * fps))
        f1 = min(int(round((s0 + sc["duration"]) * fps)), total_frames)
        nfr = f1 - f0
        if nfr <= 0:
            continue
        cue_sig = [c.to_dict() for c in cues if c.end > s0 and c.start < s0 + sc["duration"]] if drawer else []
        if look:
            sc["treatment"] = dict(look, seed=req.project_id)   # the scene's hash, so a new look re-draws it
        clean = {k: v for k, v in sc.items() if not k.startswith("_")}
        h = sha256_json({"scene": clean, "style": [style.info.id, style.info.version, style.variant], "w": out_w, "fps": fps, "f0": f0, "n": nfr,
                         "cues": cue_sig, "mouth": _mouth_sig(mouth, s0, sc["duration"]), "crf": crf, "preset": preset, "rv": RENDERER_VERSION,
                         "prev_tr": (scenes[idx - 1].get("transition") if idx > 0 else None), "has_next": idx + 1 < len(scenes)})[:20]
        key = sc["scene_id"]
        seg_path = seg_dir / f"{key}_{h}.mp4"
        cp = hooks.checkpoint_get(key)
        cands = cp if isinstance(cp, list) else ([cp] if cp else [])
        hit = None
        for c in cands:
            cpath = Path(c.get("path", ""))
            if c.get("scene_hash") == h and cpath.exists() and c.get("sha256") == sha256_file(cpath):
                hit = cpath
                break
        if hit is not None:
            if hit != seg_path:
                hooks.checkpoint_put(key, {"scene_hash": h, "path": str(hit), "sha256": sha256_file(hit), "frames": nfr})
            segments.append(hit)
            seg_starts.append(s0)
            done_frames += nfr
            scene_stats.append({"scene_id": key, "frames": nfr, "reused": True})
            hooks.progress("render", done_frames / max(1, total_frames), f"{key} reused from checkpoint")
            continue
        hooks.check()
        r = SceneRenderer(sc, style, req.fmt, out_w=out_w, fps=fps, scene_start=s0, caption_drawer=drawer,
                          preview=req.mode == "preview", mouth=mouth)
        enc = encoder.FrameEncoder(seg_path.with_suffix(".part.mp4"), encoder.VideoParams(r.out_w, r.out_h, fps, crf, preset))
        t_sc = time.perf_counter()
        prev = scenes[idx - 1] if idx > 0 else None
        nxt = scenes[idx + 1] if idx + 1 < len(scenes) else None
        try:
            for i in range(nfr):
                if i % 15 == 0:
                    hooks.check()
                t = i / fps
                img = r.render(t, f0 + i)
                img = _apply_transition(img, t, sc, prev, nxt)
                enc.write(img)
                done_frames += 1
                if i % 10 == 0:
                    hooks.progress("render", done_frames / max(1, total_frames), f"{key} frame {i + 1}/{nfr}")
            enc.close()
        except BaseException:
            enc.abort()
            raise
        seg_path.unlink(missing_ok=True)
        Path(enc.out_path).replace(seg_path)
        sha = sha256_file(seg_path)
        hooks.checkpoint_put(key, {"scene_hash": h, "path": str(seg_path), "sha256": sha, "frames": nfr})
        el = time.perf_counter() - t_sc
        scene_stats.append({"scene_id": key, "frames": nfr, "reused": False, "seconds": round(el, 2),
                            "ms_per_frame": round(el * 1000 / nfr, 1)})
        segments.append(seg_path)
        seg_starts.append(s0)

    # the channel's bumper: the logo intro after a long video's hook, the outro at the end of a Short ------------------
    brand_info = None
    total_time = end_time
    tl_dict = tl.to_dict()
    cl = brand.clip_for(req.fmt) if req.bumpers and req.mode == "final" else None
    if cl:
        hooks.progress("assemble", 0.96, "Adding the channel's " + cl[0])
        kind, cpath = cl
        at = brand.intro_at([s for s in seg_starts if s > 1e-6]) if kind == "intro" else end_time
        if at is not None:
            out_h = int(round(spec.height * scale)) // 2 * 2
            bseg = brand.segment(cpath, out_w, out_h, fps, crf, preset, Path(req.cache_dir) if req.cache_dir else seg_dir)
            bsec = brand.duration(bseg)
            idx = next((i for i, s in enumerate(seg_starts) if s >= at - 1e-6), len(segments))
            segments.insert(idx, bseg)
            mix_path = brand.splice_audio(mix_path, cpath, at, bsec, out_dir / f"{mix_path.stem}_brand.wav")
            total_time = end_time + bsec
            cues = brand.shift_cues(cues, at, bsec)
            (out_dir / "captions.srt").write_text(to_srt(cues), encoding="utf-8")
            (out_dir / "captions.vtt").write_text(to_vtt(cues), encoding="utf-8")
            (out_dir / "captions.json").write_text(json.dumps([c.to_dict() for c in cues], indent=1), encoding="utf-8")
            tl_dict = brand.shift_timeline(tl_dict, at, bsec)
            (out_dir / "timeline.json").write_text(json.dumps(tl_dict, indent=1), encoding="utf-8")
            brand_info = {"kind": kind, "at": round(at, 3), "seconds": round(bsec, 3)}

    # assemble ------------------------------------------------------------------------------
    hooks.check()
    hooks.progress("assemble", 0.97, "Joining scenes and muxing audio")
    video_only = out_dir / "video_noaudio.mp4"
    encoder.concat_segments(segments, video_only)
    name = {"final": "final.mp4", "preview": "preview.mp4", "opening": "opening_20s.mp4"}[req.mode]
    final = out_dir / name
    encoder.mux(video_only, mix_path, final, req.audio_bitrate, duration=total_time)
    video_only.unlink(missing_ok=True)
    info = encoder.probe_summary(final)
    checks = validate_output(info, spec, scale, total_time)
    elapsed = time.perf_counter() - t_start
    result = {
        "mode": req.mode, "video": str(final), "duration": total_time, "probe": info, "checks": checks, "brand": brand_info,
        "captions": {"srt": str(out_dir / "captions.srt"), "vtt": str(out_dir / "captions.vtt"), "count": len(cues),
                     "missing_glyphs": missing_glyphs, "timing_modes": sorted({c.timing for c in cues})},
        "audio": mix_report, "timeline": tl_dict, "scenes": scene_stats, "elapsed_s": round(elapsed, 1),
        "realtime_factor": round(elapsed / max(0.1, end_time), 2),
        "flags": {"synthetic_narration": synthetic, "segments_without_audio": missing_audio,
                  "not_for_publishing": synthetic or bool(missing_audio)},
        "warnings": tl.warnings,
        "frame_check": {"repaired": sum(len(r["repaired"]) for r in frame_report),
                        "left": sum(len(r["left"]) for r in frame_report), "scenes": frame_report},
    }
    (out_dir / f"render_{req.mode}.json").write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    hooks.progress("done", 1.0, f"{name} ready")
    return result


def validate_output(info: dict, spec, scale: float, expected: float) -> list[dict]:
    out = []
    v, a = info.get("video"), info.get("audio")

    def chk(cid, ok, msg):
        out.append({"id": cid, "passed": bool(ok), "detail": msg})

    w, h = int(round(spec.width * scale)) // 2 * 2, int(round(spec.height * scale)) // 2 * 2
    chk("video_stream", v is not None, "video stream present")
    if v:
        chk("resolution", (v["width"], v["height"]) == (w, h), f"{v['width']}x{v['height']} (expected {w}x{h})")
        chk("codec", v["codec"] == "h264", f"codec {v['codec']}")
        chk("pix_fmt", v["pix_fmt"] == "yuv420p", f"pixel format {v['pix_fmt']}")
        chk("fps", v["fps"] is not None and abs(v["fps"] - spec.fps) < 0.01, f"{v['fps']} fps")
    chk("audio_stream", a is not None, "audio stream present")
    if a:
        chk("audio_codec", a["codec"] == "aac", f"audio codec {a['codec']}")
        chk("sample_rate", a["sample_rate"] == 48000, f"{a['sample_rate']} Hz")
    chk("duration", abs(info.get("duration", 0) - expected) < 0.15, f"{info.get('duration', 0):.3f}s (timeline {expected:.3f}s)")
    if v and a:
        chk("av_sync", abs(v["duration"] - a["duration"]) < 0.1, f"video {v['duration']:.3f}s / audio {a['duration']:.3f}s")
    return out
