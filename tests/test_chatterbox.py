"""Chatterbox on Kaggle's free GPU (owner, 2026-12-13: "no gemini tts. first orpheus, then chatterbox and then others")."""
import pytest

from backend.providers import chatterbox_tts, orpheus_tts
from tests.test_e2e import H, ok, wait
from tests.test_kokoro import _wav, client, fakes  # noqa: F401 - fixtures
from tests.test_orpheus import _project

LINES = ["An octopus has three hearts.", "Two pump blood through the gills.", "The third feeds the rest of the body.",
         "That one stops while the octopus swims.", "So it would rather crawl than swim.", "Follow for more ocean oddities."]
LINES2 = ["A snail can sleep for three years.", "It seals its shell with dried slime.", "Rain wakes it up again.",
          "It eats almost anything green.", "Its teeth are made of iron.", "Follow for more garden secrets."]


def test_a_video_orpheus_cannot_fit_today_goes_whole_to_chatterbox(client, fakes, monkeypatch):  # noqa: F811
    seen = {}

    def narrate(lines, gemini_voice, **kw):
        seen["lines"] = list(lines)
        return {"wavs": [_wav(t) for t in lines], "model": chatterbox_tts.MODEL_ID, "voice": "follows Puck",
                "wall_s": 300.0, "pip_s": 190.0, "load_s": 40.0}

    monkeypatch.setattr(chatterbox_tts, "enabled", lambda: True)
    monkeypatch.setattr(chatterbox_tts, "narrate", narrate)
    monkeypatch.setattr(orpheus_tts, "fits", lambda texts: False)
    pid = _project(client, "Octopus hearts", LINES)
    j = wait(client, ok(client.post(f"/api/projects/{pid}/segments/generate-all", json={}, headers=H))["id"])
    assert j["state"] == "COMPLETED" and "Chatterbox" in j["result"]["fallback"], j
    assert [s["source"] for s in ok(client.get(f"/api/projects/{pid}/segments"))] == ["chatterbox"] * 6
    assert len(seen["lines"]) == 6 and fakes["kokoro"] == 0  # one Kaggle run for the whole video


def test_orpheus_stopping_partway_hands_the_whole_video_to_chatterbox_then_kokoro_when_allowed(client, fakes, monkeypatch):  # noqa: F811
    from backend.providers.base import QuotaExhausted
    calls = {"orp": 0, "cbx": 0}

    def orp(self, text, gemini_voice=None, timeout=60.0):
        calls["orp"] += 1
        if calls["orp"] > 2:
            raise QuotaExhausted("Rate limit reached on requests per day (RPD)", provider="groq_tts")
        return {"wav": _wav(text), "model": orpheus_tts.MODEL_ID, "voice": "daniel", "mime": "audio/wav"}

    def narrate(lines, gemini_voice, **kw):
        calls["cbx"] += 1
        raise chatterbox_tts.ChatterboxUnavailable("Kaggle had no free GPU for 15 minutes")

    monkeypatch.setattr(orpheus_tts, "fits", lambda texts: True)
    monkeypatch.setattr(orpheus_tts.OrpheusTTS, "synthesize", orp)
    monkeypatch.setattr(chatterbox_tts, "enabled", lambda: True)
    monkeypatch.setattr(chatterbox_tts, "narrate", narrate)
    monkeypatch.setattr(chatterbox_tts, "kokoro_allowed", lambda: True)
    pid = _project(client, "Snail sleep", LINES2)
    j = wait(client, ok(client.post(f"/api/projects/{pid}/segments/generate-all", json={}, headers=H))["id"])
    assert j["state"] == "COMPLETED" and not j["result"]["failed"], j
    assert calls["cbx"] == 1 and "Kokoro" in j["result"]["fallback"]
    assert [s["source"] for s in ok(client.get(f"/api/projects/{pid}/segments"))] == ["kokoro"] * 6


def test_a_male_voice_is_not_read_in_chatterboxs_own_womans_voice(monkeypatch):
    monkeypatch.setattr(chatterbox_tts, "enabled", lambda: True)
    monkeypatch.setattr(chatterbox_tts, "reference_clip", lambda v: None)
    with pytest.raises(chatterbox_tts.ChatterboxUnavailable, match="Puck"):
        chatterbox_tts.narrate(["Hello there."], "Puck")


def test_the_kaggle_script_carries_the_lines_and_the_voice_to_follow():
    src = chatterbox_tts.build_source(["One.", "Two."], b"RIFFfake")
    assert "@@" not in src and "audio_prompt_path=prompt" in src and "torchvision==0.21.0" in src
    long = "A sentence that keeps going on. " * 20
    assert all(len(p) <= chatterbox_tts.MAX_CHUNK for p in chatterbox_tts.pieces(long))


def test_the_voice_to_follow_is_asked_of_orpheus_once_and_kept(client, monkeypatch):  # noqa: F811
    import numpy as np
    calls = {"n": 0}

    def orp(self, text, gemini_voice=None, timeout=60.0):
        calls["n"] += 1
        t = np.arange(int(6 * 24000)) / 24000
        x = (0.3 * np.sin(2 * np.pi * 180 * t) * 32767).astype("<i2")
        return {"wav": chatterbox_tts._wav(x.astype(np.float32) / 32767), "model": orpheus_tts.MODEL_ID, "voice": "daniel"}

    monkeypatch.setattr(orpheus_tts, "enabled", lambda: True)
    monkeypatch.setattr(orpheus_tts.OrpheusTTS, "synthesize", orp)
    a = chatterbox_tts.reference_clip("Fenrir")
    b = chatterbox_tts.reference_clip("Fenrir")
    assert a and a == b and calls["n"] == 1


def test_the_agency_accepts_every_voice_the_studio_narrates_with():
    """2026-12-13: the first Short narrated by Orpheus was failed as 'narration missing'."""
    from agency.factory import NARRATED
    assert {"orpheus", "chatterbox", "kokoro"} <= set(NARRATED) and "synthetic-test" not in NARRATED


def test_after_orpheus_a_busy_kaggle_never_falls_to_kokoro(client, fakes, monkeypatch):  # noqa: F811
    """Owner 2026-12-14: "When Orpheus runs out for the day, keep coming with Chatterbox." """
    def narrate(lines, gemini_voice, **kw):
        raise chatterbox_tts.ChatterboxBusy("Kaggle stayed busy for 90 minutes")

    monkeypatch.setattr(orpheus_tts, "fits", lambda texts: False)
    monkeypatch.setattr(chatterbox_tts, "enabled", lambda: True)
    monkeypatch.setattr(chatterbox_tts, "narrate", narrate)
    lines = ["A hummingbird beats its wings fifty times a second.", "It visits a thousand flowers a day.",
             "At night it slows its heart to rest.", "It can fly backwards and upside down.",
             "Its nest is the size of a walnut shell.", "Follow for more tiny wonders."]
    pid = _project(client, "Hummingbird hearts", lines)
    j = wait(client, ok(client.post(f"/api/projects/{pid}/segments/generate-all", json={}, headers=H))["id"])
    assert fakes["kokoro"] == 0 and "kokoro" not in [s["source"] for s in ok(client.get(f"/api/projects/{pid}/segments"))]
    assert "Chatterbox could not voice it" in str(j), j


def test_chatterbox_waits_out_a_full_kaggle_and_then_runs(monkeypatch):
    from backend.painting import kaggle_painter as kp
    state = {"pushes": 0, "slept": 0.0, "status": 0}

    def push(src, c, slug=kp.KERNEL_SLUG):
        state["pushes"] += 1
        if state["pushes"] < 3:
            raise kp.PainterUnavailable("Kaggle refused the job: Maximum batch GPU session count of 2 reached.")

    def status(c, slug=kp.KERNEL_SLUG):
        state["status"] += 1
        return "complete"   # no run of ours waits: the account is full of others

    monkeypatch.setattr(chatterbox_tts, "enabled", lambda: True)
    monkeypatch.setattr(chatterbox_tts, "reference_clip", lambda v: b"RIFFfake")
    monkeypatch.setattr(kp, "paused_until", lambda: 0.0)
    monkeypatch.setattr(kp, "_push", push)
    monkeypatch.setattr(kp, "_status", status)
    monkeypatch.setattr(kp, "_creds", lambda: ("me", "key"))
    monkeypatch.setattr(kp, "_call", lambda *a, **k: (500, {}))
    monkeypatch.setattr(chatterbox_tts.time, "time", lambda: 1000.0 + state["slept"])

    def sleep(sec):
        state["slept"] += sec

    with pytest.raises(chatterbox_tts.ChatterboxUnavailable, match="output list failed"):
        chatterbox_tts.narrate(["Hello there."], "Kore", sleep=sleep)
    assert state["pushes"] == 3 and state["slept"] >= 2 * chatterbox_tts.BUSY_RETRY_S


def test_chatterbox_gives_up_once_the_wait_is_over(monkeypatch):
    from backend.painting import kaggle_painter as kp
    state = {"slept": 0.0}
    monkeypatch.setattr(chatterbox_tts, "enabled", lambda: True)
    monkeypatch.setattr(chatterbox_tts, "reference_clip", lambda v: b"RIFFfake")
    monkeypatch.setattr(kp, "paused_until", lambda: 0.0)
    monkeypatch.setattr(kp, "_status", lambda c, slug=None: "queued")
    monkeypatch.setattr(kp, "_push", lambda *a, **k: (_ for _ in ()).throw(kp.PainterUnavailable("session count of 2")))
    monkeypatch.setattr(chatterbox_tts.time, "time", lambda: 1000.0 + state["slept"])
    with pytest.raises(chatterbox_tts.ChatterboxBusy):
        chatterbox_tts.narrate(["Hello there."], "Kore", sleep=lambda s: state.__setitem__("slept", state["slept"] + s))
    assert state["slept"] <= chatterbox_tts.BUSY_WAIT_S


def test_chatterbox_never_stacks_a_second_voice_run(monkeypatch):
    """2026-12-14: a voice run given up in Kaggle's queue stayed there; the next one pushed beside it. Now a voice run
    of other lines still on Kaggle is waited for, and one of the same lines is taken over instead of pushed again."""
    from backend.painting import kaggle_painter as kp
    store, state = {}, {"slept": 0.0, "pushes": 0}
    monkeypatch.setattr(kp, "get_setting", lambda key, default=None: store.get(key, default))
    monkeypatch.setattr(kp, "set_setting", lambda key, val: store.__setitem__(key, val))
    monkeypatch.setattr(kp, "RUNS_LOCK", "/tmp/sf-kaggle-runs-test.lock")
    monkeypatch.setattr(chatterbox_tts, "enabled", lambda: True)
    monkeypatch.setattr(chatterbox_tts, "reference_clip", lambda v: b"RIFFfake")
    monkeypatch.setattr(kp, "quota_paused_until", lambda: 0.0)
    monkeypatch.setattr(kp, "_creds", lambda: ("me", "key"))
    monkeypatch.setattr(kp, "_call", lambda *a, **k: (500, {}))
    monkeypatch.setattr(chatterbox_tts.time, "time", lambda: 1000.0 + state["slept"])
    kp.record_push(chatterbox_tts.SLUG, "older lines")
    status = {"s": "queued"}
    monkeypatch.setattr(kp, "_status", lambda c, slug=None: status["s"])

    def push(src, c, slug=None):
        state["pushes"] += 1
        kp.record_push(slug, kp.work_key(src))

    monkeypatch.setattr(kp, "_push", push)

    def sleep(sec):
        state["slept"] += sec
        if state["slept"] > 600 and status["s"] == "queued" and state["pushes"] == 0:
            status["s"] = "complete"    # the older run finally ends
    with pytest.raises(chatterbox_tts.ChatterboxBusy):
        chatterbox_tts.narrate(["Hello there."], "Kore", wait_s=20 * 60, sleep=lambda s: (sleep(s), status.__setitem__("s", "queued") if state["pushes"] else None))
    assert state["pushes"] == 1   # pushed only once the older run had ended, and never a second time
    t_before = state["slept"]
    with pytest.raises(chatterbox_tts.ChatterboxBusy):
        chatterbox_tts.narrate(["Hello there."], "Kore", wait_s=20 * 60, sleep=sleep)
    assert state["pushes"] == 1 and state["slept"] > t_before   # same lines: it waited on the queued run it had


def test_no_new_video_is_started_while_the_voice_run_is_stuck(monkeypatch):
    from backend.painting import kaggle_painter as kp
    from backend.providers import chatterbox_tts as cb
    from backend.providers import orpheus_tts
    monkeypatch.setattr(orpheus_tts, "fits", lambda texts: False)
    monkeypatch.setattr(cb, "enabled", lambda: True)
    monkeypatch.setattr(kp, "quota_paused_until", lambda: 0.0)
    monkeypatch.setattr(kp, "stuck_runs", lambda: {})
    monkeypatch.setattr(kp, "jammed", lambda slug: None)
    assert cb.voice_open("short") == (True, "Chatterbox")
    monkeypatch.setattr(kp, "stuck_runs", lambda: {"stickframe-painter": 1.0})
    assert cb.voice_open("short")[0]          # a stuck painter run leaves the voice its own place
    monkeypatch.setattr(kp, "stuck_runs", lambda: {cb.SLUG: 1.0})
    ok, why = cb.voice_open("long")
    assert not ok and "stuck" in why
    # 2026-12-14: Kaggle started none of our runs for hours; a run just cleared as stuck keeps new videos away
    monkeypatch.setattr(kp, "stuck_runs", lambda: {})
    monkeypatch.setattr(kp, "jammed", lambda slug: 1.0 if slug == cb.SLUG else None)
    ok, why = cb.voice_open("short")
    assert not ok and "cleared as stuck" in why
    monkeypatch.setattr(orpheus_tts, "fits", lambda texts: True)
    assert cb.voice_open("short") == (True, "Orpheus")


def test_a_voice_run_stuck_in_kaggles_queue_is_cleared_and_pushed_again_while_the_video_waits(monkeypatch):
    """2026-12-14: a Short's voice run sat queued from 18:40 for over 50 minutes: the wait only read its status, so the
    stuck-run rule never ran. Now the wait itself clears the stuck run and pushes the same lines again."""
    from backend.painting import kaggle_painter as kp
    store, state = {}, {"slept": 0.0, "pushes": 0, "cleared": 0}
    monkeypatch.setattr(kp, "get_setting", lambda key, default=None: store.get(key, default))
    monkeypatch.setattr(kp, "set_setting", lambda key, val: store.__setitem__(key, val))
    monkeypatch.setattr(kp, "RUNS_LOCK", "/tmp/sf-kaggle-runs-test2.lock")
    monkeypatch.setattr(chatterbox_tts, "enabled", lambda: True)
    monkeypatch.setattr(chatterbox_tts, "reference_clip", lambda v: b"RIFFfake")
    monkeypatch.setattr(kp, "quota_paused_until", lambda: 0.0)
    monkeypatch.setattr(kp, "_creds", lambda: ("me", "key"))
    monkeypatch.setattr(kp, "_call", lambda *a, **k: (500, {}))
    monkeypatch.setattr(chatterbox_tts.time, "time", lambda: 1000.0 + state["slept"])
    monkeypatch.setattr(kp.time, "time", lambda: 1000.0 + state["slept"])

    def clear(c, slug):
        state["cleared"] += 1
        kp.forget_run(slug)
        return True

    def push(src, c, slug=None):
        state["pushes"] += 1
        kp.record_push(slug, kp.work_key(src))

    def status(c, slug=None):
        # nothing of ours before the first push; that run never leaves the queue; the next one finishes
        if state["pushes"] == 0:
            return "complete"
        return "complete" if state["pushes"] >= 2 and state["slept"] > state.get("t2", 1e18) + 120 else "queued"

    monkeypatch.setattr(kp, "clear_stuck", clear)
    monkeypatch.setattr(kp, "_push", push)
    monkeypatch.setattr(kp, "_status", status)

    def sleep(sec):
        state["slept"] += sec
        if state["pushes"] >= 2 and "t2" not in state:
            state["t2"] = state["slept"]
    with pytest.raises(chatterbox_tts.ChatterboxUnavailable, match="output list failed"):
        chatterbox_tts.narrate(["Hello there."], "Kore", wait_s=90 * 60, sleep=sleep)
    assert state["cleared"] == 1 and state["pushes"] == 2
