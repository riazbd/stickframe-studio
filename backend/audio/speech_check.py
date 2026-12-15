"""Does the narration say the script? Word-level check of generated speech, plus measured word times.

Phase B (owner 2026-12-15): "Add generated-speech versus original-script verification to detect missing,
repeated and incorrect words" and "Implement accurate measured word-level timestamps". A clip that renders
without an error is not proof that it says the right words; this module listens with two independent tools:

  1. Groq Whisper (free) transcribes the clip. A word-level edit alignment of script against transcript names each
     difference: missing, wrong, repeated (the same words said twice in a row), inserted, or a near spelling
     ("okay"/"ok") that is not an error. A whole video is one request (see groq_stt).
  2. The local CTC aligner (aligner.py) places every script word in the audio and scores it. It gives the measured
     word times, and its score is a second opinion: a word Whisper did not hear but the aligner finds clearly is
     marked "uncertain" (for a person to listen to), not missing.

The verdict is "pass", "warn" (listen to the flagged words), "fail" (regenerate, within the retry bound) or
"unchecked" (Whisper was not available: the aligner alone cannot prove the words, so nothing is called a pass).
Results go in a sidecar next to the clip (<clip>.words.json), tied to the clip's SHA-256 and the text, and the
caption and beat code use its times only while both still match.
"""
from __future__ import annotations

import difflib
import hashlib
import io
import json
import time
import wave
from pathlib import Path

import numpy as np

from ..core.logging_setup import get_logger
from . import aligner, textnorm

log = get_logger("speech_check")

VERSION = 1
GAP_S = 1.5            # silence between clips when a video's clips go to Whisper as one request
MAX_WER = 0.10         # more errors than this fails a clip even when each one is small
LOW_SCORE = 0.30       # aligner probability under which a word is flagged for listening
FOUND_SCORE = 0.50     # aligner probability over which a word Whisper missed is "uncertain", not missing
FOUND_MIN_S = 0.08
ALIASES = {"ok": "okay", "til": "until", "till": "until", "gonna": "going to", "wanna": "want to"}
SIDECAR_SUFFIX = ".words.json"


# ------------------------------------------------------------------------------------------------- diff
def _canon(t: str) -> str:
    return ALIASES.get(t, t)


def _similar(a: str, b: str) -> bool:
    if a == b:
        return True
    # spelling variants only ("colour"/"color"); "pay"/"play" is a different word
    if min(len(a), len(b)) < 5:
        return False
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.85


def diff(script: list[str], heard: list[str]) -> list[dict]:
    """Word-level edit alignment. Each op: {"op", "script", "heard", "i" (script index), "j" (heard index)}.
    op is ok | near | joined | missing | wrong | repeated | inserted | filler."""
    fillers = [k for k, h in enumerate(heard) if h in textnorm.FILLERS]
    hk = [k for k in range(len(heard)) if k not in set(fillers)]
    H = [_canon(heard[k]) for k in hk]
    S = [_canon(t) for t in script]
    n, m = len(S), len(H)
    cost = np.zeros((n + 1, m + 1))
    cost[:, 0] = np.arange(n + 1)
    cost[0, :] = np.arange(m + 1)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            sub = 0.0 if S[i - 1] == H[j - 1] else (0.6 if _similar(S[i - 1], H[j - 1]) else 1.0)
            cost[i, j] = min(cost[i - 1, j - 1] + sub, cost[i - 1, j] + 1, cost[i, j - 1] + 1)
    ops: list[dict] = []
    i, j = n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0:
            sub = 0.0 if S[i - 1] == H[j - 1] else (0.6 if _similar(S[i - 1], H[j - 1]) else 1.0)
            if abs(cost[i, j] - (cost[i - 1, j - 1] + sub)) < 1e-9:
                op = "ok" if sub == 0 else ("near" if sub < 1 else "wrong")
                ops.append({"op": op, "script": script[i - 1], "heard": heard[hk[j - 1]], "i": i - 1, "j": hk[j - 1]})
                i, j = i - 1, j - 1
                continue
        if i > 0 and abs(cost[i, j] - (cost[i - 1, j] + 1)) < 1e-9:
            ops.append({"op": "missing", "script": script[i - 1], "heard": None, "i": i - 1, "j": None})
            i -= 1
        else:
            ops.append({"op": "inserted", "script": None, "heard": heard[hk[j - 1]], "i": None, "j": hk[j - 1]})
            j -= 1
    ops.reverse()
    ops = _joined(ops)
    _mark_repeats(ops, [_canon(h) for h in heard])
    for k in fillers:
        ops.append({"op": "filler", "script": None, "heard": heard[k], "i": None, "j": k})
    return ops


def _joined(ops: list[dict]) -> list[dict]:
    """"everyone" heard as "every one", or "all right" as "alright": the same words, spelled apart or together."""
    out: list[dict] = []
    k = 0
    while k < len(ops):
        a = ops[k]
        b = ops[k + 1] if k + 1 < len(ops) else None
        if b is not None:
            # script word said as two heard words
            if a["op"] in ("wrong", "near") and b["op"] == "inserted" and _similar(_canon(a["script"]), a["heard"] + b["heard"]):
                out.append({**a, "op": "joined", "heard": f"{a['heard']} {b['heard']}"})
                k += 2
                continue
            if a["op"] == "inserted" and b["op"] in ("wrong", "near") and _similar(b["script"], a["heard"] + b["heard"]):
                out.append({**b, "op": "joined", "heard": f"{a['heard']} {b['heard']}", "j": a["j"]})
                k += 2
                continue
            # two script words heard as one
            if a["op"] == "missing" and b["op"] in ("wrong", "near") and _similar(a["script"] + b["script"], b["heard"]):
                out.append({**a, "op": "joined", "heard": b["heard"], "j": b["j"]})
                out.append({**b, "op": "joined"})
                k += 2
                continue
            if a["op"] in ("wrong", "near") and b["op"] == "missing" and _similar(a["script"] + b["script"], a["heard"]):
                out.append({**a, "op": "joined"})
                out.append({**b, "op": "joined", "heard": a["heard"], "j": a["j"]})
                k += 2
                continue
        out.append(a)
        k += 1
    return out


def _mark_repeats(ops: list[dict], heard: list[str]) -> None:
    """A run of inserted words that copies the words just before or just after it is a repetition."""
    k = 0
    while k < len(ops):
        if ops[k]["op"] != "inserted":
            k += 1
            continue
        e = k
        while e < len(ops) and ops[e]["op"] == "inserted":
            e += 1
        run = [heard[o["j"]] for o in ops[k:e]]
        j0, j1 = ops[k]["j"], ops[e - 1]["j"] + 1
        n = len(run)
        before = heard[max(0, j0 - n):j0]
        after = heard[j1:j1 + n]
        if run == before or run == after:
            for o in ops[k:e]:
                o["op"] = "repeated"
        k = e


def counts(ops: list[dict], n_script: int) -> dict:
    c = {k: 0 for k in ("ok", "near", "joined", "missing", "wrong", "repeated", "inserted", "filler", "uncertain")}
    for o in ops:
        c[o["op"]] = c.get(o["op"], 0) + 1
    errors = c["missing"] + c["wrong"] + c["repeated"] + c["inserted"]
    c["errors"] = errors
    c["script_words"] = n_script
    c["wer"] = round(errors / max(1, n_script), 4)
    return c


# ------------------------------------------------------------------------------------------------- checks
def _pcm16(x: np.ndarray, sr: int) -> bytes:
    pcm = (np.clip(x, -1.0, 1.0) * 32767.0).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


def heard_by_whisper(clips: list[tuple[np.ndarray, int]], purpose: str = "speech_check") -> tuple[list[list[str]] | None, dict]:
    """All clips in one Whisper request; returns each clip's heard words (normalized) and request info, or (None,
    info) when Whisper could not be used."""
    from ..providers import groq_stt
    from ..providers.base import ProviderError
    if not groq_stt.enabled():
        return None, {"error": "no Groq key"}
    parts, spans, t = [], [], 0.0
    gap = np.zeros(int(GAP_S * aligner.SR), dtype=np.float32)
    for x, sr in clips:
        y = aligner.resample(x, sr, aligner.SR)
        if parts:
            parts.append(gap)
            t += GAP_S
        spans.append((t, t + len(y) / aligner.SR))
        parts.append(y)
        t += len(y) / aligner.SR
    try:
        res = groq_stt.transcribe(_pcm16(np.concatenate(parts), aligner.SR), purpose=purpose)
    except ProviderError as e:
        return None, {"error": str(e)[:200]}
    except Exception as e:  # noqa: BLE001 - an unreadable answer is "not checked", never a crash of the narration
        return None, {"error": f"unreadable Whisper answer ({type(e).__name__})"}
    out: list[list[str]] = [[] for _ in clips]
    for w in res["words"]:
        mid = (w["start"] + w["end"]) / 2
        best = min(range(len(spans)), key=lambda k: 0 if spans[k][0] <= mid <= spans[k][1]
                   else min(abs(mid - spans[k][0]), abs(mid - spans[k][1])))
        out[best].extend(textnorm.spoken_tokens(w["word"]))
    return out, {"model": res["model"], "request_id": res.get("request_id"), "cached": res.get("cached"),
                 "text": res["text"]}


def check_clip(text: str, x: np.ndarray, sr: int, heard: list[str] | None, whisper_info: dict | None = None) -> dict:
    tokens, owner = textnorm.normalize(text)
    words = None
    local_heard = None
    if aligner.available():
        try:
            words, local_heard = aligner.align_audio(x, sr, tokens)
            if words is not None:
                words = aligner.refine_edges(words, x, sr)   # word edges moved onto the sound (see aligner)
        except Exception as e:  # noqa: BLE001 - the aligner is a second opinion; its failure is reported
            log.warning("aligner failed", extra={"error": str(e)[:200]})
    by_i = {k: w for k, w in enumerate(words or [])}
    reasons: list[str] = []
    rep: dict = {"version": VERSION, "tokens": len(tokens), "duration": round(len(x) / sr, 3)}
    if heard is not None:
        ops = diff(tokens, heard)
        for o in ops:
            if o["op"] == "missing" and o["i"] in by_i:
                w = by_i[o["i"]]
                if w.score >= FOUND_SCORE and w.end - w.start >= FOUND_MIN_S:
                    o["op"] = "uncertain"   # Whisper did not write it, but the audio clearly has it
        c = counts(ops, len(tokens))
        rep["whisper"] = {**c, "issues": [o for o in ops if o["op"] not in ("ok", "joined")],
                          "heard": " ".join(heard), **(whisper_info or {})}
        for kind in ("missing", "wrong", "repeated", "inserted"):
            if c[kind]:
                words_k = [o["script"] if kind in ("missing", "wrong") else o["heard"] for o in ops if o["op"] == kind]
                reasons.append(f"{kind}: {', '.join(words_k[:6])}")
        verdict = "fail" if (c["missing"] or c["wrong"] or c["repeated"] or c["wer"] > MAX_WER) else "pass"
        if verdict == "pass" and (c["inserted"] or c["uncertain"] or c["near"]):
            verdict = "warn"
    else:
        verdict = "unchecked"
        reasons.append("Whisper was not available: " + str((whisper_info or {}).get("error", "unknown")))
    if local_heard is not None:
        lops = diff(tokens, textnorm.words(local_heard))
        rep["local"] = {**counts(lops, len(tokens)), "heard": local_heard}
    if words is not None:
        low = [w.token for w in words if w.score < LOW_SCORE]
        rep["aligner"] = {"low_score": low, "mean_score": round(float(np.mean([w.score for w in words])), 3) if words else 0.0}
        if low:
            reasons.append(f"low aligner confidence: {', '.join(low[:6])}")
            if verdict == "pass":
                verdict = "warn"
        rep["words"] = [{"t": w.token, "s": w.start, "e": w.end, "p": w.score} for w in words]
    else:
        rep["aligner"] = {"error": "aligner model missing" if not aligner.available() else "alignment failed"}
    rep["verdict"] = verdict
    rep["reasons"] = reasons
    return rep


def check_clips(items: list[dict], use_whisper: bool = True, purpose: str = "speech_check") -> list[dict]:
    """items: [{"text", "audio" (mono float), "sr"}] -> one report each. Whisper is asked once for all of them."""
    heard, info = (None, {"error": "not asked"})
    if use_whisper and items:
        heard, info = heard_by_whisper([(it["audio"], it["sr"]) for it in items], purpose)
    return [check_clip(it["text"], it["audio"], it["sr"], heard[k] if heard is not None else None, info)
            for k, it in enumerate(items)]


# ------------------------------------------------------------------------------------------------- sidecar
def _sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sidecar_path(wav: Path) -> Path:
    return Path(str(wav) + SIDECAR_SUFFIX)


def write_sidecar(wav: Path, text: str, report: dict) -> Path:
    tokens, _ = textnorm.normalize(text)
    data = {"version": VERSION, "audio_sha256": _sha_file(Path(wav)), "tokens": tokens,
            "aligner": {"repo": aligner.REPO, "revision": aligner.REVISION, "base": aligner.BASE_MODEL},
            "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "report": report}
    p = sidecar_path(Path(wav))
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def load_sidecar(wav: Path) -> dict | None:
    p = sidecar_path(Path(wav))
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if data.get("version") != VERSION or data.get("audio_sha256") != _sha_file(Path(wav)):
        return None   # the clip changed since it was measured
    return data


def measured_words(text: str, wav: Path | None, offset: float = 0.0) -> list[tuple[str, float, float]] | None:
    """Measured (display word, start, end) for `text` spoken in `wav`, or None when there is no valid measurement
    for exactly this audio and these words (the caller then estimates, and says so)."""
    if not wav or not Path(wav).is_file():
        return None
    data = load_sidecar(Path(wav))
    if not data:
        return None
    measured = (data.get("report") or {}).get("words")
    tokens, owner = textnorm.normalize(text)
    if not measured or tokens != data.get("tokens") or len(measured) != len(tokens):
        return None
    display = textnorm.display_words(text)
    out: list[tuple[str, float, float]] = []
    prev = 0.0
    for i, w in enumerate(display):
        ks = [k for k, o in enumerate(owner) if o == i]
        if ks:
            s = min(measured[k]["s"] for k in ks)
            e = max(measured[k]["e"] for k in ks)
        else:
            s = e = prev
        s = max(s, prev if out else s)
        e = max(e, s + 0.05)
        out.append((w, round(offset + s, 3), round(offset + e, 3)))
        prev = e
    return out
