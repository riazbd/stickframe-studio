"""Phase B automated voice evaluation and selection (owner 2026-12-15 22:58 UTC).

The owner will not listen to, rank or pick the voices; the studio picks for itself. This script scores the SAME
level-matched blind clips the audition used (20 clips: 4 scripts x 5 settings) with free, independent, automated
evaluators, adds timing and pause measures from the local aligner, and applies a scoring rule that is fixed in this
file before any result is read (RULE below). Nothing here is a human listening result, and no evaluator here proves
that a voice sounds natural to people; the evaluators are predictors that disagree with people often enough that the
selection is reported with its evidence, its agreement between evaluators and a confidence level.

Evaluators (all free; weights or code pinned):
  - DNSMOS P.835 and P.808 (Microsoft, MIT; ONNX inside the speechmos 0.0.1.1 wheel): SIG, BAK, OVRL, P808
  - Distill-MOS (Microsoft, MIT; weights inside the distillmos 0.9.1 wheel): one quality MOS
  - Audiobox Aesthetics (Meta, CC-BY-4.0; HF revision pinned): production quality, content enjoyment, ...
  - TorchAudio SQUIM objective (reference free STOI / PESQ / SI-SDR estimates)
  - Qwen2-Audio-7B-Instruct (Apache-2.0; HF revision pinned) as an audio-listening judge: 1-9 ratings read from the
    model's own probabilities for the digits (no sampling), plus pairwise "which sounds more natural" in both orders
  - ECAPA speaker embeddings (pinned) on the lossless clips, for identity and consistency
  - Praat (parselmouth) pitch, jitter, shimmer and harmonics-to-noise; the local wav2vec2 aligner for pauses
The Whisper word check and the band-width measures come from the benchmark already run (analysis.json).

Data route, lossless: the four Orpheus clips and the Orpheus reference line go to Kaggle as FLAC inside four small
private CPU "carrier" runs (a run's source must stay under 1 MB). The sixteen Chatterbox clips are rebuilt inside
the evaluation run from the benchmark run's own output pieces, exactly as voice_bench.py stitched and levelled them,
and each rebuilt clip must match the blind WAV's PCM SHA-256 (or differ by at most one 16-bit step) before it is
scored.

Run on the development box from /src:
  PYTHONPATH=/src python bench/voice/voice_eval.py all /work/bench/voice
Steps: carriers, push, collect, dnsmos, anchors, local, score.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import random
import sys
import time
import wave
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import voice_bench as vb  # noqa: E402

EVAL_SLUG = "stickframe-voice-eval"
CARRIER_PREFIX = "stickframe-voice-carrier-"
MAX_SRC = 1_000_000
EVAL_TIMEOUT_S = 90 * 60

QWEN = ("Qwen/Qwen2-Audio-7B-Instruct", "0a095220c30b7b31434169c3086508ef3ea5bf0a", "apache-2.0")
AESTHETICS = ("facebook/audiobox-aesthetics", "9b1dd8e5df9af7216e836a98974fe3b82c56ded6", "cc-by-4.0")
PIP = ["onnxruntime==1.23.2", "speechmos==0.0.1.1", "distillmos==0.9.1", "audiobox_aesthetics==0.0.4", "praat-parselmouth==0.4.7",
       vb.ECAPA[2]]

STYLE_WORDS = {
    "conversational": "casual and conversational, like talking to a friend",
    "reflective": "calm, warm and reflective",
    "energetic hook": "energetic and punchy, grabbing attention in the first seconds",
    "serious persuasive": "serious, steady and persuasive",
}

# The judge's questions. Each is answered with one digit; the score is the expected digit under the model's own
# probabilities for 1..9 at the first answer position (greedy, no sampling, so a rerun gives the same numbers).
QUESTIONS = {
    "natural": "How natural and human does this narrator sound, as opposed to synthetic or robotic? "
               "1 means clearly robotic, 9 means indistinguishable from a skilled human narrator.",
    "prosody": "How natural are the intonation and rhythm: pitch movement, stress on the right words and "
               "sentence endings? 1 means flat or odd, 9 means fully natural.",
    "pacing": "How well paced is the delivery for narration, including the pauses between sentences? "
              "1 means rushed or dragging, 9 means ideal.",
    "clarity": "How clearly and correctly are the words pronounced? 1 means hard to follow, 9 means perfectly clear.",
    "artifacts": "How free is this recording from audio problems such as glitches, clicks, distortion, a muffled or "
                 "metallic sound? 1 means severe problems, 9 means none at all.",
    "style": "This narration is meant to sound {style}. How well does the delivery fit that intent? "
             "1 means not at all, 9 means perfectly.",
}
PAIR_Q = ("Audio 1 and Audio 2 are two narrators reading the same script. Which one sounds more like a natural, "
          "skilled human narrator? Answer with only the number 1 or 2.")
CRITIQUE_Q = ("In one or two sentences, describe how natural this narration sounds and name anything robotic, "
              "monotone, rushed, glitchy or muffled.")

# ------------------------------------------------------------------------------------------------ the rule
# Fixed 2026-12-15 before the evaluation run was pushed. Every metric is z-scored across the five settings within a
# script (so a script that every voice finds hard counts the same as an easy one), the z-scores of a family are
# averaged, and the families are weighted. A setting's overall score is the mean of its four script scores.
RULE = {
    "version": "2026-12-15.1",
    "families": {
        # independent quality / naturalness predictors, each counted once so that no single tool decides
        "naturalness": {"weight": 0.40, "metrics": ["dnsmos_ovrl", "dnsmos_sig", "dnsmos_p808", "distillmos",
                                                    "aes_pq", "aes_ce", "qwen_natural", "qwen_pairwise"]},
        "prosody": {"weight": 0.20, "metrics": ["qwen_prosody", "qwen_pacing", "pause_placement"]},
        "style": {"weight": 0.10, "metrics": ["qwen_style"]},
        "pronunciation": {"weight": 0.15, "metrics": ["word_accuracy", "aligner_mean_p", "squim_stoi",
                                                      "qwen_clarity"]},
        "artifacts": {"weight": 0.10, "metrics": ["qwen_artifacts", "squim_si_sdr", "bandwidth", "no_clipping"]},
        "identity": {"weight": 0.05, "metrics": ["ecapa_to_reference"]},
    },
    # per-style choice among the Chatterbox 24 kHz performance settings (same reference, so the same voice)
    "style_weights": {"naturalness": 0.35, "style": 0.30, "prosody": 0.20, "pronunciation": 0.10,
                      "artifacts": 0.05},
    "gates": {"max_word_error_rate": 0.01, "max_clipped_ratio": 0.001, "min_ecapa_to_reference": 0.70,
              "min_ecapa_to_default_same_text": 0.85},
    "bandwidth_cap_hz": 8000,
    "bootstrap": 4000,
    "confidence": {"high": 0.80, "medium": 0.60},
}


def log(*a) -> None:
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def pcm_sha(p: Path) -> str:
    with wave.open(str(p), "rb") as w:
        return hashlib.sha256(w.readframes(w.getnframes())).hexdigest()


def blind_key(out: Path) -> dict:
    return json.loads((out / "blind_key.json").read_text())


def letters(out: Path) -> list[tuple[str, str, str]]:
    """(script, letter, config) for every blind clip."""
    k = blind_key(out)
    return [(s, l, v["config"]) for s, d in sorted(k["scripts"].items()) for l, v in sorted(d["letters"].items())]


# ------------------------------------------------------------------------------------------------ 1. carriers
CARRIER_SRC = r'''
import base64, hashlib, os
D = base64.b64decode("__B64__")
assert hashlib.sha256(D).hexdigest() == "__SHA__"
open(os.path.join("/kaggle/working", "__NAME__"), "wb").write(D)
print("wrote __NAME__", len(D))
'''


def carrier_files(out: Path) -> dict[str, Path]:
    """name on Kaggle -> local WAV. The Orpheus blind clips and the Orpheus reference line."""
    files = {f"{s}_{l}.flac": out / "blind" / f"{s}_{l}.wav" for s, l, c in letters(out) if c == "orpheus_daniel"}
    files["O_ref.flac"] = out / "orpheus" / "ref.wav"
    return files


def carrier_sources(out: Path) -> dict[str, str]:
    srcs = {}
    for i, (name, p) in enumerate(sorted(carrier_files(out).items())):
        data = vb.flac(p)
        src = (CARRIER_SRC.replace("__B64__", base64.b64encode(data).decode())
               .replace("__SHA__", hashlib.sha256(data).hexdigest()).replace("__NAME__", name))
        if len(src) >= MAX_SRC:
            raise RuntimeError(f"carrier for {name} is {len(src)} chars; Kaggle takes under 1 MB")
        srcs[f"{CARRIER_PREFIX}{i}"] = src
    return srcs


def save_kernel(c, slug: str, src: str, gpu: bool, sources: list[str], timeout_s: int) -> None:
    from backend.painting import kaggle_painter as kp
    user = kp._creds()[0]
    body = {"slug": f"{user}/{slug}", "newTitle": slug, "text": src, "language": "python", "kernelType": "script",
            "isPrivate": True, "enableGpu": gpu, "enableTpu": False, "enableInternet": True,
            "datasetDataSources": [], "competitionDataSources": [], "kernelDataSources": sources,
            "modelDataSources": [], "categoryIds": [], "kernelExecutionType": "SAVE_AND_RUN_ALL",
            "sessionTimeoutSeconds": int(timeout_s)}
    code, data = kp._call(c, "SaveKernel", body)
    err = data.get("error")
    if isinstance(err, dict):
        err = err.get("message") or str(err)
    if err or code >= 400:
        raise RuntimeError(f"Kaggle refused {slug}: {str(err or code)[:200]}")


def wait_end(c, slug: str, since: float, wait_s: float) -> str:
    from backend.painting import kaggle_painter as kp
    t0 = time.time()
    while True:
        st = kp._status(c, slug)
        if st in kp.ENDED and time.time() - since > 120:
            return st
        if time.time() - t0 > wait_s:
            return st
        time.sleep(20)


def list_outputs(c, slug: str) -> list[dict]:
    from backend.painting import kaggle_painter as kp
    code, data = kp._call(c, "ListKernelSessionOutput", {"userName": kp._creds()[0], "kernelSlug": slug,
                                                         "pageSize": 100})
    if code >= 400:
        raise RuntimeError(f"output list of {slug} failed: HTTP {code}")
    return data.get("files") or []


def step_carriers(out: Path) -> bool:
    """Push each carrier once (bounded: one try, then report), wait for all, and check each made its file."""
    import httpx
    from backend.painting import kaggle_painter as kp
    ed = out / "eval"
    ed.mkdir(parents=True, exist_ok=True)
    state_p = ed / "carriers.json"
    state = json.loads(state_p.read_text()) if state_p.exists() else {}
    srcs = carrier_sources(out)
    names = {slug: n for slug, n in zip(sorted(srcs), sorted(carrier_files(out)))}
    with httpx.Client() as c:
        for slug, src in sorted(srcs.items()):
            sha = hashlib.sha1(src.encode()).hexdigest()
            if state.get(slug, {}).get("sha1") == sha and state[slug].get("ok"):
                continue
            st = kp._status(c, slug)
            if st in ("queued", "running"):
                log(slug, "is", st, "- waiting for it instead of pushing again")
            else:
                for attempt in range(6):        # bounded: a "session count" refusal waits for a free place
                    try:
                        save_kernel(c, slug, src, gpu=False, sources=[], timeout_s=20 * 60)
                        break
                    except RuntimeError as e:
                        if "session" not in str(e).lower() or attempt == 5:
                            raise
                        log(slug, "waiting for a free run place:", str(e)[:120])
                        time.sleep(60)
                state[slug] = {"sha1": sha, "pushed_at": time.time(), "file": names[slug]}
                state_p.write_text(json.dumps(state, indent=1))
                log("pushed", slug, "carrying", names[slug], len(src), "chars")
        for slug in sorted(srcs):
            if state[slug].get("ok"):
                continue
            st = wait_end(c, slug, state[slug]["pushed_at"], 25 * 60)
            files = [str(f.get("fileName", "")) for f in list_outputs(c, slug)]
            ok = st == "complete" and names[slug] in [os.path.basename(f) for f in files]
            state[slug].update({"status": st, "ok": ok})
            state_p.write_text(json.dumps(state, indent=1))
            log(slug, st, "ok" if ok else f"NOT OK, files {files}")
    return all(v.get("ok") for v in state.values())


# ------------------------------------------------------------------------------------------------ 2. evaluation run
EVAL_KERNEL = r'''
import base64, glob, hashlib, importlib.metadata as md, json, math, os, subprocess, sys, time, traceback, wave, zlib
OUT = "/kaggle/working"
JOB = json.loads(zlib.decompress(base64.b64decode("__JOB__")))
R = {"errors": {}, "secs": {}, "versions": {}, "clips": {}, "verify": {}}
def save():
    json.dump(R, open(os.path.join(OUT, "result.json"), "w"))
def ver(*names):
    for n in names:
        try: R["versions"][n] = md.version(n)
        except Exception: pass
T0 = time.time()
try:
    p = subprocess.run([sys.executable, "-m", "pip", "install", "-q"] + JOB["pip"], capture_output=True, text=True)
    R["pip_rc"] = p.returncode
    if p.returncode: R["errors"]["pip"] = (p.stdout + p.stderr)[-1500:]
except Exception:
    R["errors"]["pip"] = traceback.format_exc()[-1500:]
R["secs"]["pip"] = round(time.time() - T0, 1)
import numpy as np, soundfile as sf, torch
ver("numpy", "torch", "torchaudio", "transformers", "librosa", "soundfile", "huggingface-hub", "accelerate",
    "speechmos", "distillmos", "xls-r-sqa", "audiobox_aesthetics", "praat-parselmouth", "speechbrain", "onnxruntime")
R["gpu"] = [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())]
save()

# ---- clips: Orpheus from the carriers, Chatterbox rebuilt from the benchmark pieces
def find(name):
    hits = glob.glob("/kaggle/input/**/" + name, recursive=True)
    return hits[0] if hits else None
def i16(x):
    return (np.clip(x, -1, 1) * 32767).astype("<i2")
def rd16(path):
    with wave.open(path, "rb") as w:
        assert w.getsampwidth() == 2 and w.getnchannels() == 1, path
        return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0, w.getframerate()
CLIPS = {}
for key, c in JOB["clips"].items():
    try:
        if c["config"] == "orpheus_daniel":
            pcm, sr = sf.read(find(key + ".flac"), dtype="int16")
            pcm = np.asarray(pcm, dtype="<i2")
        else:
            gap = np.zeros(int(JOB["join_pause_s"] * JOB["sr"]), dtype=np.float32)
            parts = []
            for i in c["pieces"]:
                x, sr = rd16(find("%sv%03d.wav" % (c["tag"], i)))
                parts += [x, gap]
            clip = i16(np.concatenate(parts[:-1]))                 # clips/<script>_<config>.wav
            x = clip.astype(np.float32) / 32768.0                   # read back
            g = 10 ** ((c["target"] - c["lufs"]) / 20)
            pcm = i16(x * g)                                        # blind/<script>_<letter>.wav
        sha = hashlib.sha256(pcm.tobytes()).hexdigest()
        ok = sha == c["pcm_sha256"]
        R["verify"][key] = {"sha_match": ok, "samples": int(len(pcm)), "expected_samples": c["samples"]}
        if not ok and len(pcm) == c["samples"]:
            R["verify"][key]["note"] = "length matches, hash differs"
        CLIPS[key] = {"x": pcm.astype(np.float32) / 32768.0, "sr": int(sr), "config": c["config"], "script": c["script"]}
    except Exception:
        R["errors"]["clip_" + key] = traceback.format_exc()[-800:]
REF = None
try:
    w, sr = sf.read(find("O_ref.flac"), dtype="float32")
    REF = (np.asarray(w, dtype=np.float32), int(sr))
except Exception:
    R["errors"]["ref"] = traceback.format_exc()[-800:]
R["n_clips"] = len(CLIPS)
save()
if len(CLIPS) != len(JOB["clips"]):
    R["fatal"] = "not every clip could be loaded"
    save(); raise SystemExit(0)

import torchaudio
# ---- known-worse copies ("anchors"): if an evaluator cannot score these below their source, its verdict on the
# real clips means little. Same level as the source; fixed seed.
def anchors():
    import parselmouth
    from parselmouth.praat import call
    rng = np.random.default_rng(20261215)
    for base in JOB.get("anchors") or []:
        c = CLIPS[base]
        x, sr = c["x"], c["sr"]
        rms = float(np.sqrt(np.mean(x ** 2)) + 1e-9)
        t = torch.from_numpy(np.ascontiguousarray(x))[None]
        made = {}
        y = t
        for _ in range(4):
            y = torchaudio.functional.lowpass_biquad(y, sr, 3400.0)
        made["lowpass3k"] = y[0].numpy()
        made["noise15db"] = x + rng.normal(0, rms / 10 ** (15 / 20), len(x)).astype(np.float32)
        n8 = torchaudio.functional.resample(t, sr, 8000)
        q = torchaudio.functional.mu_law_decoding(torchaudio.functional.mu_law_encoding(n8.clamp(-1, 1), 64), 64)
        made["codec8k"] = torchaudio.functional.resample(q, 8000, sr)[0].numpy()[: len(x)]
        snd = parselmouth.Sound(x.astype(np.float64), sampling_frequency=sr)
        man = call(snd, "To Manipulation", 0.01, 65, 400)
        pt = call(man, "Extract pitch tier")
        f0 = snd.to_pitch(time_step=0.01, pitch_floor=65, pitch_ceiling=400).selected_array["frequency"]
        call(pt, "Formula", "%.3f" % float(np.median(f0[f0 > 0])))
        call([pt, man], "Replace pitch tier")
        made["monotone"] = np.asarray(call(man, "Get resynthesis (overlap-add)").values[0], dtype=np.float32)[: len(x)]
        for kind, y in made.items():
            y = np.asarray(y, dtype=np.float32)
            y = y * (rms / (float(np.sqrt(np.mean(y ** 2))) + 1e-9))
            CLIPS["%s~%s" % (base, kind)] = {"x": np.clip(y, -1, 1), "sr": sr, "config": "anchor:" + kind,
                                            "script": c["script"], "anchor": base}
if JOB.get("anchors"):
    try:
        anchors()
    except Exception:
        R["errors"]["anchors"] = traceback.format_exc()[-1500:]
    R["n_anchors"] = sum(1 for c in CLIPS.values() if c.get("anchor"))
    save()
def to16(x, sr):
    t = torch.from_numpy(np.ascontiguousarray(x))[None]
    return torchaudio.functional.resample(t, sr, 16000)[0].numpy().astype(np.float32) if sr != 16000 else x
X16 = {k: np.clip(to16(c["x"], c["sr"]), -1, 1) for k, c in CLIPS.items()}
def put(k, **kw):
    R["clips"].setdefault(k, {}).update({a: (None if b is None else round(float(b), 4)) for a, b in kw.items()})

def stage(name, fn):
    if JOB.get("stages") and name not in JOB["stages"]:
        return
    t = time.time()
    try:
        fn()
    except Exception:
        R["errors"][name] = traceback.format_exc()[-1500:]
    R["secs"][name] = round(time.time() - t, 1)
    save()
    if torch.cuda.is_available(): torch.cuda.empty_cache()

def s_dnsmos():
    from speechmos import dnsmos
    for k, x in X16.items():
        r = dnsmos.run(x, 16000)
        put(k, dnsmos_ovrl=r["ovrl_mos"], dnsmos_sig=r["sig_mos"], dnsmos_bak=r["bak_mos"], dnsmos_p808=r["p808_mos"])
stage("dnsmos", s_dnsmos)

def s_distill():
    import distillmos
    m = distillmos.ConvTransformerSQAModel().eval()
    with torch.no_grad():
        for k, x in X16.items():
            put(k, distillmos=m(torch.from_numpy(x)[None]).item())
stage("distillmos", s_distill)

def s_aes():
    from huggingface_hub import snapshot_download
    from audiobox_aesthetics.infer import AesPredictor
    from audiobox_aesthetics.model.aes import AesMultiOutput
    d = snapshot_download(JOB["aesthetics"][0], revision=JOB["aesthetics"][1], local_dir="/tmp/aes")
    class Local(AesPredictor):
        def setup_model(self):
            from audiobox_aesthetics.infer import Normalize, AXES_NAME
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            m = AesMultiOutput.from_pretrained(d).to(self.device).eval()
            self.model = m
            self.target_transform = {a: Normalize(mean=m.target_transform[a]["mean"], std=m.target_transform[a]["std"]) for a in AXES_NAME}
    pr = Local(checkpoint_pth=None, precision="fp32")
    for k, c in CLIPS.items():
        r = pr.forward([{"path": torch.from_numpy(c["x"])[None], "sample_rate": c["sr"]}])[0]
        put(k, aes_pq=r.get("PQ"), aes_pc=r.get("PC"), aes_ce=r.get("CE"), aes_cu=r.get("CU"))
stage("aesthetics", s_aes)

def s_squim():
    from torchaudio.pipelines import SQUIM_OBJECTIVE
    m = SQUIM_OBJECTIVE.get_model().eval()
    with torch.no_grad():
        for k, x in X16.items():
            stoi, pesq, sisdr = m(torch.from_numpy(x)[None])
            put(k, squim_stoi=stoi.item(), squim_pesq=pesq.item(), squim_si_sdr=sisdr.item())
stage("squim", s_squim)

def s_praat():
    import parselmouth
    from parselmouth.praat import call
    R["f0"] = {}
    for k, c in CLIPS.items():
        snd = parselmouth.Sound(c["x"].astype(np.float64), sampling_frequency=c["sr"])
        pitch = snd.to_pitch(time_step=0.01, pitch_floor=65, pitch_ceiling=400)
        f0 = pitch.selected_array["frequency"]
        v = f0[f0 > 0]
        st = 12 * np.log2(v / 100.0) if len(v) else np.array([0.0])
        pp = call(snd, "To PointProcess (periodic, cc)", 65, 400)
        jit = call(pp, "Get jitter (local)", 0, 0, 0.0001, 0.02, 1.3)
        shim = call([snd, pp], "Get shimmer (local)", 0, 0, 0.0001, 0.02, 1.3, 1.6)
        hnr = call(snd.to_harmonicity_cc(time_step=0.01, minimum_pitch=65), "Get mean", 0, 0)
        frame = int(0.05 * c["sr"])
        n = len(c["x"]) // frame
        rms = np.sqrt(np.mean(c["x"][: n * frame].reshape(n, frame) ** 2, axis=1) + 1e-12)
        db = 20 * np.log10(rms)
        loud = db[db > db.max() - 35]
        put(k, f0_median_hz=float(np.median(v)) if len(v) else None, f0_sd_st=float(np.std(st)),
            f0_range_st=float(np.percentile(st, 95) - np.percentile(st, 5)), voiced_ratio=len(v) / max(1, len(f0)),
            jitter_local=jit, shimmer_local=shim, hnr_db=hnr, loudness_sd_db=float(np.std(loud)))
        R["f0"][k] = {"t0": float(pitch.xs()[0]) if len(f0) else 0.0, "step": 0.01,
                      "hz": [round(float(a), 1) for a in f0]}
stage("praat", s_praat)

def s_ecapa():
    if not hasattr(torchaudio, "list_audio_backends"):
        torchaudio.list_audio_backends = lambda: ["soundfile"]
    from huggingface_hub import snapshot_download
    from speechbrain.inference.speaker import EncoderClassifier
    snapshot_download(JOB["ecapa"][0], revision=JOB["ecapa"][1], local_dir="/tmp/ecapa_src")
    enc = EncoderClassifier.from_hparams(source="/tmp/ecapa_src", savedir="/tmp/ecapa",
                                         overrides={"pretrained_path": "/tmp/ecapa_src"}, run_opts={"device": "cpu"})
    embs = {}
    items = list(X16.items())
    if REF is not None:
        items.append(("O_ref", to16(REF[0], REF[1])))
    for k, x in items:
        e = enc.encode_batch(torch.from_numpy(np.ascontiguousarray(x))[None]).squeeze().float()
        embs[k] = e / e.norm()
    names = sorted(embs)
    M = torch.stack([embs[n] for n in names])
    R["ecapa"] = {"names": names, "cos": [[round(float(v), 4) for v in row] for row in (M @ M.T)],
                  "input": "whole lossless clip, 16 kHz"}
stage("ecapa", s_ecapa)

def s_qwen():
    from huggingface_hub import snapshot_download
    from transformers import AutoProcessor, Qwen2AudioForConditionalGeneration
    d = snapshot_download(JOB["qwen"][0], revision=JOB["qwen"][1], local_dir="/tmp/qwen2a")
    R["secs"]["qwen_download"] = round(time.time() - T0, 1)
    proc = AutoProcessor.from_pretrained(d)
    kw = {"device_map": "auto", "max_memory": {0: "13GiB", 1: "14GiB", "cpu": "24GiB"}}
    try:
        model = Qwen2AudioForConditionalGeneration.from_pretrained(d, dtype=torch.float16, **kw).eval()
    except TypeError:
        model = Qwen2AudioForConditionalGeneration.from_pretrained(d, torch_dtype=torch.float16, **kw).eval()
    tok = proc.tokenizer
    digit = [tok.convert_tokens_to_ids(str(i)) for i in range(1, 10)]
    R["qwen_digit_ids"] = digit
    dev = next(model.parameters()).device
    def prompt(n, q):
        a = "".join("Audio %d: <|audio_bos|><|AUDIO|><|audio_eos|>\n" % (i + 1) for i in range(n))
        return ("<|im_start|>system\nYou are a helpful assistant.<|im_end|>\n<|im_start|>user\n" + a + q +
                "<|im_end|>\n<|im_start|>assistant\n")
    def inputs(text, audios):
        try:
            i = proc(text=text, audio=audios, sampling_rate=16000, return_tensors="pt", padding=True)
        except TypeError:
            i = proc(text=text, audios=audios, sampling_rate=16000, return_tensors="pt", padding=True)
        return {k: (v.to(dev) if hasattr(v, "to") else v) for k, v in i.items()}
    @torch.no_grad()
    def last_logits(text, audios):
        out = model(**inputs(text, audios))
        return out.logits[0, -1].float()
    qs = JOB["questions"]
    R["qwen"] = {"abs": {}, "pairs": [], "critique": {}, "digit_mass": {}}
    for k, x in X16.items():
        style = JOB["styles"][CLIPS[k]["script"]]
        row, mass = {}, []
        for name, q in qs.items():
            lg = last_logits(prompt(1, q.replace("{style}", style) + " Answer with a single digit from 1 to 9."), [x])
            pr_all = torch.softmax(lg, -1)
            p = torch.softmax(lg[digit], -1)
            row[name] = float((p * torch.arange(1, 10, dtype=p.dtype, device=p.device)).sum())
            mass.append(float(pr_all[digit].sum()))
        R["qwen"]["abs"][k] = {a: round(b, 4) for a, b in row.items()}
        R["qwen"]["digit_mass"][k] = round(min(mass), 4)
        save()
    one, two = tok.convert_tokens_to_ids("1"), tok.convert_tokens_to_ids("2")
    by_script = {}
    for k, c in CLIPS.items():
        if not c.get("anchor"):
            by_script.setdefault(c["script"], []).append(k)
    for k, c in CLIPS.items():
        if c.get("anchor"):        # each known-worse copy against its own source, both orders
            for a, b in ((k, c["anchor"]), (c["anchor"], k)):
                lg = last_logits(prompt(2, JOB["pair_q"]), [X16[a], X16[b]])
                p1 = float(torch.softmax(lg[[one, two]], -1)[0])
                R["qwen"]["pairs"].append({"script": "anchor", "first": a, "second": b, "p_first": round(p1, 4)})
    for s, ks in sorted(by_script.items()):
        for a in ks:
            for b in ks:
                if a == b: continue
                lg = last_logits(prompt(2, JOB["pair_q"]), [X16[a], X16[b]])
                p1 = float(torch.softmax(lg[[one, two]], -1)[0])
                R["qwen"]["pairs"].append({"script": s, "first": a, "second": b, "p_first": round(p1, 4)})
        save()
    for k, x in X16.items():
        if CLIPS[k].get("anchor") and not k.endswith("~monotone"):
            continue
        i = inputs(prompt(1, JOB["critique_q"]), [x])
        with torch.no_grad():
            g = model.generate(**i, max_new_tokens=70, do_sample=False)
        R["qwen"]["critique"][k] = tok.decode(g[0, i["input_ids"].shape[1]:], skip_special_tokens=True).strip()[:400]
    save()
stage("qwen", s_qwen)
R["secs"]["total"] = round(time.time() - T0, 1)
save()
'''


def build_job(out: Path) -> dict:
    an = json.loads((out / "analysis.json").read_text())
    jp = json.loads((out / "job_pieces.json").read_text())
    tags = {c["name"]: c["tag"] for c in vb.CONFIGS}
    rows = {(r["script"], r["config"]): r for r in an["clips"]}
    clips = {}
    for s, l, cfg in letters(out):
        r = rows[(s, cfg)]
        # the same target voice_bench.step_blind computed for the script, from the same rounded numbers
        target = vb.TARGET_LUFS
        for rr in an["clips"]:
            if rr["script"] == s and rr["lufs"] is not None and rr["true_peak_dbtp"] is not None:
                target = min(target, vb.PEAK_CEILING_DB - (rr["true_peak_dbtp"] - rr["lufs"]))
        p = out / "blind" / f"{s}_{l}.wav"
        with wave.open(str(p), "rb") as w:
            n = w.getnframes()
        clips[f"{s}_{l}"] = {"script": s, "letter": l, "config": cfg, "tag": tags.get(cfg),
                             "pieces": jp["groups"][s], "lufs": r["lufs"], "target": target,
                             "pcm_sha256": pcm_sha(p), "samples": n}
    styles = {s["id"]: STYLE_WORDS[s["style"]] for s in vb.scripts()}
    return {"pip": PIP, "qwen": list(QWEN), "aesthetics": list(AESTHETICS), "ecapa": list(vb.ECAPA),
            "clips": clips, "styles": styles, "questions": QUESTIONS, "pair_q": PAIR_Q, "critique_q": CRITIQUE_Q,
            "join_pause_s": vb.cbx.JOIN_PAUSE_S, "sr": vb.SR, "blind_key_sha256": (out / "blind_key.sha256").read_text().strip()}


def eval_source(out: Path, stages: list[str] | None = None) -> str:
    job = build_job(out)
    if stages:
        job["stages"] = stages
    blob = base64.b64encode(zlib.compress(json.dumps(job).encode(), 9)).decode()
    src = EVAL_KERNEL.replace("__JOB__", blob)
    if len(src) >= MAX_SRC:
        raise RuntimeError(f"evaluation source is {len(src)} chars")
    return src


def verify_rebuild(out: Path) -> dict:
    """The same rebuild the Kaggle run does, here on the benchmark pieces already copied to the dev box. Run before
    the push so a mismatch is found for free."""
    job = build_job(out)
    kd = out / "kaggle"
    res = {}
    for key, c in job["clips"].items():
        if c["config"] == "orpheus_daniel":
            continue
        gap = np.zeros(int(job["join_pause_s"] * job["sr"]), dtype=np.float32)
        parts = []
        for i in c["pieces"]:
            with wave.open(str(kd / f"{c['tag']}v{i:03d}.wav"), "rb") as w:
                parts += [np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0, gap]
        clip = (np.clip(np.concatenate(parts[:-1]), -1, 1) * 32767).astype("<i2")
        x = clip.astype(np.float32) / 32768.0
        pcm = (np.clip(x * 10 ** ((c["target"] - c["lufs"]) / 20), -1, 1) * 32767).astype("<i2")
        res[key] = hashlib.sha256(pcm.tobytes()).hexdigest() == c["pcm_sha256"]
    return res


def step_push(out: Path) -> None:
    import httpx
    from backend.painting import kaggle_painter as kp
    rb = verify_rebuild(out)
    if not all(rb.values()):
        raise RuntimeError(f"rebuild does not match the blind clips: {rb}")
    log("rebuild check: all", len(rb), "Chatterbox clips match the blind WAVs byte for byte")
    ed = out / "eval"
    ed.mkdir(parents=True, exist_ok=True)
    src = eval_source(out)
    user = kp._creds()[0]
    sources = [f"{user}/{vb.SLUG}"] + [f"{user}/{s}" for s in sorted(carrier_sources(out))]
    (ed / "rule.json").write_text(json.dumps(RULE, indent=1))
    (ed / "eval_src_sha1.txt").write_text(hashlib.sha1(src.encode()).hexdigest())
    with httpx.Client() as c:
        st = kp._status(c, EVAL_SLUG)
        if st in ("queued", "running"):
            log("an evaluation run is already", st)
            return
        save_kernel(c, EVAL_SLUG, src, gpu=True, sources=sources, timeout_s=EVAL_TIMEOUT_S)
    (ed / "pushed_at.txt").write_text(str(time.time()))
    for f in ("result.json",):
        (ed / f).unlink(missing_ok=True)
    log("pushed", EVAL_SLUG, len(src), "chars, sources", sources)


def step_collect(out: Path, wait_s: float = 100 * 60) -> bool:
    import httpx
    ed = out / "eval"
    if (ed / "result.json").exists():
        return True
    since = float((ed / "pushed_at.txt").read_text())
    with httpx.Client() as c:
        st = wait_end(c, EVAL_SLUG, since, wait_s)
        log("evaluation run:", st)
        for f in list_outputs(c, EVAL_SLUG):
            name, url = str(f.get("fileName", "")), str(f.get("url", ""))
            if url.startswith("https://") and os.path.basename(name) == "result.json":
                (ed / "result.json").write_bytes(c.get(url, timeout=120, follow_redirects=True).content)
    if not (ed / "result.json").exists():
        return False
    r = json.loads((ed / "result.json").read_text())
    log("errors:", {k: v[-300:] for k, v in r.get("errors", {}).items()})
    log("secs:", r.get("secs"), "verify:", sum(v["sha_match"] for v in r.get("verify", {}).values()), "of",
        len(r.get("verify", {})))
    return True


DNSMOS_SLUG = "stickframe-voice-eval-dnsmos"


def step_dnsmos(out: Path, wait_s: float = 40 * 60) -> bool:
    """Run 2026-12-15 23:12: DNSMOS could not load (Kaggle's image has no onnxruntime and the first run did not
    install it). The same clips, rebuilt and checked the same way, scored by DNSMOS alone on a CPU run."""
    import httpx
    from backend.painting import kaggle_painter as kp
    ed = out / "eval"
    rp = ed / "result_dnsmos.json"
    if rp.exists() and json.loads(rp.read_text()).get("clips"):
        return True
    src = eval_source(out, stages=["dnsmos"])
    user = kp._creds()[0]
    sources = [f"{user}/{vb.SLUG}"] + [f"{user}/{s}" for s in sorted(carrier_sources(out))]
    with httpx.Client() as c:
        st = kp._status(c, DNSMOS_SLUG)
        if st in ("queued", "running"):
            log(DNSMOS_SLUG, "is already", st)
            since = time.time() - 200
        else:
            save_kernel(c, DNSMOS_SLUG, src, gpu=False, sources=sources, timeout_s=30 * 60)
            since = time.time()
            log("pushed", DNSMOS_SLUG)
        st = wait_end(c, DNSMOS_SLUG, since, wait_s)
        for f in list_outputs(c, DNSMOS_SLUG):
            name, url = str(f.get("fileName", "")), str(f.get("url", ""))
            if url.startswith("https://") and os.path.basename(name) == "result.json":
                rp.write_bytes(c.get(url, timeout=120, follow_redirects=True).content)
    if not rp.exists():
        log("dnsmos run", st, "with no result")
        return False
    r = json.loads(rp.read_text())
    log("dnsmos:", st, "errors", {k: v[-300:] for k, v in r.get("errors", {}).items()}, "verify",
        sum(v["sha_match"] for v in r.get("verify", {}).values()))
    return bool(r.get("clips"))


ANCHOR_SLUG = "stickframe-voice-eval-anchors"
ANCHOR_BASES = ["s1_B", "s1_C", "s3_D", "s3_A"]     # Orpheus and Chatterbox 24 kHz, conversational and energetic


def step_anchors(out: Path, wait_s: float = 100 * 60) -> bool:
    """Added 2026-12-15 23:30 after the first run: the audio judge's scores barely moved between the five settings
    and its pairwise answers leaned to the second clip about four times in five. This run checks every evaluator
    against known-worse copies of four clips (band-limited to 3.4 kHz, noise at 15 dB, an 8 kHz 6-bit codec, and
    the pitch flattened to a monotone), so the report can say which evaluators notice a clear fault at all. It
    rescored the real clips too, which also shows whether a rerun gives the same numbers."""
    import httpx
    from backend.painting import kaggle_painter as kp
    ed = out / "eval"
    rp = ed / "result_anchors.json"
    if rp.exists() and json.loads(rp.read_text()).get("clips"):
        return True
    job = build_job(out)
    job["anchors"] = ANCHOR_BASES
    blob = base64.b64encode(zlib.compress(json.dumps(job).encode(), 9)).decode()
    src = EVAL_KERNEL.replace("__JOB__", blob)
    user = kp._creds()[0]
    sources = [f"{user}/{vb.SLUG}"] + [f"{user}/{s}" for s in sorted(carrier_sources(out))]
    with httpx.Client() as c:
        st = kp._status(c, ANCHOR_SLUG)
        if st in ("queued", "running"):
            log(ANCHOR_SLUG, "is already", st)
            since = time.time() - 200
        else:
            save_kernel(c, ANCHOR_SLUG, src, gpu=True, sources=sources, timeout_s=EVAL_TIMEOUT_S)
            since = time.time()
            log("pushed", ANCHOR_SLUG)
        st = wait_end(c, ANCHOR_SLUG, since, wait_s)
        for f in list_outputs(c, ANCHOR_SLUG):
            name, url = str(f.get("fileName", "")), str(f.get("url", ""))
            if url.startswith("https://") and os.path.basename(name) == "result.json":
                rp.write_bytes(c.get(url, timeout=120, follow_redirects=True).content)
    if not rp.exists():
        log("anchor run", st, "with no result")
        return False
    r = json.loads(rp.read_text())
    log("anchors:", st, "errors", {k: v[-300:] for k, v in r.get("errors", {}).items()}, "n", r.get("n_anchors"))
    return bool(r.get("clips"))


# ------------------------------------------------------------------------------------------------ 3. local timing
def step_local(out: Path) -> None:
    """Word times from the local aligner on every blind clip: where the pauses fall against the punctuation."""
    from backend.audio import aligner, audio_io, textnorm
    texts = {s["id"]: s["text"] for s in vb.scripts()}
    res = {}
    for s, l, cfg in letters(out):
        x, sr = audio_io.read_wav(out / "blind" / f"{s}_{l}.wav")
        disp = textnorm.display_words(texts[s])
        toks, owner = textnorm.normalize(texts[s])
        words, _ = aligner.align_audio(x, sr, toks)
        if words is None:
            res[f"{s}_{l}"] = {"error": "not aligned"}
            continue
        words = aligner.refine_edges(words, x, sr)
        sent, comma, other, gaps = [], [], [], []
        for i in range(len(words) - 1):
            last_of_display = owner[i] != owner[i + 1]
            end = disp[owner[i]].rstrip("\"')”’")[-1:] if last_of_display else ""
            gap = max(0.0, words[i + 1].start - words[i].end)
            kind = "sentence" if end in ".!?" and end else "comma" if end in ",;:—–-" and end else "none"
            (sent if kind == "sentence" else comma if kind == "comma" else other).append(gap)
            gaps.append({"after": words[i].token, "punct": end, "gap_s": round(gap, 3)})
        speech = sum(w.end - w.start for w in words)
        sc = [w.score for w in words]
        sent_ok = float(np.mean([g >= 0.15 for g in sent])) if sent else None
        comma_ok = float(np.mean([g >= 0.06 for g in comma])) if comma else None
        unexpected = sum(g >= 0.25 for g in other)
        parts = [v for v in (sent_ok, comma_ok) if v is not None]
        res[f"{s}_{l}"] = {
            "script": s, "config": cfg, "words": len(words),
            "sentence_pause_median_s": round(float(np.median(sent)), 3) if sent else None,
            "comma_pause_median_s": round(float(np.median(comma)), 3) if comma else None,
            "sentence_pause_ok": sent_ok, "comma_pause_ok": comma_ok, "unexpected_pauses": int(unexpected),
            "pause_placement": round(float(np.mean(parts)) - unexpected / max(1, len(other)), 4) if parts else None,
            "articulation_wpm": round(len(words) / max(1e-6, speech) * 60, 1),
            "aligner_mean_p": round(float(np.mean(sc)), 4), "aligner_low_words": int(sum(v < 0.5 for v in sc)),
            "sentence_end_times": [round(words[i].end, 3) for i in range(len(words)) if
                                   (i == len(words) - 1 or owner[i] != owner[i + 1]) and
                                   disp[owner[i]].rstrip("\"')”’")[-1:] in (".", "!", "?")],
            "word_times": [[w.token, round(w.start, 3), round(w.end, 3)] for w in words],
        }
        log(s, l, cfg, {k: res[f'{s}_{l}'][k] for k in ("sentence_pause_median_s", "comma_pause_median_s",
                                                         "unexpected_pauses", "articulation_wpm")})
    (out / "eval").mkdir(exist_ok=True)
    (out / "eval" / "local.json").write_text(json.dumps(res, indent=1))


# ------------------------------------------------------------------------------------------------ 4. score
def final_fall_st(f0: dict, end_s: float) -> float | None:
    """Pitch movement over the last 0.35 s of a sentence, in semitones (negative = falling)."""
    hz = np.array(f0["hz"], dtype=float)
    t = f0["t0"] + np.arange(len(hz)) * f0["step"]
    m = (t >= end_s - 0.35) & (t <= end_s) & (hz > 0)
    if m.sum() < 5:
        return None
    st = 12 * np.log2(hz[m] / 100.0)
    return float(np.polyfit(t[m], st, 1)[0] * 0.35)


def kendall_w(ranks: np.ndarray) -> float:
    """ranks: raters x items (1..n). Kendall's coefficient of concordance, 0 = no agreement, 1 = full."""
    m, n = ranks.shape
    if m < 2 or n < 2:
        return float("nan")
    rs = ranks.sum(axis=0)
    s = ((rs - rs.mean()) ** 2).sum()
    return float(12 * s / (m ** 2 * (n ** 3 - n)))


def collect_metrics(out: Path) -> tuple[dict, dict]:
    """key (script_letter) -> metric -> value, plus diagnostics."""
    r = json.loads((out / "eval" / "result.json").read_text())
    dp = out / "eval" / "result_dnsmos.json"
    if dp.exists():                                   # the separate DNSMOS run (see step_dnsmos)
        d = json.loads(dp.read_text())
        if all(v.get("sha_match") for v in d.get("verify", {}).values()):
            for k, v in (d.get("clips") or {}).items():
                r.setdefault("clips", {}).setdefault(k, {}).update(v)
            r.setdefault("versions", {}).update({"dnsmos_run": d.get("versions")})
            r.get("errors", {}).pop("dnsmos", None)
    loc = json.loads((out / "eval" / "local.json").read_text())
    an = json.loads((out / "analysis.json").read_text())
    rows = {(x["script"], x["config"]): x for x in an["clips"]}
    M, diag = {}, {"verify": r.get("verify"), "errors": r.get("errors"), "versions": r.get("versions"),
                   "gpu": r.get("gpu"), "secs": r.get("secs")}
    ecapa = r.get("ecapa") or {}
    names = ecapa.get("names") or []
    cos = np.array(ecapa.get("cos") or [[]])
    q = r.get("qwen") or {}
    pairs = q.get("pairs") or []
    for s, l, cfg in letters(out):
        k = f"{s}_{l}"
        c = dict(r.get("clips", {}).get(k, {}))
        a = rows[(s, cfg)]
        lc = loc.get(k, {})
        ab = (q.get("abs") or {}).get(k, {})
        m = {
            "dnsmos_ovrl": c.get("dnsmos_ovrl"), "dnsmos_sig": c.get("dnsmos_sig"), "dnsmos_bak": c.get("dnsmos_bak"),
            "dnsmos_p808": c.get("dnsmos_p808"), "distillmos": c.get("distillmos"),
            "aes_pq": c.get("aes_pq"), "aes_ce": c.get("aes_ce"), "aes_pc": c.get("aes_pc"), "aes_cu": c.get("aes_cu"),
            "squim_stoi": c.get("squim_stoi"), "squim_pesq": c.get("squim_pesq"), "squim_si_sdr": c.get("squim_si_sdr"),
            "qwen_natural": ab.get("natural"), "qwen_prosody": ab.get("prosody"), "qwen_pacing": ab.get("pacing"),
            "qwen_clarity": ab.get("clarity"), "qwen_artifacts": ab.get("artifacts"), "qwen_style": ab.get("style"),
            "pause_placement": lc.get("pause_placement"), "aligner_mean_p": lc.get("aligner_mean_p", a.get("aligner_mean_p")),
            "word_accuracy": 1.0 - float(a.get("whisper_wer") or 0.0),
            "bandwidth": min(float(a["rolloff_99_hz"]), RULE["bandwidth_cap_hz"]) if a.get("rolloff_99_hz") else None,
            "no_clipping": -float(a.get("clipped_ratio") or 0.0),
            "f0_sd_st": c.get("f0_sd_st"), "f0_range_st": c.get("f0_range_st"), "jitter_local": c.get("jitter_local"),
            "shimmer_local": c.get("shimmer_local"), "hnr_db": c.get("hnr_db"), "loudness_sd_db": c.get("loudness_sd_db"),
            "words_per_min": a.get("words_per_min"), "articulation_wpm": lc.get("articulation_wpm"),
            "sentence_pause_median_s": lc.get("sentence_pause_median_s"),
            "comma_pause_median_s": lc.get("comma_pause_median_s"), "unexpected_pauses": lc.get("unexpected_pauses"),
            "whisper_wer": a.get("whisper_wer"), "clipped_ratio": a.get("clipped_ratio"),
            "rolloff_99_hz": a.get("rolloff_99_hz"), "energy_above_8k_db": a.get("energy_above_8k_db"),
            "qwen_digit_mass": (q.get("digit_mass") or {}).get(k),
        }
        if k in names and "O_ref" in names:
            m["ecapa_to_reference"] = float(cos[names.index(k), names.index("O_ref")])
        # pairwise: this clip's preference against each other clip of the script, both orders averaged
        prefs = []
        for other in [o for o in letters(out) if o[0] == s and o[1] != l]:
            ok = f"{other[0]}_{other[1]}"
            p1 = [p["p_first"] for p in pairs if p["first"] == k and p["second"] == ok]
            p2 = [p["p_first"] for p in pairs if p["first"] == ok and p["second"] == k]
            if p1 and p2:
                prefs.append((p1[0] + (1 - p2[0])) / 2)
        m["qwen_pairwise"] = float(np.mean(prefs)) if prefs else None
        f0 = (r.get("f0") or {}).get(k)
        if f0 and lc.get("sentence_end_times"):
            falls = [v for v in (final_fall_st(f0, e) for e in lc["sentence_end_times"]) if v is not None]
            m["sentence_final_pitch_change_st"] = float(np.mean(falls)) if falls else None
        M[k] = {"script": s, "letter": l, "config": cfg, **m}
    diag["position_bias"] = float(np.mean([p["p_first"] for p in pairs])) if pairs else None
    diag["critique"] = q.get("critique")
    return M, diag


def zscores(M: dict, metric: str) -> dict:
    z = {}
    for s in sorted({v["script"] for v in M.values()}):
        ks = [k for k, v in M.items() if v["script"] == s and v.get(metric) is not None]
        if len(ks) < 2:
            continue
        vals = np.array([M[k][metric] for k in ks], dtype=float)
        sd = vals.std()
        for k, v in zip(ks, vals):
            z[k] = 0.0 if sd < 1e-12 else float((v - vals.mean()) / sd)
    return z


def score(M: dict, families: dict, weights: dict, metric_subset: dict | None = None) -> dict:
    """clip key -> weighted score. metric_subset: family -> metrics to use (for the bootstrap)."""
    zs = {m: zscores(M, m) for f in families.values() for m in f["metrics"]}
    out = {}
    for k in M:
        tot = wsum = 0.0
        for fam, f in families.items():
            w = weights.get(fam, 0.0)
            ms = (metric_subset or {}).get(fam, f["metrics"])
            vals = [zs[m][k] for m in ms if k in zs.get(m, {})]
            if w and vals:
                tot += w * float(np.mean(vals))
                wsum += w
        out[k] = tot / wsum if wsum else 0.0
    return out


def by_config(M: dict, clip_scores: dict, scripts_subset: list[str] | None = None) -> dict:
    acc = {}
    for k, v in M.items():
        if scripts_subset is not None and v["script"] not in scripts_subset:
            continue
        acc.setdefault(v["config"], []).append(clip_scores[k])
    return {c: float(np.mean(v)) for c, v in acc.items()}


def gates(M: dict) -> dict:
    g = RULE["gates"]
    res = {}
    for cfg in sorted({v["config"] for v in M.values()}):
        rows = [v for v in M.values() if v["config"] == cfg]
        wer = float(np.mean([r["whisper_wer"] or 0 for r in rows]))
        clip = max(r["clipped_ratio"] or 0 for r in rows)
        ec = [r.get("ecapa_to_reference") for r in rows if r.get("ecapa_to_reference") is not None]
        res[cfg] = {"word_error_rate": round(wer, 4), "max_clipped_ratio": clip,
                    "min_ecapa_to_reference": round(min(ec), 4) if ec else None,
                    "pass": wer <= g["max_word_error_rate"] and clip <= g["max_clipped_ratio"] and
                    (not ec or min(ec) >= g["min_ecapa_to_reference"])}
    return res


EVALUATOR_METRICS = ["dnsmos_ovrl", "dnsmos_sig", "dnsmos_p808", "distillmos", "aes_pq", "aes_ce", "squim_stoi",
                     "squim_pesq", "squim_si_sdr", "qwen_natural", "qwen_prosody", "qwen_pacing", "qwen_clarity",
                     "qwen_artifacts", "qwen_style"]


def anchor_check(out: Path, main: dict) -> dict | None:
    """For every evaluator: how often each known-worse copy scored below its own source, the mean drop, and how far
    a second run's scores of the real clips moved from the first run's."""
    rp = out / "eval" / "result_anchors.json"
    if not rp.exists():
        return None
    r = json.loads(rp.read_text())
    clips = r.get("clips") or {}
    qa = (r.get("qwen") or {}).get("abs") or {}
    names = {"natural": "qwen_natural", "prosody": "qwen_prosody", "pacing": "qwen_pacing", "clarity": "qwen_clarity",
             "artifacts": "qwen_artifacts", "style": "qwen_style"}
    def val(k, m):
        if m.startswith("qwen_"):
            q = next((a for a, b in names.items() if b == m), None)
            return (qa.get(k) or {}).get(q)
        return (clips.get(k) or {}).get(m)
    kinds = sorted({k.split("~")[1] for k in clips if "~" in k})
    res = {"kinds": kinds, "metrics": {}, "errors": r.get("errors"), "n_anchors": r.get("n_anchors")}
    for m in EVALUATOR_METRICS:
        row = {}
        for kind in kinds:
            pairs = [(val(k.split("~")[0], m), val(k, m)) for k in clips if k.endswith("~" + kind)]
            pairs = [(a, b) for a, b in pairs if a is not None and b is not None]
            if pairs:
                row[kind] = {"below_source": f"{sum(b < a for a, b in pairs)}/{len(pairs)}",
                             "mean_drop": round(float(np.mean([a - b for a, b in pairs])), 4)}
        rerun = [abs(val(k, m) - main[k][m]) for k in main
                 if "~" not in k and main[k].get(m) is not None and val(k, m) is not None]
        caught = sum(int(v["below_source"].split("/")[0]) for v in row.values())
        total = sum(int(v["below_source"].split("/")[1]) for v in row.values())
        res["metrics"][m] = {"anchors": row, "caught": f"{caught}/{total}",
                             "rerun_max_abs_diff": round(max(rerun), 4) if rerun else None}
    # the judge's pairwise answers on anchor against source, both orders averaged
    pr = [p for p in ((r.get("qwen") or {}).get("pairs") or []) if p.get("script") == "anchor"]
    pref = {}
    for p in pr:
        a, b = p["first"], p["second"]
        anchor_first = "~" in a
        k = a if anchor_first else b
        pref.setdefault(k, []).append(1 - p["p_first"] if anchor_first else p["p_first"])
    res["qwen_pairwise_prefers_source"] = {k: round(float(np.mean(v)), 3) for k, v in sorted(pref.items())}
    res["qwen_pairwise_first_bias"] = round(float(np.mean([p["p_first"] for p in pr])), 3) if pr else None
    return res


def step_score(out: Path) -> dict:
    M, diag = collect_metrics(out)
    fams, w = RULE["families"], {f: v["weight"] for f, v in RULE["families"].items()}
    cs = score(M, fams, w)
    overall = by_config(M, cs)
    gate = gates(M)
    eligible = {c: s for c, s in overall.items() if gate[c]["pass"]}
    ranking = sorted(eligible, key=lambda c: -eligible[c]) + sorted(
        [c for c in overall if c not in eligible], key=lambda c: -overall[c])
    winner = ranking[0]
    scripts_ = sorted({v["script"] for v in M.values()})

    # confidence: resample scripts and, within each family, the evaluators; how often does the winner stay first?
    rng = random.Random(20261215)
    wins = {c: 0 for c in overall}
    for _ in range(RULE["bootstrap"]):
        sub = {f: [rng.choice(v["metrics"]) for _ in v["metrics"]] for f, v in fams.items()}
        ss = [rng.choice(scripts_) for _ in scripts_]
        sc = score(M, fams, w, sub)
        acc = {}
        for s in ss:
            for k, v in M.items():
                if v["script"] == s:
                    acc.setdefault(v["config"], []).append(sc[k])
        bc = {c: float(np.mean(v)) for c, v in acc.items() if gate[c]["pass"]}
        wins[max(bc, key=bc.get)] += 1
    p_top = {c: round(n / RULE["bootstrap"], 3) for c, n in wins.items()}

    # leave one evaluator out: does the winner change?
    loo = {}
    for f, v in fams.items():
        for m in v["metrics"]:
            sub = {ff: [x for x in vv["metrics"] if x != m] or vv["metrics"] for ff, vv in fams.items()}
            if not [x for x in v["metrics"] if x != m]:
                ww = {k2: (0 if k2 == f else w2) for k2, w2 in w.items()}
            else:
                ww = w
            bc = {c: s for c, s in by_config(M, score(M, fams, ww, sub)).items() if gate[c]["pass"]}
            loo[m] = max(bc, key=bc.get)
    loo_stable = all(v == winner for v in loo.values())

    # agreement between the naturalness predictors on the order of the five settings
    nat = fams["naturalness"]["metrics"]
    per_metric_rank = []
    agree = {}
    for m in nat:
        vals = {}
        for k, v in M.items():
            if v.get(m) is not None:
                vals.setdefault(v["config"], []).append(v[m])
        if len(vals) == len(overall):
            order = sorted(vals, key=lambda c: np.mean(vals[c]))
            per_metric_rank.append([order.index(c) + 1 for c in sorted(overall)])
            agree[m] = sorted(vals, key=lambda c: -np.mean(vals[c]))
    W = kendall_w(np.array(per_metric_rank)) if per_metric_rank else float("nan")

    conf = RULE["confidence"]
    level = ("high" if p_top[winner] >= conf["high"] and loo_stable else
             "medium" if p_top[winner] >= conf["medium"] else "low")

    # per style: among the Chatterbox 24 kHz performance settings (one reference, so one voice), what fits each style
    style_w = RULE["style_weights"]
    sscore = score(M, fams, style_w)
    perf = ["chatterbox_24k", "chatterbox_24k_calm", "chatterbox_24k_expressive"]
    style_of = {s["id"]: s["style"] for s in vb.scripts()}
    per_style = {}
    default_perf = max(perf, key=lambda c: overall.get(c, -9))
    for s in scripts_:
        cand = {}
        base_k = next(k for k, v in M.items() if v["script"] == s and v["config"] == default_perf)
        for k, v in M.items():
            if v["script"] != s or v["config"] not in perf:
                continue
            ident_ok = (v.get("ecapa_to_reference") or 1) >= RULE["gates"]["min_ecapa_to_reference"]
            same = None
            r = json.loads((out / "eval" / "result.json").read_text()).get("ecapa") or {}
            if r.get("names") and k in r["names"] and base_k in r["names"]:
                same = r["cos"][r["names"].index(k)][r["names"].index(base_k)]
                ident_ok = ident_ok and same >= RULE["gates"]["min_ecapa_to_default_same_text"]
            cand[v["config"]] = {"score": round(sscore[k], 3), "identity_ok": ident_ok,
                                 "ecapa_to_default_same_text": same, "qwen_style": v.get("qwen_style")}
        ok = {c: d for c, d in cand.items() if d["identity_ok"]}
        pick = max(ok, key=lambda c: ok[c]["score"]) if ok else default_perf
        margin = sorted([d["score"] for d in ok.values()], reverse=True)
        per_style[style_of[s]] = {"script": s, "pick": pick, "candidates": cand,
                                  "margin": round(margin[0] - margin[1], 3) if len(margin) > 1 else None}

    sel = {
        "rule": RULE, "overall_scores": {c: round(v, 3) for c, v in sorted(overall.items(), key=lambda x: -x[1])},
        "per_script_scores": {s: {M[k]["config"]: round(cs[k], 3) for k in M if M[k]["script"] == s} for s in scripts_},
        "gates": gate, "ranking": ranking, "selected": winner, "p_top": p_top,
        "leave_one_evaluator_out": loo, "loo_stable": loo_stable, "kendall_w_naturalness": round(W, 3),
        "naturalness_orders": agree, "confidence": level, "best_chatterbox_24k_setting": default_perf,
        "per_style": per_style, "position_bias_first": diag.get("position_bias"),
    }
    sel["anchor_check"] = anchor_check(out, M)
    # sensitivity (not the rule): the same scoring using only the evaluators that put at least 3 in 4 known-worse
    # copies below their source
    if sel["anchor_check"]:
        good = {m for m, v in sel["anchor_check"]["metrics"].items()
                if v["caught"] and int(v["caught"].split("/")[1]) and
                int(v["caught"].split("/")[0]) / int(v["caught"].split("/")[1]) >= 0.75}
        good |= {m for f in fams.values() for m in f["metrics"] if m not in EVALUATOR_METRICS and m != "qwen_pairwise"}
        if sel["anchor_check"]["qwen_pairwise_prefers_source"] and np.mean(
                list(sel["anchor_check"]["qwen_pairwise_prefers_source"].values())) >= 0.75:
            good.add("qwen_pairwise")
        sub_f = {f: {"weight": v["weight"], "metrics": [m for m in v["metrics"] if m in good]} for f, v in fams.items()}
        sub_f = {f: v for f, v in sub_f.items() if v["metrics"]}
        sc2 = by_config(M, score(M, sub_f, {f: v["weight"] for f, v in sub_f.items()}))
        el2 = {c: v for c, v in sc2.items() if gate[c]["pass"]}
        sel["sensitivity_valid_evaluators_only"] = {
            "evaluators": sorted(good & set(EVALUATOR_METRICS + ["qwen_pairwise"])),
            "scores": {c: round(v, 3) for c, v in sorted(sc2.items(), key=lambda x: -x[1])},
            "top": max(el2, key=el2.get) if el2 else None}
    (out / "eval" / "metrics.json").write_text(json.dumps(M, indent=1))
    (out / "eval" / "selection.json").write_text(json.dumps({**sel, "diagnostics": diag}, indent=1))
    log("overall", sel["overall_scores"])
    log("selected", winner, "confidence", level, "p_top", p_top, "loo stable", loo_stable, "W", sel["kendall_w_naturalness"])
    log("per style", {k: v["pick"] for k, v in per_style.items()})
    return sel


def main() -> None:
    step, out = sys.argv[1], Path(sys.argv[2])
    if step in ("carriers", "all"):
        if not step_carriers(out):
            raise SystemExit("a carrier run failed")
    if step in ("push", "all"):
        step_push(out)
    if step in ("collect", "all"):
        if not step_collect(out):
            raise SystemExit("no evaluation result yet")
    if step in ("dnsmos", "all"):
        step_dnsmos(out)
    if step in ("anchors", "all"):
        step_anchors(out)
    if step in ("local", "all"):
        step_local(out)
    if step in ("score", "all"):
        step_score(out)
    if step == "verify":
        print(json.dumps(verify_rebuild(out)))
    if step == "sizes":
        print({k: len(v) for k, v in carrier_sources(out).items()}, len(eval_source(out)))


if __name__ == "__main__":
    main()
