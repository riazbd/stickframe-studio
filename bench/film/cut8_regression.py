"""Cut 8 regression for the film timeline (Phase C). Dev box only; reads the cut 8 baseline, writes a new folder.

    python bench/film/cut8_regression.py /work/pilot run8b plan8b.json 4098 run8c_timeline

It renders cut 8 again through the timeline (make_film -> timeline.json -> render from the reloaded file) and compares
with the baseline folder: the MP4's bytes, every decoded video frame (framemd5), the decoded audio, the mix WAV, the
stream durations, the shots and the beats. The words are the ones cut 8 used (from its report), because the narration
was timed before Phase B's measured word times existed; what today's word timing would give instead is reported
separately, not mixed into the comparison. No painting, no vision model, no network.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, "/src")


PEAK = [0]
DONE = [False]


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd: list[str]) -> str:
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout


def framemd5(p: Path, stream: str) -> list[str]:
    out = run(["ffmpeg", "-v", "error", "-i", str(p), "-map", f"0:{stream}", "-f", "framemd5", "-"])
    return [ln.split(",")[-1].strip() for ln in out.splitlines() if ln and not ln.startswith("#")]


def pcm_md5(p: Path) -> str:
    return run(["ffmpeg", "-v", "error", "-i", str(p), "-map", "0:a", "-acodec", "pcm_s16le", "-f", "md5", "-"]).strip()


def probe(p: Path) -> dict:
    d = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(p)]))
    s = {x["codec_type"]: {k: x.get(k) for k in ("codec_name", "width", "height", "r_frame_rate", "nb_frames",
                                                  "duration", "sample_rate", "channels", "bit_rate")}
         for x in d["streams"]}
    return {"streams": s, "format_duration": d["format"].get("duration"), "size": d["format"].get("size")}


def main(root: str, base: str, plan_name: str, seed: str, out_name: str) -> dict:
    from backend.core.paths import ensure_dirs
    from backend.database.migrations import migrate
    from backend.providers.service import seed as seed_providers
    ensure_dirs(); migrate(); seed_providers()
    from backend.captions.engine import Word
    from backend.film import beats as B
    from backend.film import pipeline
    from backend.film import timeline as T

    root_p = Path(root)
    base_p, out_p = root_p / base, root_p / out_name
    out_p.mkdir(parents=True, exist_ok=False)
    base_rep = json.loads((base_p / "report.json").read_text())
    plan = json.loads((root_p / plan_name).read_text())
    d = json.loads((root_p / "script.json").read_text())
    segs = [{"id": s["id"], "text": s["text"], "note": s["note"], "path": str(root_p / "narr" / Path(s["src"]).name)}
            for s in d["segments"]]

    recorded = []
    for b in base_rep["beats"]:
        for w in b["words"]:
            x = Word(w["text"], w["start"], w["end"])
            x.segment_id = b["segment_id"]
            x.timing = "cut8_recorded"
            recorded.append(x)
    # what today's word timing gives for the same audio (only reported)
    clips, _ = B.place_clips(segs)
    today = B.words_for(clips)
    today_same = [(w.text, w.start, w.end) for w in today] == [(w.text, w.start, w.end) for w in recorded]

    pipeline.words_for = lambda _clips: recorded
    import threading

    def watch():   # the container's memory in use, once a second (memory.peak keeps earlier runs' peaks)
        while not DONE[0]:
            try:
                PEAK[0] = max(PEAK[0], int(Path("/sys/fs/cgroup/memory.current").read_text()))
            except (OSError, ValueError):
                pass
            time.sleep(1)
    threading.Thread(target=watch, daemon=True).start()
    t0 = time.time()
    rep = pipeline.make_film(d["title"], segs, out_p, paint=False, semantic_check=False, seed=int(seed),
                             fixed_plan=plan, log_fn=lambda m: print(time.strftime("%H:%M:%S"), m, flush=True))
    wall = time.time() - t0
    DONE[0] = True

    a, b = base_p / "film.mp4", out_p / "film.mp4"
    va, vb = framemd5(a, "v"), framemd5(b, "v")
    aa, ab = framemd5(a, "a"), framemd5(b, "a")
    first_diff = next((i for i, (x, y) in enumerate(zip(va, vb)) if x != y), None)
    ft = T.load(out_p / "timeline.json")
    strip = lambda shots: [{k: v for k, v in s.items() if k != "checks"} for s in shots]  # noqa: E731
    res = {
        "baseline": str(base_p), "new": str(out_p),
        "mp4_sha256": {"baseline": sha(a), "new": sha(b), "identical": sha(a) == sha(b)},
        "video_frames": {"baseline": len(va), "new": len(vb), "identical": va == vb, "differing": sum(x != y for x, y in zip(va, vb)),
                         "first_differing": first_diff},
        "audio_packets": {"baseline": len(aa), "new": len(ab), "identical": aa == ab},
        "audio_pcm_md5": {"baseline": pcm_md5(a), "new": pcm_md5(b)},
        "mix_wav_sha256": {"baseline": sha(base_p / "film_mix.wav"), "new": sha(out_p / "film_mix.wav")},
        "probe": {"baseline": probe(a), "new": probe(b)},
        "duration": {"baseline": base_rep["duration"], "new": rep["duration"], "timeline_ticks": ft.duration,
                     "timeline_frames": ft.frames},
        "shots_identical": strip(base_rep["shots"]) == strip(rep["shots"]),
        "beats_identical": base_rep["beats"] == rep["beats"],
        "scene_boundaries": [(s["id"], s["start"], s["end"]) for s in rep["shots"]],
        "audio_levels": {"baseline": base_rep.get("audio"), "new": rep.get("audio")},
        "checks": {"baseline": base_rep["summary"], "new": rep["summary"],
                   "new_failed": [c for c in rep["checks"] if not c.get("ok") and c.get("level") != "unchecked"]},
        "timeline": rep["timeline"], "timeline_validation": T.validate(ft), "rebuild_differences": T.rebuild_differences(ft),
        "todays_word_timing_matches_cut8": today_same,
        "resources": {"wall_s": round(wall, 1), **rep["resources"], "baseline": base_rep["resources"]},
    }
    import resource
    me, kids = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
    res["resources"]["peak_rss_mb"] = {"python": round(me.ru_maxrss / 1024, 1), "largest_child": round(kids.ru_maxrss / 1024, 1)}
    res["resources"]["cpu_s"] = {"python": round(me.ru_utime + me.ru_stime, 1), "children": round(kids.ru_utime + kids.ru_stime, 1)}
    res["resources"]["container_memory_max_sampled_mb"] = round(PEAK[0] / 2**20, 1)
    res["audio_pcm_md5"]["identical"] = res["audio_pcm_md5"]["baseline"] == res["audio_pcm_md5"]["new"]
    res["mix_wav_sha256"]["identical"] = res["mix_wav_sha256"]["baseline"] == res["mix_wav_sha256"]["new"]
    (out_p / "regression.json").write_text(json.dumps(res, indent=1, default=str))
    print("RESULT", json.dumps({k: res[k] for k in ("mp4_sha256", "video_frames", "audio_pcm_md5", "mix_wav_sha256",
                                                     "shots_identical", "beats_identical", "duration")}, default=str))
    return res


if __name__ == "__main__":
    main(*sys.argv[1:6])
