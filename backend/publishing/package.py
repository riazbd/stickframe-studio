"""Publishing package: titles, description, tags, chapters, credits/disclosures, thumbnail, export folder."""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from PIL import Image

from ..audio.narration import strip_tags
from ..config.settings import FORMATS
from ..core.paths import EXPORTS_DIR, FONTS_DIR, project_dir, resolve_inside, safe_filename
from ..rendering.canvas import rgb
from ..rendering.compositor import SceneRenderer
from ..rendering.text import FONT_LICENSES
from ..styles.registry import get_style, style_for

STOP = {"the", "a", "an", "and", "or", "of", "to", "in", "on", "is", "it", "you", "your", "for", "with", "that", "this", "what", "why",
        "how", "when", "are", "be", "at", "as", "by", "from", "was", "were", "will", "can", "do", "does", "his", "her", "their"}


def keywords(text: str, n: int = 8) -> list[str]:
    words = re.findall(r"[a-zA-Z][a-zA-Z'-]{2,}", text.lower())
    freq: dict[str, int] = {}
    for w in words:
        if w not in STOP:
            freq[w] = freq.get(w, 0) + 1
    return [w for w, _ in sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))[:n]]


def build_metadata(project: dict, script: dict, timeline: dict | None, narration_sources: set[str], ai_titles: list[str] | None = None) -> dict:
    doc = script["doc"]
    full = " ".join(strip_tags(s["text"]) for s in doc["segments"])
    kw = keywords(full)
    base_title = doc["title"].strip()
    titles = [base_title]
    if ai_titles:
        titles += [t for t in ai_titles if t and t not in titles]
    hook = strip_tags(doc["hook"])
    if len(titles) < 3 and hook and hook not in titles and len(hook) <= 90:
        titles.append(hook.rstrip("."))
    short = project["format"] == "short"
    if short:
        titles = [t if len(t) <= 95 else t[:92] + "..." for t in titles]
    summary = " ".join(strip_tags(s["text"]) for s in doc["segments"][:3])
    desc = [summary if len(summary) < 400 else summary[:397] + "...", ""]
    if not short and timeline:
        desc.append("Chapters:")
        beats = {s["id"]: s.get("beat") for s in doc["segments"]}
        chap = []
        for sc in timeline.get("scenes", []):
            segs = sc.get("segments") or []
            b = beats.get(segs[0]) if segs else None
            if not chap or b in ("setup", "turn", "payoff"):
                t = int(sc["start"])
                label = {"hook": "Intro", "setup": "Setup", "turn": "The turn", "payoff": "Payoff"}.get(b, "Part")
                chap.append(f"{t // 60}:{t % 60:02d} {label}")
        if chap and not chap[0].startswith("0:00"):
            chap.insert(0, "0:00 Intro")
        desc += chap + [""]
    credits = ["Credits:", "Animation, characters, backgrounds, music and sound effects: original, generated procedurally in StickFrame Studio."]
    if "gemini" in narration_sources:
        credits.append("Narration voice: AI-generated with Google Gemini text-to-speech.")
    if "kokoro" in narration_sources:
        credits.append("Narration voice: AI-generated locally with Kokoro-82M text-to-speech (Apache License 2.0).")
    if "chatterbox" in narration_sources:
        credits.append("Narration voice: AI-generated with Resemble AI Chatterbox text-to-speech (MIT License).")
    if "orpheus" in narration_sources:
        credits.append("Narration voice: AI-generated with Canopy Labs Orpheus text-to-speech, served by Groq.")
    if "imported" in narration_sources:
        credits.append("Narration: recorded voice.")
    credits.append("Fonts: Caveat, Noto Sans, Nunito, Anton (SIL Open Font License 1.1).")
    credits += [line for _, _, line in style_for(project).license_files()]
    desc += credits
    tags = kw[:10]
    hashtags = ["#" + re.sub(r"[^a-z0-9]", "", w) for w in kw[:3]]
    if short:
        hashtags = ["#shorts"] + hashtags
    disclosure = {
        "synthetic_voice": bool({"gemini", "kokoro", "orpheus", "chatterbox"} & set(narration_sources)),
        "youtube_altered_or_synthetic": False,
        "note": ("Animated, clearly non-realistic content. YouTube's 'altered or synthetic content' label targets realistic "
                 "depictions; review it yourself in YouTube Studio. The narration voice is AI-generated and credited in the description."),
    }
    return {"titles": titles[:5], "description": "\n".join(desc), "tags": tags, "hashtags": hashtags, "disclosure": disclosure,
            "category": get_style(project["style_id"]).traits.publish_category, "language": project["settings"].get("language", "en"),
            "made_for_kids": False}


def thumbnail(project: dict, scenes: list[dict], title: str, out: Path) -> Path:
    """Story frame + style-consistent title treatment. Long-form: 1280x720. Short: 1080x1920 cover."""
    style = style_for(project)
    fmt = project["format"]
    from ..animation.timeline import cast_seed_of
    sc = {**scenes[0], "cast_seed": scenes[0].get("cast_seed") or cast_seed_of(scenes)}
    t = min(sc["duration"] - 0.05, 1.8)
    r = SceneRenderer({**sc, "texts": [x for x in sc.get("texts", []) if not x.get("ref", "").startswith("open_")]}, style, fmt,
                      out_w=FORMATS[fmt].width, draw_texts=False)
    img = r.render(t, int(t * 30))
    if fmt == "long":
        img = img.resize((1280, 720), Image.Resampling.LANCZOS)
    img = style.thumbnail_title(img, title, fmt)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, quality=92) if out.suffix.lower() in (".jpg", ".jpeg") else img.save(out)
    return out


def export_folder(project: dict, files: dict[str, Path], meta: dict, notes: list[str]) -> Path:
    name = safe_filename(f"{project['name']}_{time.strftime('%Y%m%d-%H%M%S')}", "export")
    d = resolve_inside(EXPORTS_DIR, name)
    d.mkdir(parents=True, exist_ok=True)
    for label, src in files.items():
        if src and Path(src).exists():
            shutil.copy2(src, d / f"{label}{Path(src).suffix}")
    (d / "metadata.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    (d / "description.txt").write_text(meta.get("description", ""), encoding="utf-8")
    lic = d / "licenses"
    lic.mkdir(exist_ok=True)
    for f in FONTS_DIR.glob("OFL-*.txt"):
        shutil.copy2(f, lic / f.name)
    (lic / "README.txt").write_text("Fonts used in this video:\n" + "\n".join(f"- {k}: {v}" for k, v in FONT_LICENSES.items())
                                    + "\nAll animation, music and sound effects are original procedural output of StickFrame Studio.\n",
                                    encoding="utf-8")
    for fname, src, _ in style_for(project).license_files():
        if Path(src).exists():
            shutil.copy2(src, lic / fname)
    if notes:
        (d / "NOTES.txt").write_text("\n".join(notes), encoding="utf-8")
    return d
