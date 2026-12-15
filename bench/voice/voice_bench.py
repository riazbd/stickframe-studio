"""Phase B controlled voice benchmark and blind audition (owner 2026-12-15).

Same four scripts for every voice; the same Orpheus clip as the voice to follow for every Chatterbox setting; the
same seed for each piece in every Chatterbox setting; one Kaggle run for all of them. Clips stay at their native
24 kHz (nothing is upsampled). For the blind audition every clip is set to the same integrated loudness with
plain gain (no compression, no limiting) and the letters are shuffled per script with a random key that is written
to a separate file and only its SHA-256 is shown.

Run on the development box (free resources only), from /src:
  PYTHONPATH=/src python bench/voice/voice_bench.py all /work/bench/voice
Steps can be run one at a time: orpheus, push, collect, analyze, blind. Each step reuses what an earlier one made,
so a rerun never asks Orpheus or Kaggle twice for the same thing.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import random
import shutil
import subprocess
import tempfile
import sys
import time
import wave
from pathlib import Path

import numpy as np

os.environ.setdefault("STICKFRAME_ALIGNER_DIR", "/work/models/aligner")   # models/ is read-only on the dev box

from backend.audio import aligner, audio_io, speech_check  # noqa: E402
from backend.providers import chatterbox_tts as cbx  # noqa: E402

HERE = Path(__file__).resolve().parent
SLUG = "stickframe-voice-bench"
ORPHEUS_PROJECT_VOICE = "Puck"           # the channel's male voice -> Orpheus "daniel"
SR = 24000
TARGET_LUFS = -20.0
PEAK_CEILING_DB = -1.0
ECAPA = ("speechbrain/spkrec-ecapa-voxceleb", "0f99f2d0ebe89ac095bcc5903c4dd8f72b367286", "speechbrain==1.0.3")

# The Chatterbox settings compared. "legacy" is the studio's narration before 2026-12-15: the same Orpheus clip
# turned into a 16 kHz reference cut at 9 s, prepared again for every piece. Everything else is the same seed and text.
CONFIGS = [
    {"name": "chatterbox_legacy_16k", "tag": "L", "ref": "legacy16", "once": False, "gen": dict(cbx.GEN)},
    {"name": "chatterbox_24k", "tag": "N", "ref": "new24", "once": True, "gen": dict(cbx.GEN)},
    {"name": "chatterbox_24k_calm", "tag": "C", "ref": "new24", "once": True, "gen": {**cbx.GEN, "exaggeration": 0.35}},
    {"name": "chatterbox_24k_expressive", "tag": "E", "ref": "new24", "once": True,
     "gen": {**cbx.GEN, "exaggeration": 0.7, "cfg_weight": 0.3}},
]

SPEAKER_SIM = r'''
try:
    r2 = subprocess.run([sys.executable, "-m", "pip", "install", "-q", JOB["ecapa"][2]], capture_output=True, text=True)
    from speechbrain.inference.speaker import EncoderClassifier
    from huggingface_hub import snapshot_download
    snapshot_download(JOB["ecapa"][0], revision=JOB["ecapa"][1], local_dir="/tmp/ecapa_src")
    enc = EncoderClassifier.from_hparams(source="/tmp/ecapa_src", savedir="/tmp/ecapa", overrides={"pretrained_path": "/tmp/ecapa_src"}, run_opts={"device": "cuda"})
    def _emb(w, sr):
        if w.dim() > 1:
            w = w.mean(0)
        if sr != 16000:
            w = ta.functional.resample(w, sr, 16000)
        e = enc.encode_batch(w[None].cuda()).squeeze().float().cpu()
        return e / e.norm()
    embs = {}
    for cfg in JOB["configs"]:
        for sid, idx in JOB["groups"].items():
            parts = []
            for i in idx:
                p = os.path.join(OUT, "%sv%03d.wav" % (cfg["tag"], i))
                if os.path.exists(p):
                    w, sr = ta.load(p)
                    parts.append(w.mean(0))
            if parts:
                embs["%s_%s" % (cfg["tag"], sid)] = _emb(torch.cat(parts), sr)
    for k, b64 in JOB["extra_audio"].items():
        p = "/tmp/extra_%s.ogg" % k
        open(p, "wb").write(base64.b64decode(b64))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", p, "-ac", "1", "-ar", "16000", p + ".wav"], check=True)
        w, sr = ta.load(p + ".wav")
        embs["O_" + k] = _emb(w, sr)
    names = sorted(embs)
    M = torch.stack([embs[n] for n in names])
    out["speaker"] = {"names": names, "cos": [[round(float(v), 4) for v in row] for row in (M @ M.T)],
                      "model": "%s@%s" % (JOB["ecapa"][0], JOB["ecapa"][1]), "speechbrain": md.version("speechbrain")}
except Exception:
    out["speaker_error"] = traceback.format_exc()[-1500:]
'''


SPEAKER_SLUG = "stickframe-voice-speaker"
# Run 2026-12-15 21:34: the in-run speaker score failed (speechbrain 1.0.3 passes use_auth_token, which
# huggingface_hub 1.x refuses). This separate small run scores the finished clips. Every clip, Orpheus and Chatterbox
# alike, goes through the SAME 16 kHz Opus copy of its first EMB_S seconds, so no setting gets a cleaner input.
EMB_S, EMB_KBPS = 12.0, 16
SPEAKER_KERNEL = r'''
import base64, json, os, subprocess, sys, traceback, zlib
import importlib.metadata as md
OUT = "/kaggle/working"
JOB = json.loads(zlib.decompress(base64.b64decode("__JOB__")))
out = {}
try:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", JOB["ecapa"][2]], check=True, capture_output=True)
    import numpy as np, soundfile as sf, torch, torchaudio
    if not hasattr(torchaudio, "list_audio_backends"):   # removed in torchaudio 2.9; speechbrain 1.0.3 still asks
        torchaudio.list_audio_backends = lambda: ["soundfile"]
    from huggingface_hub import snapshot_download
    from speechbrain.inference.speaker import EncoderClassifier
    snapshot_download(JOB["ecapa"][0], revision=JOB["ecapa"][1], local_dir="/tmp/ecapa_src")
    enc = EncoderClassifier.from_hparams(source="/tmp/ecapa_src", savedir="/tmp/ecapa", overrides={"pretrained_path": "/tmp/ecapa_src"}, run_opts={"device": "cpu"})
    embs = {}
    for k, b64 in JOB["audio"].items():
        p = "/tmp/a_%s.ogg" % k
        open(p, "wb").write(base64.b64decode(b64))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", p, "-ac", "1", "-ar", "16000", p + ".wav"], check=True)
        w, sr = sf.read(p + ".wav", dtype="float32")
        e = enc.encode_batch(torch.from_numpy(np.asarray(w))[None]).squeeze().float()
        embs[k] = e / e.norm()
    names = sorted(embs)
    M = torch.stack([embs[n] for n in names])
    out["speaker"] = {"names": names, "cos": [[round(float(v), 4) for v in row] for row in (M @ M.T)],
                      "model": "%s@%s" % (JOB["ecapa"][0], JOB["ecapa"][1]), "speechbrain": md.version("speechbrain"),
                      "input": JOB["input"]}
except Exception:
    out["speaker_error"] = traceback.format_exc()[-2000:]
json.dump(out, open(os.path.join(OUT, "result.json"), "w"))
'''


def log(*a) -> None:
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def scripts() -> list[dict]:
    return json.loads((HERE / "scripts.json").read_text())["scripts"]


def wav_bytes(x: np.ndarray, sr: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def read(p: Path) -> tuple[np.ndarray, int]:
    return audio_io.read_wav(p)


# ------------------------------------------------------------------------------------------------ 1. Orpheus
def step_orpheus(out: Path) -> None:
    from backend.providers.orpheus_tts import OrpheusTTS
    d = out / "orpheus"
    d.mkdir(parents=True, exist_ok=True)
    prov = json.loads((d / "provenance.json").read_text()) if (d / "provenance.json").exists() else {}
    jobs = [("ref", cbx.REF_LINE)] + [(s["id"], s["text"]) for s in scripts()]
    for name, text in jobs:
        if (d / f"{name}.wav").exists():
            continue
        tts = OrpheusTTS()
        res = tts.synthesize(text, ORPHEUS_PROJECT_VOICE)
        x, sr = cbx._read_native(res["wav"])          # Orpheus's own 24 kHz, untouched
        (d / f"{name}.wav").write_bytes(wav_bytes(x, sr))
        prov[name] = res.get("provenance")
        (d / "provenance.json").write_text(json.dumps(prov, indent=1))
        log("orpheus", name, f"{len(x) / sr:.1f}s at {sr} Hz", len((res.get("provenance") or {}).get("requests", [])), "requests")


def legacy_reference(x24: np.ndarray) -> bytes | None:
    """The reference exactly as the studio made it before 2026-12-15 (a copy of the old code, kept for the
    comparison): resampled to 16 kHz by linear interpolation, trimmed at |x| > 0.01, cut at 9 s, peak 0.9."""
    ref_sr, lo, hi = 16000, 4.0, 9.0
    x = np.interp(np.linspace(0, len(x24) - 1, int(len(x24) * ref_sr / SR)), np.arange(len(x24)), x24).astype(np.float32)
    nz = np.flatnonzero(np.abs(x) > 0.01)
    if len(nz) < lo * ref_sr:
        return None
    x = x[nz[0]:nz[-1] + 1][: int(hi * ref_sr)]
    x = x / max(1e-6, float(np.max(np.abs(x)))) * 0.9
    return wav_bytes(x, ref_sr)


# ------------------------------------------------------------------------------------------------ 2. Kaggle
def flac_samples(data: bytes) -> int:
    """Total samples recorded in a FLAC file's STREAMINFO (0 = unknown)."""
    if data[:4] != b"fLaC" or len(data) < 42:
        return 0
    return int.from_bytes(data[8 + 10:8 + 18], "big") & ((1 << 36) - 1)


def flac(p: Path) -> bytes:
    """Lossless copy at the file's own rate (Kaggle takes a job of under 1 MB, so references go as FLAC).
    Written to a real file, not a pipe: ffmpeg can only fill in the sample count when it can seek back, and
    librosa on Kaggle tried to allocate an endless array for a FLAC whose length was unknown (run of 21:22)."""
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "ref.flac"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(p), "-c:a", "flac", str(out)], capture_output=True, check=True)
        data = out.read_bytes()
    if flac_samples(data) <= 0:
        raise RuntimeError(f"FLAC copy of {p.name} has no sample count")
    return data


def opus_for_embedding(p: Path, seconds: float = 12.0) -> bytes:
    """A small 16 kHz Opus copy of an Orpheus clip, used ONLY to compute its speaker embedding in the Kaggle run (the
    same copy is the target for every Chatterbox setting, so the comparison between settings stays fair). Never
    listened to."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-t", str(seconds), "-ac", "1", "-ar", "16000",
                        "-c:a", "libopus", "-b:a", "32k", "-f", "ogg", "-"], capture_output=True, check=True)
    return r.stdout


def build(out: Path) -> tuple[str, dict]:
    o = out / "orpheus"
    x24, sr = read(o / "ref.wav")
    assert sr == SR, sr
    refs = {"legacy16": legacy_reference(x24), "new24": cbx._ref_wav(x24, SR)}
    rd = out / "refs"
    rd.mkdir(exist_ok=True)
    info = {}
    for k, b in refs.items():
        (rd / f"{k}.wav").write_bytes(b)
        info[k] = cbx.reference_info(b)
    _, info["new24"]["prep"] = cbx.prepare_reference(x24, SR)
    (rd / "info.json").write_text(json.dumps(info, indent=1))
    flat, groups = [], {}
    for s in scripts():
        ps = cbx.pieces(s["text"])
        groups[s["id"]] = list(range(len(flat), len(flat) + len(ps)))
        flat += ps
    configs = [{"tag": c["tag"], "ref": c["ref"], "once": c["once"], "gen": c["gen"]} for c in CONFIGS]
    job = cbx.make_job(flat, {k: flac(rd / f"{k}.wav") for k in refs}, configs, speaker_sim=SPEAKER_SIM)
    job["groups"] = groups
    job["ecapa"] = list(ECAPA)
    job["extra_audio"] = {name: base64.b64encode(opus_for_embedding(o / f"{name}.wav")).decode()
                          for name in ["ref"] + [s["id"] for s in scripts()]}
    (out / "job_pieces.json").write_text(json.dumps({"pieces": flat, "groups": groups, "configs": CONFIGS}, indent=1))
    return cbx.build_job_source(job), job


def step_push(out: Path) -> None:
    import httpx

    from backend.painting import kaggle_painter as kp
    src, job = build(out)
    (out / "kernel_src_sha1.txt").write_text(hashlib.sha1(src.encode()).hexdigest())
    log("kernel source", len(src), "chars;", len(job["pieces"]), "pieces x", len(CONFIGS), "settings")
    with httpx.Client() as c:
        st = kp._status(c, SLUG)
        if st in ("queued", "running"):
            log("a bench run is already", st, "- not pushing another")
            return
        kp._push(src, c, SLUG)
    shutil.rmtree(out / "kaggle", ignore_errors=True)          # never read an earlier run's output as this one's
    (out / "pushed_at.txt").write_text(str(time.time()))
    log("pushed", SLUG)


def step_collect(out: Path, wait_s: float = 60 * 60) -> bool:
    import httpx

    from backend.painting import kaggle_painter as kp
    kd = out / "kaggle"
    if (kd / "result.json").exists():
        return True
    t0 = time.time()
    with httpx.Client() as c:
        while True:
            st = kp._status(c, SLUG)
            pushed = float((out / "pushed_at.txt").read_text()) if (out / "pushed_at.txt").exists() else 0.0
            if st in kp.ENDED and time.time() - pushed > 180:   # the first minutes can still show the last run's end
                break
            if time.time() - t0 > wait_s:
                log("still", st, "after", int(time.time() - t0), "s")
                return False
            time.sleep(30)
        log("kaggle run ended:", st)
        code, data = kp._call(c, "ListKernelSessionOutput", {"userName": kp._creds()[0], "kernelSlug": SLUG, "pageSize": 500})
        if code >= 400:
            raise RuntimeError(f"output list failed: HTTP {code}")
        kd.mkdir(parents=True, exist_ok=True)
        for f in data.get("files") or []:
            name, url = str(f.get("fileName", "")), str(f.get("url", ""))
            if url.startswith("https://") and (name.endswith(".wav") or name == "result.json"):
                (kd / os.path.basename(name)).write_bytes(c.get(url, timeout=120, follow_redirects=True).content)
    meta = json.loads((kd / "result.json").read_text())
    log("result:", {k: meta.get(k) for k in ("pip_s", "load_s", "gpu", "versions", "errors")})
    if meta.get("fatal"):
        log("FATAL", meta["fatal"][-800:])
    if meta.get("speaker_error"):
        log("speaker similarity failed:", meta["speaker_error"][-400:])
    return True


# ------------------------------------------------------------------------------------------------ 3. analysis
def stitch(kd: Path, tag: str, idx: list[int]) -> np.ndarray | None:
    gap = np.zeros(int(cbx.JOIN_PAUSE_S * SR), dtype=np.float32)
    parts = []
    for i in idx:
        p = kd / f"{tag}v{i:03d}.wav"
        if not p.exists():
            return None
        x, sr = read(p)
        assert sr == SR, (p, sr)
        parts += [x, gap]
    return np.concatenate(parts[:-1])


def spectral(x: np.ndarray, sr: int) -> dict:
    n, hop = 1024, 256
    win = np.hanning(n)
    frames = np.lib.stride_tricks.sliding_window_view(x, n)[::hop] * win
    P = np.abs(np.fft.rfft(frames, axis=1)) ** 2
    f = np.fft.rfftfreq(n, 1 / sr)
    e = P.sum(axis=1)
    speech = e > np.percentile(e, 40)
    S = P[speech].sum(axis=0)
    cum = np.cumsum(S) / S.sum()
    return {"energy_above_4k_db": round(float(10 * np.log10(S[f >= 4000].sum() / S.sum() + 1e-12)), 1),
            "energy_above_8k_db": round(float(10 * np.log10(S[f >= 8000].sum() / S.sum() + 1e-12)), 1),
            "rolloff_99_hz": int(f[np.searchsorted(cum, 0.99)]), "rolloff_999_hz": int(f[np.searchsorted(cum, 0.999)])}


def spectrogram_png(x: np.ndarray, sr: int, path: Path) -> None:
    from PIL import Image
    n, hop = 1024, 192
    frames = np.lib.stride_tricks.sliding_window_view(x, n)[::hop] * np.hanning(n)
    S = 20 * np.log10(np.abs(np.fft.rfft(frames, axis=1)) + 1e-9)
    S = np.clip((S - (S.max() - 80)) / 80, 0, 1).T[::-1]          # 80 dB range, low frequencies at the bottom
    img = (S * 255).astype(np.uint8)
    im = Image.fromarray(img).resize((900, 256))
    im.save(path)


def pauses(x: np.ndarray, sr: int) -> dict:
    a, b = audio_io.speech_bounds(x, sr, -45.0)
    sil = [(s0, s1) for s0, s1 in audio_io.find_silences(x, sr, -45.0, 0.15, 0.01) if s0 > a and s1 < b]
    return {"speech_s": round(b - a - sum(s1 - s0 for s0, s1 in sil), 2), "pauses": len(sil),
            "longest_pause_s": round(max([s1 - s0 for s0, s1 in sil], default=0.0), 2)}


def opus_copy(p: Path) -> bytes:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-t", str(EMB_S), "-ac", "1", "-ar", "16000",
                        "-c:a", "libopus", "-b:a", f"{EMB_KBPS}k", "-f", "ogg", "-"], capture_output=True, check=True)
    return r.stdout


def speaker_key(script: str, config: str) -> str:
    tag_of = {c["name"]: c["tag"] for c in CONFIGS}
    return ("O_" + script) if config == "orpheus_daniel" else f"{tag_of[config]}_{script}"


def step_speaker(out: Path, wait_s: float = 40 * 60) -> bool:
    """Speaker similarity (ECAPA, pinned) of every finished clip to Orpheus's reference line and to Orpheus reading
    the same text, on a small separate Kaggle run."""
    import zlib

    import httpx

    from backend.painting import kaggle_painter as kp
    kd = out / "kaggle_speaker"
    if (kd / "result.json").exists() and json.loads((kd / "result.json").read_text()).get("speaker"):
        return True
    shutil.rmtree(kd, ignore_errors=True)
    audio = {"O_ref": opus_copy(out / "orpheus" / "ref.wav")}
    for p in sorted((out / "clips").glob("*.wav")):
        script, config = p.stem.split("_", 1)
        audio[speaker_key(script, config)] = opus_copy(p)
    job = {"ecapa": list(ECAPA), "input": f"first {EMB_S:.0f} s, 16 kHz Opus {EMB_KBPS} kb/s, same for every clip",
           "audio": {k: base64.b64encode(v).decode() for k, v in audio.items()}}
    blob = base64.b64encode(zlib.compress(json.dumps(job).encode(), 9)).decode()
    src = SPEAKER_KERNEL.replace("__JOB__", blob)
    if len(src) >= 1_000_000:
        raise RuntimeError(f"speaker job is {len(src)} chars; Kaggle takes under 1 MB")
    log("speaker job", len(src), "chars,", len(audio), "clips")
    with httpx.Client() as c:
        st = kp._status(c, SPEAKER_SLUG)
        if st and st != "missing" and st not in kp.ENDED:   # "missing": no run of this name yet
            raise RuntimeError(f"{SPEAKER_SLUG} is still {st}; not pushing a second run")
        kp._push(src, c, SPEAKER_SLUG)
        t0 = time.time()
        log("pushed", SPEAKER_SLUG)
        while True:
            time.sleep(30)
            st = kp._status(c, SPEAKER_SLUG)
            if st in kp.ENDED and time.time() - t0 > 180:
                break
            if time.time() - t0 > wait_s:
                log("speaker run still", st)
                return False
        code, data = kp._call(c, "ListKernelSessionOutput", {"userName": kp._creds()[0], "kernelSlug": SPEAKER_SLUG,
                                                              "pageSize": 50})
        kd.mkdir(parents=True, exist_ok=True)
        for f in data.get("files") or []:
            name, url = str(f.get("fileName", "")), str(f.get("url", ""))
            if url.startswith("https://") and name == "result.json":
                (kd / "result.json").write_bytes(c.get(url, timeout=120, follow_redirects=True).content)
    if not (kd / "result.json").exists():
        log("speaker run ended", st, "with no result")
        return False
    r = json.loads((kd / "result.json").read_text())
    log("speaker:", "error " + r["speaker_error"][-300:] if r.get("speaker_error") else f"{len(r['speaker']['names'])} clips scored")
    return bool(r.get("speaker"))


def step_analyze(out: Path) -> None:
    kd = out / "kaggle"
    meta = json.loads((kd / "result.json").read_text())
    jp = json.loads((out / "job_pieces.json").read_text())
    cd = out / "clips"
    cd.mkdir(exist_ok=True)
    (out / "spectrograms").mkdir(exist_ok=True)
    clips = []
    for s in scripts():
        x, sr = read(out / "orpheus" / f"{s['id']}.wav")
        clips.append({"script": s["id"], "config": "orpheus_daniel", "audio": x, "sr": sr})
        for c in CONFIGS:
            y = stitch(kd, c["tag"], jp["groups"][s["id"]])
            if y is None:
                log("missing pieces for", c["name"], s["id"])
                continue
            clips.append({"script": s["id"], "config": c["name"], "audio": y, "sr": SR})
    texts = {s["id"]: s["text"] for s in scripts()}
    for cl in clips:
        p = cd / f"{cl['script']}_{cl['config']}.wav"
        p.write_bytes(wav_bytes(cl["audio"], cl["sr"]))
        cl["path"] = str(p)
    log("checking words of", len(clips), "clips (one Whisper request)")
    reps = speech_check.check_clips([{"text": texts[c["script"]], "audio": c["audio"], "sr": c["sr"]} for c in clips],
                                    purpose="benchmark")
    sp = meta.get("speaker") or {}
    if (out / "kaggle_speaker" / "result.json").exists():
        sp = json.loads((out / "kaggle_speaker" / "result.json").read_text()).get("speaker") or sp
    names = sp.get("names") or []

    def cos(a: str, b: str) -> float | None:
        if a in names and b in names:
            return sp["cos"][names.index(a)][names.index(b)]
        return None
    tag_of = {c["name"]: c["tag"] for c in CONFIGS}
    rows = []
    for cl, r in zip(clips, reps):
        x, sr = cl["audio"], cl["sr"]
        loud = audio_io.loudness(Path(cl["path"]))
        key = speaker_key(cl["script"], cl["config"])
        others = [f"O_{s['id']}" for s in scripts() if s["id"] != cl["script"]]
        w = r.get("whisper", {})
        row = {"script": cl["script"], "config": cl["config"], "sr": sr, "seconds": round(len(x) / sr, 2),
               "lufs": loud["integrated_lufs"], "true_peak_dbtp": loud["true_peak_dbtp"],
               "clipped_ratio": round(audio_io.clipping_ratio(x), 5), **pauses(x, sr), **spectral(x, sr),
               "words": r["tokens"], "verdict": r["verdict"], "reasons": r["reasons"],
               "whisper_wer": w.get("wer"), "whisper_issues": [(o["op"], o["script"], o["heard"]) for o in w.get("issues", [])],
               "local_wer": (r.get("local") or {}).get("wer"), "aligner_mean_p": (r.get("aligner") or {}).get("mean_score"),
               "speaker_cos_to_reference": cos(key, "O_ref"),
               "speaker_cos_to_orpheus_same_text": cos(key, "O_" + cl["script"]) if cl["config"] != "orpheus_daniel" else None,
               "speaker_cos_to_orpheus_other_texts": (round(float(np.mean([v for v in (cos(key, o) for o in others) if v is not None])), 4)
                                                      if names else None)}
        row["words_per_min"] = round(r["tokens"] / max(0.1, row["speech_s"]) * 60, 1)
        spectrogram_png(x, sr, out / "spectrograms" / f"{cl['script']}_{cl['config']}.png")
        rows.append(row)
        log(row["script"], row["config"], row["verdict"], "wer", row["whisper_wer"], "cos_ref", row["speaker_cos_to_reference"],
            ">8k", row["energy_above_8k_db"], "lufs", row["lufs"])
    summary = {}
    for name in ["orpheus_daniel"] + [c["name"] for c in CONFIGS]:
        rs = [r for r in rows if r["config"] == name]
        if not rs:
            continue

        def mean(k):
            v = [r[k] for r in rs if r[k] is not None]
            return round(float(np.mean(v)), 4) if v else None
        summary[name] = {"clips": len(rs), "passed_word_check": sum(r["verdict"] == "pass" for r in rs),
                         "word_errors": sum(len([i for i in r["whisper_issues"] if i[0] in ("missing", "wrong", "repeated", "inserted")]) for r in rs),
                         **{k: mean(k) for k in ("whisper_wer", "local_wer", "aligner_mean_p", "speaker_cos_to_reference",
                                                 "speaker_cos_to_orpheus_same_text", "speaker_cos_to_orpheus_other_texts",
                                                 "energy_above_8k_db", "rolloff_99_hz", "words_per_min", "pauses", "seconds")}}
    res = {"configs": CONFIGS, "kaggle": {k: meta.get(k) for k in ("versions", "gpu", "hashes_ok", "pip_s", "load_s", "secs", "errors", "sr")},
           "speaker_model": sp.get("model"), "speaker_error": meta.get("speaker_error"),
           "orpheus": json.loads((out / "orpheus" / "provenance.json").read_text()),
           "references": json.loads((out / "refs" / "info.json").read_text()),
           "whisper": {k: (reps[0].get("whisper") or {}).get(k) for k in ("model", "request_id", "cached")},
           "summary": summary, "clips": rows}
    (out / "analysis.json").write_text(json.dumps(res, indent=1))
    log(json.dumps(summary, indent=1))


# ------------------------------------------------------------------------------------------------ 4. blind
def step_blind(out: Path) -> None:
    an = json.loads((out / "analysis.json").read_text())
    bd = out / "blind"
    shutil.rmtree(bd, ignore_errors=True)
    bd.mkdir(exist_ok=True)
    key_seed = int.from_bytes(os.urandom(8), "big")
    rng = random.Random(key_seed)
    key = {"seed": key_seed, "target_lufs": None, "scripts": {}}
    for s in scripts():
        rows = [r for r in an["clips"] if r["script"] == s["id"]]
        # one gain per clip to the same integrated loudness; if any clip would peak over the ceiling, the whole
        # script's target comes down together, so the clips stay level with each other
        target = TARGET_LUFS
        for r in rows:
            if r["lufs"] is not None and r["true_peak_dbtp"] is not None:
                target = min(target, PEAK_CEILING_DB - (r["true_peak_dbtp"] - r["lufs"]))
        order = rows[:]
        rng.shuffle(order)
        key["scripts"][s["id"]] = {"target_lufs": round(target, 2), "letters": {}}
        for letter, r in zip("ABCDE", order):
            x, sr = read(out / "clips" / f"{s['id']}_{r['config']}.wav")
            g = 10 ** ((target - r["lufs"]) / 20)
            p = bd / f"{s['id']}_{letter}.wav"
            p.write_bytes(wav_bytes(x * g, sr))
            after = audio_io.loudness(p)
            key["scripts"][s["id"]]["letters"][letter] = {"config": r["config"], "gain_db": round(20 * np.log10(g), 2),
                                                          "lufs_after": after["integrated_lufs"],
                                                          "true_peak_after": after["true_peak_dbtp"], "sr": sr}
    kp = out / "blind_key.json"
    kp.write_text(json.dumps(key, indent=1, sort_keys=True))
    digest = hashlib.sha256(kp.read_bytes()).hexdigest()
    (out / "blind_key.sha256").write_text(digest)
    levels = {s: sorted(v["lufs_after"] for v in d["letters"].values()) for s, d in key["scripts"].items()}
    log("blind set ready; key sha256", digest, "levels after matching", levels)


def main() -> None:
    step, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    if step in ("orpheus", "all"):
        step_orpheus(out)
    if step in ("push", "all"):
        step_push(out)
    if step in ("collect", "all"):
        if not step_collect(out):
            return
    if step in ("analyze", "all"):
        step_analyze(out)
    if step in ("speaker", "all"):
        if step_speaker(out):
            step_analyze(out)          # again, now with the speaker scores (Whisper answers come from the cache)
    if step in ("blind", "all"):
        step_blind(out)


if __name__ == "__main__":
    main()
