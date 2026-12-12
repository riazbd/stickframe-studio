"""Judge 2026-12-12 on a survival short: "text captions split awkwardly mid-sentence across frames"."""
from backend.captions.engine import limits_for, phrase_cues, word_timings

LINES = ["You lie frozen, streetlight slicing across the pillow seam.",
         "A loose coral tag trembles, begging your fingertips to move.",
         "The tag snaps inward with a wet, silent suction.",
         "Your dark window reflection shows two heads sharing one pillow.",
         "Follow for the next survival rule."]
ENDS_BADLY = {"the", "a", "an", "your", "to", "with", "one", "two", "of"}


def test_no_caption_ends_on_a_word_that_leans_on_the_next():
    mc, mw = limits_for("short")
    for line in LINES:
        ws, _ = word_timings(line, 3.5)
        cues = phrase_cues(ws, mc, mw)
        assert " ".join(c.text for c in cues) == line
        assert all(len(c.text) <= mc and len(c.words) <= mw for c in cues), [c.text for c in cues]
        assert not any(c.text.split()[-1].lower().strip(",.") in ENDS_BADLY for c in cues), [c.text for c in cues]
        assert not any(len(c.words) == 1 for c in cues), [c.text for c in cues]  # no "rule." or "move." alone
