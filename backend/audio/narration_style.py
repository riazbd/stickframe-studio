"""Which way a narration should be read: conversational, reflective, energetic or persuasive.

Owner 2026-12-15: "The owner should not have to make per-video narration, creative, visual or sound-design
decisions." The style is read from the script's own words with plain, explainable rules (no model, no network), and
it only picks a performance setting of the ONE voice a video uses; it never changes the voice.

The rules look for: commands and very short sentences (energetic), quiet and slow words with longer sentences
(reflective), words that argue a point (persuasive), and talk to the viewer (conversational, also the fallback when
nothing stands out). Their output for the four benchmark scripts is a regression test.
"""
from __future__ import annotations

import re

STYLES = ("conversational", "reflective", "energetic", "persuasive")
DEFAULT = "conversational"

_IMPERATIVE = {"stop", "try", "set", "pick", "open", "write", "look", "wait", "go", "start", "grab", "do", "watch",
               "listen", "imagine", "close", "put", "take", "make", "turn", "move", "check", "say"}
_ENERGY_WORDS = {"now", "right now", "fast", "quick", "five", "seconds", "minutes", "timer", "instantly", "go",
                 "boom", "first", "tiniest", "trick", "before you scroll"}
_REFLECT_WORDS = {"quiet", "quietly", "evening", "evenings", "night", "slow", "slowly", "gentle", "gently", "breathe",
                  "feel", "feels", "wonder", "remember", "sometimes", "maybe", "rest", "tomorrow", "morning", "soft",
                  "softly", "wait", "carry", "heavy", "louder", "alone", "kind", "kindness", "okay"}
_PERSUADE_WORDS = {"matters", "matter", "plainly", "because", "should", "must", "worth", "truth", "actually",
                   "decide", "choose", "protect", "define", "defines", "honestly", "remember", "evidence", "reason",
                   "deadline", "promise", "trust", "keep", "recover", "responsibility", "here's why", "the point"}
_TALK_WORDS = {"you", "your", "you're", "you'd", "you've", "so", "just", "like", "kind of", "anyway", "right", "okay",
               "here's", "honestly", "think"}


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z]+(?:'[a-z]+)?", text.lower().replace("’", "'"))


def _hits(text: str, words: list[str], vocab: set[str]) -> int:
    low = " " + " ".join(words) + " "
    n = 0
    for v in vocab:
        n += low.count(" " + v + " ") if " " in v else words.count(v)
    return n


def scores(text: str) -> dict[str, float]:
    """Evidence for each style, per 100 words, plus sentence-shape terms. Higher means a better fit."""
    words = _words(text)
    if not words:
        return {s: 0.0 for s in STYLES}
    sents = _sentences(text)
    per = 100.0 / len(words)
    mean_len = len(words) / max(1, len(sents))
    first = [(_words(s) or [""])[0] for s in sents]
    imperative_share = sum(f in _IMPERATIVE for f in first) / max(1, len(sents))
    # sentence shape only means something over a few sentences
    many = len(sents) >= 3
    short_share = sum(len(_words(s)) <= 5 for s in sents) / len(sents) if many else 0.0
    bang = text.count("!") / max(1, len(sents))
    return {
        "energetic": round(_hits(text, words, _ENERGY_WORDS) * per + 6 * imperative_share + 4 * short_share
                           + 3 * bang + (2 if many and mean_len < 8 else 0), 3),
        "reflective": round(_hits(text, words, _REFLECT_WORDS) * per * 1.2 + (2 if mean_len >= 10 else 0)
                            + 2 * text.count("…") + 2 * text.count("..."), 3),
        "persuasive": round(_hits(text, words, _PERSUADE_WORDS) * per * 1.3 + (1 if mean_len >= 9 else 0), 3),
        "conversational": round(_hits(text, words, _TALK_WORDS) * per * 0.6 + 2 * text.count("?") / max(1, len(sents))
                                + 1.5, 3),
    }


def classify(text: str) -> str:
    sc = scores(text)
    best = max(STYLES, key=lambda s: (sc[s], s == DEFAULT))
    return best if sc[best] > 0 else DEFAULT


def plan(lines: list[str]) -> list[str]:
    """One style per line of a video's script. The whole script sets the video's style and every line keeps it, so the
    read does not jump about from line to line (a short line has too few words to judge on its own). The one
    exception is an opening hook: the first line is read as energetic when it clearly is (at least 12 words and
    twice the evidence for the video's own style)."""
    if not lines:
        return []
    video = classify(" ".join(lines))
    out = [video] * len(lines)
    first = scores(lines[0])
    if (video != "energetic" and len(_words(lines[0])) >= 12 and classify(lines[0]) == "energetic"
            and first["energetic"] >= 2 * max(0.5, first[video])):
        out[0] = "energetic"
    return out
