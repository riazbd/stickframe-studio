"""Sync and cost figures for a saved film timeline (Phase C). python bench/film/timeline_stats.py <timeline.json>"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, "/src")


def main(path: str) -> dict:
    from backend.film import editor
    from backend.film import timeline as T
    p = Path(path)
    t0 = time.perf_counter()
    ft = T.load(p)
    t_load = time.perf_counter() - t0
    t0 = time.perf_counter()
    problems = T.validate(ft)
    t_val = time.perf_counter() - t0
    t0 = time.perf_counter()
    v = T.view(ft)
    again = T.build(v, ft.film["format"], title=ft.film.get("title", ""), seed=ft.film.get("seed"))
    t_build = time.perf_counter() - t0
    t0 = time.perf_counter()
    diff = T.rebuild_differences(ft)
    t_rebuild = time.perf_counter() - t0
    t0 = time.perf_counter()
    T.dumps(again)
    t_dump = time.perf_counter() - t0
    words = {e.id: e for e in ft.track("words")}
    beats = {e.id: e for e in ft.track("beats")}
    acts = {e.id: e for e in ft.track("actions")}
    # cuts: how far ahead of the shot's first word, and the cut frame against the shot's start
    cut_lead = []
    for k, s in enumerate(ft.track("picture")):
        w = words[beats[s.data["shot"]["beat_ids"][0]].data["words"][0]]
        if k:
            cut_lead.append((w.start - T.frame_start(s.data["first_frame"])) / 48)
    # captions: delay of the caption's first frame after its first word, and words on screen while spoken
    lag, early = [], []
    for c in ft.track("captions"):
        w0 = words[c.data["words"][0]]
        d = T.frame_start(c.data["first_frame"]) - w0.start
        (lag if d > 0 else early).append(abs(d) / 48)
    # sounds: offset from their action, and from the sample the mixer will use
    act_off, mixer_off = [], {0: 0, 1: 0}
    for e in ft.track("sfx"):
        a = e.anchor or {}
        if a.get("track") == "actions":
            extra = T.ticks(0.05) if e.data["asset"] == "chime" else 0
            act_off.append(abs(e.start - (acts[a["id"]].start + extra)) / 48)
        mixer_off[e.start - int(T.seconds(e.start) * 48000)] = mixer_off.get(e.start - int(T.seconds(e.start) * 48000), 0) + 1
    narr_off = [e.start - int(round(T.seconds(e.start) * 48000)) for e in ft.track("narration")]
    out = {"file_kb": round(p.stat().st_size / 1024, 1), "events": T.summary(ft), "validation": problems,
           "rebuild_differences": diff,
           "ms": {"load_and_checksum": round(t_load * 1000, 1), "validate": round(t_val * 1000, 1),
                  "view_and_build": round(t_build * 1000, 1), "rebuild_check": round(t_rebuild * 1000, 1),
                  "serialize": round(t_dump * 1000, 1)},
           "cut_ahead_of_first_word_ms": {"min": min(cut_lead), "max": max(cut_lead), "n": len(cut_lead)},
           "caption_after_first_word_ms": {"max": max(lag) if lag else 0, "n_late": len(lag), "n_early_or_on": len(early),
                                           "max_early": max(early) if early else 0},
           "sfx_vs_action_ms_max": max(act_off) if act_off else None, "sfx_with_action_anchor": len(act_off),
           "mixer_sample_offset_counts": mixer_off, "narration_sample_offsets": sorted(set(narr_off)),
           "mix_plan_equals_wrapper": T.mix_plan(ft) == editor.sound_plan(v)}
    print(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    main(sys.argv[1])
