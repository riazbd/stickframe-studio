"""Automated technical QC for a rendered output, plus the markdown quality report.

Technical checks are facts measured from the file (ffprobe, FFmpeg detectors, EBU R128) and from
the compiled animation. They never replace the separate human visual review.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..animation.scene_runtime import SceneRuntime
from ..config.settings import FORMATS
from ..rendering import encoder
from ..styles.registry import get_style


def compiled_motion(scenes: list[dict], style_id: str, fmt: str, threshold: float = 6.0) -> list[dict]:
    """Longest window without meaningful local motion measured on the compiled animation
    (joint/prop/light/ambient changes; camera excluded; breathing filtered by threshold)."""
    st = get_style(style_id)
    spec = FORMATS[fmt]
    out = []
    for sc in scenes:
        rt = SceneRuntime(sc, st, fmt, spec.width, spec.height, spec.fps)
        prof = st.motion_profile(rt, 0.1)
        longest, cur, start, best = 0.0, 0.0, 0.0, (0.0, 0.0)
        for t, mv in prof:
            if mv < threshold:
                if cur == 0.0:
                    start = t - 0.1
                cur += 0.1
                if cur > longest:
                    longest, best = cur, (start, t)
            else:
                cur = 0.0
        texts = [(float(x.get("start", 0)), float(x.get("start", 0)) + 1.2) for x in sc.get("texts", [])]
        out.append({"scene_id": sc["scene_id"], "longest_still_s": round(longest, 2), "window": [round(best[0], 2), round(best[1], 2)],
                    "limit_s": st.max_static_seconds, "text_in_window": any(a < best[1] and b > best[0] for a, b in texts),
                    "passed": longest <= st.max_static_seconds + 0.05 or (st.count_text_as_motion and any(a < best[1] and b > best[0] for a, b in texts))})
    return out


def run_qc(render_result: dict, style_id: str, fmt: str, scenes: list[dict], mode: str) -> dict:
    video = Path(render_result["video"])
    checks = list(render_result.get("checks", []))

    def add(cid, ok, detail, level="error"):
        checks.append({"id": cid, "passed": bool(ok), "detail": detail, "level": level})

    blacks = [b for b in encoder.detect(video, "black") if (b.get("duration") or 0) >= 0.6]
    add("black_frames", not blacks, f"{len(blacks)} black interval(s) >= 0.6 s" + (f": {blacks[:3]}" if blacks else ""))
    freezes = encoder.detect(video, "freeze")
    add("frozen_picture", not freezes, f"{len(freezes)} frozen interval(s) >= 3.2 s" + (f": {freezes[:3]}" if freezes else ""), "warning")
    a = render_result.get("audio", {})
    lufs, tp = a.get("integrated_lufs"), a.get("true_peak_dbtp")
    add("loudness", lufs is not None and -16.5 <= lufs <= -12.5, f"Integrated loudness {lufs} LUFS (target -14)")
    add("true_peak", tp is not None and tp <= -0.5, f"True peak {tp} dBTP (ceiling -1.0)")
    add("clipping", (a.get("clipping_ratio") or 0) < 1e-4, f"Clipped samples ratio {a.get('clipping_ratio')}")
    vb = a.get("voice_to_bed_db")
    if a.get("counts", {}).get("narration"):
        add("voice_clarity", vb is None or vb >= 12, f"Voice is {vb} dB above music/ambience while speaking (>= 12 dB)", "warning")
    cap = render_result.get("captions", {})
    add("captions", cap.get("count", 0) > 0 or not a.get("counts", {}).get("narration"), f"{cap.get('count', 0)} caption cues")
    add("caption_glyphs", not cap.get("missing_glyphs"), f"Missing glyphs in caption font: {cap.get('missing_glyphs')}")
    if "estimate" in cap.get("timing_modes", []):
        add("caption_timing", False, "Some captions are timed from estimates (segments without audio)", "warning")
    flags = render_result.get("flags", {})
    add("narration_real", not flags.get("synthetic_narration"),
        "Narration includes synthetic placeholder audio - not for publishing" if flags.get("synthetic_narration") else "Narration is real audio",
        "warning" if mode != "final" else "error")
    add("narration_complete", not flags.get("segments_without_audio"),
        f"Segments without audio: {flags.get('segments_without_audio')}", "warning" if mode != "final" else "error")
    motion = compiled_motion(scenes, style_id, fmt)
    bad = [m for m in motion if not m["passed"]]
    add("motion_density", not bad, f"Scenes over the {get_style(style_id).max_static_seconds}s still limit: "
        + ", ".join(f"{m['scene_id']} ({m['longest_still_s']}s)" for m in bad) if bad else "All scenes within the still-picture limit")
    for c in checks:
        c.setdefault("level", "error")
    passed = all(c["passed"] or c["level"] != "error" for c in checks)
    return {"passed": passed, "checks": checks, "motion": motion, "probe": render_result.get("probe"),
            "audio": a, "flags": flags, "elapsed_s": render_result.get("elapsed_s"), "realtime_factor": render_result.get("realtime_factor")}


def markdown_report(project: dict, qc: dict, output_sha: str, mode: str, style_checks: list[dict]) -> str:
    st = get_style(project["style_id"])
    lines = [f"# Quality report - {project['name']}", "",
             f"* Output: **{mode}** - sha256 `{output_sha[:16]}...`",
             f"* Style: **{st.info.id} {st.info.name}** v{project['style_version']} - format {project['format']}",
             f"* Technical result: **{'PASSED' if qc['passed'] else 'FAILED'}**",
             "* Human visual review: separate record (see Review). Technical checks never imply visual acceptance.", "",
             "## Technical checks", "", "| Check | Result | Detail |", "|---|---|---|"]
    for c in qc["checks"]:
        res = "pass" if c["passed"] else ("FAIL" if c.get("level") == "error" else "warn")
        lines.append(f"| {c['id']} | {res} | {str(c['detail']).replace('|', '/')} |")
    lines += ["", "## Measured motion (compiled animation, camera excluded)", "", "| Scene | Longest still | Limit | Result |", "|---|---|---|---|"]
    for m in qc["motion"]:
        lines.append(f"| {m['scene_id']} | {m['longest_still_s']} s | {m['limit_s']} s | {'pass' if m['passed'] else 'FAIL'} |")
    if style_checks:
        lines += ["", "## Style plan checks", ""]
        for sc in style_checks:
            for i in sc.get("issues", []):
                lines.append(f"* {sc['scene_id']}: [{i['level']}] {i['message']}")
        if not any(sc.get("issues") for sc in style_checks):
            lines.append("* No style issues found in the storyboard plan.")
    lines += ["", "## Human review checklist (to be completed by a person watching the output)", ""]
    for c in st.visual_review_criteria():
        lines.append(f"- [ ] **{c['label']}** - {c.get('check', c.get('look_for', ''))}")
    p = qc.get("probe") or {}
    lines += ["", "## Probe", "", "```json", json.dumps(p, indent=1), "```", ""]
    return "\n".join(lines)
