"""The film timeline (Phase C): exact time base, sync of picture and sound, captions, cuts, saving and reloading, and
that rendering through it gives the same frames and samples as the renderer it replaced."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from backend.audio import audio_io
from backend.audio.mixer import render_mix
from backend.film import beats as B
from backend.film import editor
from backend.film import timeline as T
from backend.film.shots import sanitize
from tests.film_legacy import render_video_legacy, sound_plan_legacy
from tests.test_film import _speech


def _edit(tmp_path, figure: bool = False) -> editor.Timeline:
    """A small edit with a typed document, a phone that buzzes twice with a chime, a clock, kinetic text and
    (optionally) a drawn figure that changes pose on a spoken word."""
    a = _speech(tmp_path / "a.wav", 7)
    b = _speech(tmp_path / "b.wav", 9)
    c = _speech(tmp_path / "c.wav", 6)
    d = _speech(tmp_path / "d.wav", 7)
    segs = [{"id": "s1", "text": "Blank document. You type Okay, then delete it.", "path": a},
            {"id": "s2", "text": "Phone lights up twice. You refuse it, and it buzzes again.", "path": b},
            {"id": "s3", "text": "It is two forty seven at night.", "path": d},
            {"id": "s4", "text": "A sigh escapes. You rub your nose.", "path": c}]
    clips, end = B.place_clips(segs)
    words = B.words_for(clips)
    beats = B.make_beats(clips, words)
    shots_raw = []
    for bt in beats:
        if bt.segment_id == "s1" and not shots_raw:
            shots_raw.append({"beats": [bt.id], "type": "screen_doc",
                              "ops": [{"op": "type", "text": "Okay"}, {"op": "erase"}], "effect": "lid_close"})
        elif "Phone" in bt.text:
            shots_raw.append({"beats": [bt.id], "type": "phone_notify", "pulses": 2, "sfx": "chime",
                              "title": "Reminder", "body": "Call back"})
        elif "forty" in bt.text:
            shots_raw.append({"beats": [bt.id], "type": "clock", "clock_from": "2:46", "clock_to": "2:47"})
        elif figure and "sigh" in bt.text:
            shots_raw.append({"beats": [bt.id], "type": "figure", "pose": "sigh", "pose2": "rub_nose", "switch": "rub",
                              "cue": "exhale", "frame": "full"})
        else:
            shots_raw.append({"beats": [bt.id], "type": "kinetic_text"})
    shots, _ = sanitize({"shots": shots_raw}, [b.id for b in beats], {b.id: b.text for b in beats})
    for s, (x, y) in zip(shots, B.shot_bounds(beats, [s.beat_ids for s in shots], end)):
        s.start, s.end = x, y
    tl = editor.Timeline(shots=shots, beats=beats, words=words, clips=clips, end=end, W=270, H=480)
    editor.prepare(tl)
    return tl


# ------------------------------------------------------------------ time base
def test_time_base_is_exact_for_every_millisecond_and_every_frame_of_an_hour():
    assert T.TICKS_PER_FRAME * T.FPS == T.TICKS_PER_SECOND == audio_io.SR
    for k in range(0, 3_600_000, 7):                    # every 7th millisecond of an hour
        assert T.seconds(T.ticks(k / 1000)) == k / 1000  # the same float, bit for bit
    for i in range(0, 30 * 3600):
        assert T.frame_start(i) / T.TICKS_PER_SECOND == i / 30
        assert T.first_frame_at_or_after(T.frame_start(i)) == i
        assert T.first_frame_at_or_after(T.frame_start(i) + 1) == i + 1


def test_no_drift_where_adding_up_frame_times_would_drift():
    t = 0.0
    for _ in range(30 * 3600):
        t += 1 / 30
    assert t != 3600.0                                  # summing floats drifts...
    assert T.frame_start(30 * 3600) == 3600 * T.TICKS_PER_SECOND   # ...whole ticks do not


# ------------------------------------------------------------------ building and checking
def test_build_is_consistent_and_covers_every_frame(tmp_path):
    tl = _edit(tmp_path, figure=True)
    ft = T.build(tl, title="t", seed=1)
    assert T.validate(ft) == []
    assert ft.frames == int(round(tl.end * 30)) and ft.duration == T.ticks(tl.end)
    owner = T.frame_owner(ft)
    assert -1 not in owner and owner == sorted(owner)
    pic = ft.track("picture")
    assert pic[0].start == 0 and pic[-1].end == ft.duration
    assert all(a.end == b.start for a, b in zip(pic, pic[1:]))
    assert {e.data["kind"] for e in ft.track("actions")} >= {"document", "phone_pulse", "clock_change", "pose",
                                                            "character_cue", "lid_shut"}
    assert ft.film["time_source"] in ("estimate", "mixed", "forced_alignment")
    assert T.rebuild_differences(ft) == []


def test_scene_boundaries_land_just_before_their_first_word(tmp_path):
    tl = _edit(tmp_path)
    ft = T.build(tl)
    beats = {e.id: e for e in ft.track("beats")}
    words = {e.id: e for e in ft.track("words")}
    for k, s in enumerate(ft.track("picture")):
        first_word = words[beats[s.data["shot"]["beat_ids"][0]].data["words"][0]]
        if k == 0:
            assert s.start == 0
        else:
            assert s.start == max(0, first_word.start - T.ticks(0.12))        # 120 ms ahead of the word
        # the cut is on the first frame at or after the shot's start, and that frame is before the word
        assert s.data["first_frame"] == T.first_frame_at_or_after(s.start)
        assert T.frame_start(s.data["first_frame"]) <= first_word.start


def test_every_word_is_captioned_and_captions_follow_the_words(tmp_path):
    tl = _edit(tmp_path)
    ft = T.build(tl)
    words = {e.id: e for e in ft.track("words")}
    seen = []
    worst_lag = 0
    for c in ft.track("captions"):
        ws = [words[i] for i in c.data["words"]]
        seen += c.data["words"]
        assert c.start == ws[0].start and c.end >= ws[-1].end
        assert " ".join(w.data["text"] for w in ws).replace('"', "") == c.data["text"].replace('"', "")
        for w in ws:   # each word is on screen while it is spoken, give or take the hand-over from the caption before
            on = T.frame_start(c.data["first_frame"])
            worst_lag = max(worst_lag, on - w.start)
            assert T.frame_start(c.data["last_frame"]) >= w.start
    assert sorted(seen) == sorted(words)
    # the caption before holds 100 ms past its last word (unchanged from cut 8), so a caption can show up to that hold
    # plus one frame after its first word starts; never later
    assert worst_lag <= T.ticks(0.16)


def test_sounds_sit_on_the_frames_that_show_them(tmp_path):
    tl = _edit(tmp_path)
    ft = T.build(tl)
    acts = {e.id: e for e in ft.track("actions")}
    pic = {e.id: e for e in ft.track("picture")}
    checked = 0
    for e in ft.track("sfx"):
        a = e.anchor
        if a["track"] == "actions":
            act = acts[a["id"]]
            extra = T.ticks(0.05) if e.data["asset"] == "chime" else 0
            assert abs(e.start - (act.start + extra)) <= T.ticks(0.0005)        # to the rounding of the plan
            # the sound starts within one frame of the frame that shows the action
            assert 0 <= T.frame_start(T.first_frame_at_or_after(act.start)) - act.start < T.TICKS_PER_FRAME
            checked += 1
        elif a.get("kind") == "document_key":
            s = pic[a["id"]]
            assert s.start <= e.start < s.end
            checked += 1
        # the mixer places the sound on the sample the timeline names, or one sample early (its float truncation)
        assert e.start - int(T.seconds(e.start) * audio_io.SR) in (0, 1)
    assert checked >= 6
    kinds = [e.data["asset"] for e in ft.track("sfx")]
    assert kinds.count("phone_buzz") == 2 and "chime" in kinds and "clock_tick" in kinds and "click" in kinds


def test_overlapping_sounds_are_allowed_and_all_heard(tmp_path):
    tl = _edit(tmp_path)
    ft = T.build(tl)
    sfx = ft.track("sfx")
    narr = ft.track("narration")
    over_voice = [e for e in sfx if any(n.start <= e.start < n.end for n in narr)]
    assert over_voice                                         # effects under the narration
    buzz = next(e for e in sfx if e.data["asset"] == "phone_buzz")
    chime = next(e for e in sfx if e.data["asset"] == "chime")
    assert buzz.start < chime.start < buzz.start + buzz.data["duration"]   # two effects at once
    assert T.validate(ft) == []
    # mixed together, both effects are in the sound: removing either one changes it
    plan = T.mix_plan(ft)
    base = {"duration": 1.2, "narration": [], "music": {"enabled": False}, "ambience": [], "target_lufs": -14.0,
            "true_peak_db": -1.0}
    def mix(items, name):
        out = tmp_path / f"{name}.wav"
        render_mix({**base, "sfx": [{**i, "at": i["at"] - buzz.start / audio_io.SR + 0.1} for i in items]}, out)
        return audio_io.load_any(out)
    both = mix([x for x in plan["sfx"] if x["sfx"] in ("phone_buzz", "chime")][:2], "both")
    only_buzz = mix([x for x in plan["sfx"] if x["sfx"] == "phone_buzz"][:1], "buzz")
    assert np.abs(both).max() > 0 and not np.allclose(both, only_buzz, atol=1e-4)


def test_validation_catches_broken_timelines(tmp_path):
    ft = T.build(_edit(tmp_path))
    gap = T.loads(T.dumps(ft))
    gap.track("picture")[1].start += T.TICKS_PER_FRAME
    assert any("gap" in p for p in T.validate(gap))
    lost = T.loads(T.dumps(ft))
    lost.track("captions").pop(0)
    assert any("in no caption" in p for p in T.validate(lost))
    late = T.loads(T.dumps(ft))
    late.track("sfx")[0].start = late.duration + 1
    assert any("outside the film" in p for p in T.validate(late))


# ------------------------------------------------------------------ saving and recovery
def test_save_load_round_trip_and_damage_is_refused(tmp_path, monkeypatch):
    ft = T.build(_edit(tmp_path), title="round trip", seed=7)
    p = tmp_path / "timeline.json"
    cs = T.save(ft, p)
    back = T.load(p)
    assert back.to_dict() == ft.to_dict() and T.checksum(back) == cs
    assert T.rebuild_differences(back) == []
    assert T.mix_plan(back) == T.mix_plan(ft)
    # a changed time, a cut-off file and a float time are all refused
    d = json.loads(p.read_text())
    d["tracks"]["sfx"][0]["start"] += 1
    (tmp_path / "edited.json").write_text(json.dumps(d))
    with pytest.raises(T.TimelineError, match="checksum"):
        T.load(tmp_path / "edited.json")
    (tmp_path / "cut.json").write_text(p.read_text()[:-200])
    with pytest.raises(T.TimelineError):
        T.load(tmp_path / "cut.json")
    d = json.loads(p.read_text())
    d["tracks"]["sfx"][0]["start"] = 1.5
    with pytest.raises(T.TimelineError):
        T.Event.from_dict(d["tracks"]["sfx"][0])
    # a crash while saving leaves the last good file in place
    def boom(*a, **k):
        raise OSError("disk full")
    ft2 = T.loads(T.dumps(ft))
    ft2.film["title"] = "changed"
    monkeypatch.setattr(T.os, "replace", boom)
    with pytest.raises(OSError):
        T.save(ft2, p)
    assert T.load(p).film["title"] == "round trip"


def test_the_view_rebuilt_from_the_file_is_the_same_edit(tmp_path):
    tl = _edit(tmp_path, figure=True)
    ft = T.loads(T.dumps(T.build(tl)))
    v = T.view(ft)
    assert [s.to_dict() for s in v.shots] == [s.to_dict() for s in tl.shots]
    assert [(w.text, w.start, w.end) for w in v.words] == [(w.text, w.start, w.end) for w in tl.words]
    assert [(c.text, c.start, c.end) for c in v.cues] == [(c.text, c.start, c.end) for c in tl.cues]
    assert v.end == tl.end and {k: t.keys for k, t in v.tracks.items()} == {k: t.keys for k, t in tl.tracks.items()}


# ------------------------------------------------------------------ the same film as before
def test_mix_plan_is_the_old_sound_plan(tmp_path):
    tl = _edit(tmp_path, figure=True)
    assert T.mix_plan(T.build(tl)) == sound_plan_legacy(tl)
    assert editor.sound_plan(tl) == sound_plan_legacy(tl)


def _framemd5(path: Path) -> list[str]:
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v", "-f", "framemd5", "-"],
                         capture_output=True, text=True, check=True).stdout
    return [ln.split(",")[-1].strip() for ln in out.splitlines() if ln and not ln.startswith("#")]


@pytest.mark.slow
def test_rendering_through_the_timeline_gives_the_same_frames_and_samples(tmp_path):
    tl = _edit(tmp_path, figure=True)
    render_video_legacy(tl, tmp_path / "old.mp4")
    render_mix(sound_plan_legacy(tl), tmp_path / "old.wav")
    rr = editor.render(tl, tmp_path / "new", "film")
    ft = T.load(Path(rr["timeline"]["path"]))
    editor.render_video(T.view(ft), tmp_path / "new_video.mp4", ft=ft)
    old, new = _framemd5(tmp_path / "old.mp4"), _framemd5(tmp_path / "new_video.mp4")
    assert len(old) == len(new) == ft.frames and old == new
    a = (tmp_path / "old.wav").read_bytes()
    b = (tmp_path / "new" / "film_mix.wav").read_bytes()
    assert hashlib.sha256(a).hexdigest() == hashlib.sha256(b).hexdigest()
