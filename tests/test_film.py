"""The film engine (backend/film): plan validation, beats, document tracks, drawing, sound plan and checks."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from backend.audio import audio_io
from backend.film import beats as B
from backend.film import editor, graphics as g, planner, qc
from backend.film.shots import DocOp, Shot, paint_subject, sanitize


def _speech(path: Path, words: int, rate: float = 2.6) -> Path:
    """Fake narration: one noise burst per word with short pauses, so the silence finder sees words."""
    sr = audio_io.SR
    out = [np.zeros(int(0.08 * sr))]
    rng = np.random.default_rng(words)
    for i in range(words):
        n = int(sr / rate * 0.75)
        env = np.sin(np.linspace(0, np.pi, n)) ** 0.5
        out.append((rng.standard_normal(n) * 0.2 * env).astype(np.float32))
        out.append(np.zeros(int(sr / rate * (0.25 if i % 4 else 0.6))))
    audio_io.write_wav(path, np.concatenate(out).astype(np.float32))
    return path


# ------------------------------------------------------------------ plan validation
def test_sanitize_clamps_unknowns_and_covers_every_beat():
    raw = {"shots": [{"beats": ["b01"], "type": "hologram", "camera": "orbit", "subject": "your tired face"},
                     {"beats": ["b03", "b01"], "type": "kinetic_text", "text": "invented slogan"},
                     "nonsense"]}
    text = {"b01": "The cursor blinks.", "b02": "You don't.", "b03": "Who wins tonight?"}
    shots, notes = sanitize(raw, ["b01", "b02", "b03"], text)
    assert [s.beat_ids for s in shots] == [["b01"], ["b02"], ["b03"]]
    assert shots[0].type == "detail_insert" and shots[0].camera == "push_in"
    assert "face" not in shots[0].subject and "your" not in shots[0].subject
    assert shots[1].type == "kinetic_text" and shots[1].text == "You don't."          # uncovered beat -> its own words
    assert shots[2].text == "Who wins tonight?"                                         # invented words replaced
    assert [s.id for s in shots] == ["shot_01", "shot_02", "shot_03"]
    assert any("unknown type" in n for n in notes)


def test_paint_subject_never_names_people():
    assert paint_subject("a man rubbing his eyes at a desk") == "a rubbing at a desk"
    assert paint_subject("you") == "an empty desk at night"


def test_rule_planner_and_variety_repair():
    bs = [B.Beat(f"b{i:02d}", "s", t, i * 2.0, i * 2.0 + 1.5) for i, t in enumerate(
        ["The cursor blinks.", "You type a title.", "Backspace again.", "You delete it.", "Phone buzzes.",
         "Three minutes pass.", "Goodnight?"], 1)]
    p = planner.plan("t", bs, {}, use_model=False)
    shots = p["shots"]
    assert len(shots) == len(bs) and shots[0].type == "kinetic_text" and shots[-1].type == "kinetic_text"
    assert {s.type for s in shots} >= {"screen_doc", "phone_notify", "clock"}
    assert not planner.variety_problems(shots)


# ------------------------------------------------------------------ beats
def test_beats_follow_the_audio(tmp_path):
    a = _speech(tmp_path / "a.wav", 8)
    b = _speech(tmp_path / "b.wav", 5)
    clips, end = B.place_clips([{"id": "s1", "text": "The cursor blinks. You don't. Who wins tonight?", "path": a},
                                {"id": "s2", "text": "Blank document. Type something.", "path": b}])
    assert clips[0]["start"] == B.LEAD_IN and clips[1]["start"] > clips[0]["start"] + clips[0]["duration"]
    words = B.words_for(clips)
    assert len(words) == 12
    beats = B.make_beats(clips, words)
    assert all(b.dur >= B.MIN_BEAT - 1e-6 or b is beats[-1] for b in beats)
    assert " ".join(b.text for b in beats).split() == [w.text for w in words]
    bounds = B.shot_bounds(beats, [[b.id] for b in beats], end)
    assert bounds[0][0] == 0 and bounds[-1][1] == end
    for (s, _), bt in zip(bounds[1:], beats[1:]):
        assert bt.start - 0.13 <= s <= bt.start


# ------------------------------------------------------------------ document
def test_doc_track_types_deletes_and_carries_over():
    s1 = Shot("shot_01", ["b01"], "screen_doc", ops=[DocOp("type", "Project Notes")])
    t1 = g.doc_track(s1, 3.0, g.DocState())
    assert t1.end.text == "Project Notes" and t1.at(0.0)[0] == "" and t1.at(3.0)[0] == "Project Notes"
    assert len([x for x in t1.sounds if x[1] == "click"]) == len("ProjectNotes")
    times = [k[0] for k in t1.keys]
    assert times == sorted(times) and times[-1] < 3.0
    s2 = Shot("shot_02", ["b02"], "screen_doc", ops=[DocOp("backspace_all"), DocOp("type", "Okay")])
    t2 = g.doc_track(s2, 3.0, t1.end)
    assert t2.at(0.0)[0] == "Project Notes" and t2.end.text == "Okay"
    s3 = Shot("shot_03", ["b03"], "screen_doc", ops=[DocOp("highlight"), DocOp("delete")])
    t3 = g.doc_track(s3, 2.0, t2.end)
    assert any(sel for _, _, sel in t3.keys) and t3.end.text == ""


@pytest.mark.parametrize("typ", ["screen_doc", "phone_notify", "clock", "kinetic_text", "compare"])
def test_every_code_shot_draws(typ):
    s = Shot("shot_01", ["b01"], typ, text="The cursor blinks", ops=[DocOp("type", "Okay")], clock_from="2:47",
             clock_to="2:50", left="cursor", right="breath", frame="close")
    tr = g.doc_track(s, 3.0, g.DocState())
    for u in (0.0, 1.5, 2.95):
        tl = editor.Timeline(shots=[s], beats=[B.Beat("b01", "s", "The cursor blinks", 0, 3)], words=[], clips=[], end=3.0,
                             W=540, H=960, tracks={s.id: tr})
        s.start, s.end = 0.0, 3.0
        img = editor.frame_at(tl, s, u, editor._Pictures(540, 960), g.NIGHT, None)
        assert img.size == (540, 960)
        a = np.asarray(img)
        assert a.std() > 4   # not a blank frame


def test_clock_reaches_its_end_time_and_ticks():
    s = Shot("shot_01", ["b01"], "clock", clock_from="2:47", clock_to="2:50")
    assert g.clock_value(s, 0.0, 3.0)[0] == "2:47" and g.clock_value(s, 3.0, 3.0)[0] == "2:50"
    assert len(g.clock_ticks(s, 3.0)) == 3


def test_camera_box_stays_inside_the_picture():
    for cam in ("still", "push_in", "pull_out", "pan_left", "pan_right", "drift_up", "drift_down"):
        for k in (0.0, 0.5, 1.0):
            x0, y0, x1, y1 = editor.camera_box(cam, k, 1253, 2228, 1080, 1920)
            assert x0 >= -1e-6 and y0 >= -1e-6 and x1 <= 1253 + 1e-6 and y1 <= 2228 + 1e-6
            assert abs((x1 - x0) / (y1 - y0) - 1080 / 1920) < 1e-3


# ------------------------------------------------------------------ sound and checks
def _timeline(tmp_path) -> editor.Timeline:
    a = _speech(tmp_path / "a.wav", 6)
    b = _speech(tmp_path / "b.wav", 6)
    clips, end = B.place_clips([{"id": "s1", "text": "Blank document. You type Okay.", "path": a},
                                {"id": "s2", "text": "Phone lights up. You refuse it.", "path": b}])
    words = B.words_for(clips)
    beats = B.make_beats(clips, words)
    raw = {"shots": [{"beats": [beats[0].id], "type": "screen_doc", "ops": [{"op": "type", "text": "Okay"}]}]
           + [{"beats": [bt.id], "type": "phone_notify" if "Phone" in bt.text else "kinetic_text"} for i, bt in enumerate(beats[1:], 1)]}
    shots, _ = sanitize(raw, [b.id for b in beats], {b.id: b.text for b in beats})
    for s, (x, y) in zip(shots, B.shot_bounds(beats, [s.beat_ids for s in shots], end)):
        s.start, s.end = x, y
    tl = editor.Timeline(shots=shots, beats=beats, words=words, clips=clips, end=end, W=540, H=960)
    editor.prepare(tl)
    return tl


def test_sound_plan_and_temporal_checks(tmp_path):
    tl = _timeline(tmp_path)
    plan = editor.sound_plan(tl)
    names = [x["sfx"] for x in plan["sfx"]]
    assert "click" in names and "phone_buzz" in names
    assert len(plan["narration"]) == 2
    res = qc.temporal(tl, plan)
    assert all(r["ok"] for r in res), [r for r in res if not r["ok"]]
    # a sound moved off its shot is caught
    plan["sfx"].append({"sfx": "phone_buzz", "at": 0.5, "volume_db": -20})
    assert not next(r for r in qc.temporal(tl, plan) if "buzz" in r["check"])["ok"]


def test_semantic_check_without_answers_is_not_a_pass(tmp_path):
    tl = _timeline(tmp_path)
    from PIL import Image
    fr = {}
    for s in tl.shots:
        p = tmp_path / f"{s.id}.png"
        Image.new("RGB", (54, 96), (30, 30, 30)).save(p)
        fr[s.id] = p
    res = qc.semantic(tl, fr, ask=lambda *a, **k: [])
    assert res and all(r["level"] == "unchecked" for r in res)
    assert not qc.summary(res)["passed"]
    good = qc.semantic(tl, fr, ask=lambda *a, **k: [{"model": "m", "matches": True, "readable": True, "defect": False}])
    assert qc.summary(good)["passed"]


def test_dhash_tells_different_pictures_apart():
    from PIL import Image
    a = Image.linear_gradient("L").convert("RGB")
    b = a.transpose(Image.FLIP_TOP_BOTTOM)
    assert qc.hamming(qc.dhash(a), qc.dhash(a)) == 0 and qc.hamming(qc.dhash(a), qc.dhash(b)) > 20


@pytest.mark.slow
def test_small_film_renders_and_passes_hard_checks(tmp_path):
    tl = _timeline(tmp_path)
    rr = editor.render(tl, tmp_path, "t")
    fr = qc.frames(Path(rr["path"]), tl, tmp_path / "frames")
    res = qc.hard(tl, Path(rr["path"]), fr, rr["audio"], rr["video"]["caption_box"])
    enc = next(r for r in res if r["check"].startswith("encoding"))
    assert enc["ok"], enc


# ------------------------------------------------------------------ switches
def test_engine_defaults_to_film_and_publishing_stays_held():
    from backend.config.settings import DEFAULT_SETTINGS
    from backend.film import job
    assert DEFAULT_SETTINGS["video_engine"] == "film" and DEFAULT_SETTINGS["film_publishing_approved"] is False
    assert job.engine() == "film" and job.publishing_approved() is False


def test_switches_cannot_be_changed_through_the_api():
    from backend.api.routes_system import SETTING_KEYS
    assert "video_engine" not in SETTING_KEYS and "film_publishing_approved" not in SETTING_KEYS


def test_final_render_goes_to_the_film_engine(monkeypatch):
    from backend.api import routes_media
    from backend.jobs import handlers  # noqa: F401 - registers job kinds
    from backend.jobs import queue
    seen = {}
    monkeypatch.setattr(routes_media.projects, "require", lambda pid: None)
    monkeypatch.setattr(routes_media.workflow, "list_segments", lambda pid: [{"segment_key": "s1", "path": "x", "status": "ok"}])
    monkeypatch.setattr(queue, "submit", lambda kind, pid, params, priority=100: seen.update(kind=kind) or {"id": "j"})
    routes_media.render("prj_x", routes_media.RenderIn(mode="final"))
    assert seen["kind"] == "render_film"
    assert "render_film" in queue.HANDLERS


def test_factory_skips_the_puppet_storyboard_for_the_film_engine(monkeypatch):
    from agency import factory as F
    calls = []
    f = F.Factory.__new__(F.Factory)
    monkeypatch.setattr(f, "get", lambda path: {"settings": {"video_engine": "film"}} if path == "/settings" else calls.append(path) or [], raising=False)
    monkeypatch.setattr(f, "_storyboard", lambda *a: calls.append("storyboard"), raising=False)
    monkeypatch.setattr(f, "_paint", lambda *a: calls.append("paint"), raising=False)
    monkeypatch.setattr(f, "post", lambda path, body=None: (_ for _ in ()).throw(F.FactoryError("stop here")), raising=False)
    with pytest.raises(F.FactoryError):
        f._make("prj_x", "short", lambda m: None, {"doc": {}}, {})
    assert "storyboard" not in calls and "paint" not in calls


def test_painting_judge_trusts_the_first_model_for_judgement_calls(monkeypatch):
    from PIL import Image
    from backend.film import vision
    base = {"shows_subject": True, "person": False, "writing": False, "broken": False, "flat_illustration": True,
            "abstract": False}
    img = Image.new("RGB", (8, 8))
    monkeypatch.setattr(vision, "ask", lambda *a, **k: [{"model": "a", **base}, {"model": "b", **base, "broken": True}])
    assert vision.judge_painting(img, "x")["ok"]
    monkeypatch.setattr(vision, "ask", lambda *a, **k: [{"model": "a", **base, "broken": True}, {"model": "b", **base}])
    assert not vision.judge_painting(img, "x")["ok"]
    monkeypatch.setattr(vision, "ask", lambda *a, **k: [{"model": "a", **base}, {"model": "b", **base, "person": True}])
    assert not vision.judge_painting(img, "x")["ok"]
    monkeypatch.setattr(vision, "ask", lambda *a, **k: [{"model": "a", **base}, {"model": "b", **base, "abstract": True}])
    assert not vision.judge_painting(img, "x")["ok"]   # pilot 2: an abstract swirl passed as a laptop vent
    monkeypatch.setattr(vision, "ask", lambda *a, **k: [])
    r = vision.judge_painting(img, "x")
    assert not r["ok"] and r["unchecked"]


def test_region_keeps_the_output_shape_and_stays_inside():
    from backend.film.paint import region
    for box in (None, (0.4, 0.5, 0.5, 0.6), (0.0, 0.0, 0.1, 0.1), (0.9, 0.9, 1.0, 1.0), (0.0, 0.0, 1.0, 1.0)):
        x0, y0, x1, y1 = region(box, 768, 1344, 1080 / 1920)
        assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1
        assert abs((x1 - x0) * 768 / ((y1 - y0) * 1344) - 1080 / 1920) < 0.01
        assert (x1 - x0) >= 0.5 - 1e-6


def test_neighbouring_phone_or_screen_shots_get_different_framing():
    from backend.film.planner import repair_variety
    from backend.film.shots import Shot
    a = Shot(id="shot_01", beat_ids=["b1"], type="phone_notify")
    b = Shot(id="shot_02", beat_ids=["b2"], type="phone_notify")
    notes = repair_variety([a, b])
    assert b.frame == "close" and notes


def test_phone_close_and_night_editor_draw():
    from backend.film import graphics as g
    from backend.film.shots import DocOp, Shot
    p = Shot(id="shot_01", beat_ids=["b1"], type="phone_notify", frame="close", pulses=1)
    assert g.draw_phone(p, 1.0, 3.0, 540, 960, g.NIGHT, None).size == (540, 960)
    s = Shot(id="shot_02", beat_ids=["b2"], type="screen_doc", frame="close", ops=[DocOp.from_any({"op": "type", "text": "Hi"})])
    img = g.draw_screen_close(s, 2.0, 3.0, 540, 960, g.NIGHT, g.doc_track(s, 3.0, g.DocState()))
    assert sum(img.convert("L").resize((1, 1)).getpixel((0, 0)) for _ in [0]) < 90   # dark mode at night, no white flash


def test_plan_problems_split_long_and_erase_ops():
    from backend.film import beats as B
    from backend.film.planner import fix_doc_ops, plan_problems, split_long
    from backend.film.shots import DocOp, Shot
    bs = [B.Beat(f"b{i:02d}", "s", t, i * 2.5, i * 2.5 + 2.2) for i, t in enumerate(
        ["Phone lights up.", "You refuse to glance.", "It chimes.", "Backspace every letter."], start=1)]
    long_phone = Shot(id="shot_01", beat_ids=["b01", "b02", "b03"], type="phone_notify", pulses=2)
    doc = Shot(id="shot_02", beat_ids=["b04"], type="screen_doc", ops=[DocOp("backspace", "")])
    shots = [long_phone, doc]
    assert any("lasts" in p for p in plan_problems(shots, bs))   # pilot 3: a 7.9 s phone shot
    split_long(shots, bs)
    assert len(shots) == 3 and shots[1].type == "phone_notify" and shots[1].frame != shots[0].frame
    assert [s.id for s in shots] == ["shot_01", "shot_02", "shot_03"]
    fix_doc_ops(shots, {b.id: b.text for b in bs})
    assert shots[2].ops[0].op == "backspace_all"   # "every letter" empties the page


def test_close_screen_wraps_long_text():
    from backend.film import graphics as g
    f = g.font("nunito", 100, 800)
    lines = g._wrap("Project Ideas for Notes for Project Ideas Okay", f, 800)
    assert len(lines) >= 2 and all(f.getlength(x) <= 800 for x in lines)


def test_painted_close_ups_must_show_what_the_words_name():
    from backend.film.planner import detail_problems, repair_details
    from backend.film.shots import Shot
    text = {"b01": "A sigh escapes.", "b02": "The mug has gone cold.", "b03": "You stare at the word."}
    lamp = "a desk lamp beside a closed notebook"
    shots = [Shot(id="shot_01", beat_ids=["b01"], type="detail_insert", subject=lamp),        # pilot 4: fits nothing
             Shot(id="shot_02", beat_ids=["b02"], type="detail_insert", subject="a cold mug of coffee"),
             Shot(id="shot_03", beat_ids=["b03"], type="detail_insert", subject="the word written on a cold mug")]
    probs = detail_problems(shots, text)
    assert [i for i, _ in probs] == [0, 2]          # the sigh names no object; shot_03 repeats the mug
    repair_details(shots, text)
    assert shots[0].type == "kinetic_text" and shots[0].text == "A sigh escapes."
    assert shots[1].type == "detail_insert"


def test_full_screen_is_dark_at_night():
    from backend.film import graphics as g
    from backend.film.shots import DocOp, Shot
    s = Shot(id="a", beat_ids=["b1"], type="screen_doc", ops=[DocOp("type", "Notes")])
    img = g.draw_screen_doc(s, 2.0, 3.0, 540, 960, g.NIGHT, g.doc_track(s, 3.0, g.DocState()))
    page = np.asarray(img.crop((100, 300, 440, 400)).convert("L"), dtype=float)
    assert page.mean() < 90     # pilot 4: a white page flashed in a night film


@pytest.mark.parametrize("pose", ["listen", "sigh", "rub_nose", "ignore_phone", "stare", "tired", "lean_back"])
def test_every_figure_pose_draws(pose):
    from backend.film import editor, figure, graphics as g
    s = Shot(id="f", beat_ids=["b1"], type="figure", pose=pose, frame="full", camera="push_in")
    img = figure.draw_figure(s, 1.0, 3.0, 270, 480, g.NIGHT, [], editor.camera_box)
    assert img.size == (270, 480)
    assert figure.describe(pose)


@pytest.mark.parametrize("pose,frame", [("stare", "medium"), ("lean_back", "wide")])
def test_figure_has_a_screen_framing_and_a_room_framing(pose, frame):
    from backend.film import editor, figure, graphics as g
    raw = {"shots": [{"beats": ["b1"], "type": "figure", "pose": pose, "frame": frame},
                     {"beats": ["b2"], "type": "kinetic_text", "frame": frame}]}
    shots, _ = sanitize(raw, ["b1", "b2"], {"b1": "You stare at the word.", "b2": "Okay."})
    assert shots[0].frame == frame and shots[1].frame == "full"   # only the figure has these framings
    img = figure.draw_figure(shots[0], 1.0, 3.0, 270, 480, g.NIGHT, [], editor.camera_box)
    assert img.size == (270, 480)


def test_stare_pose_puts_the_word_on_the_screen():
    from backend.film import figure
    assert figure.POSES["stare"][0].screen == "Okay"     # pilot 7: the close-up hid the laptop and its word


def test_phone_without_a_painting_lies_on_the_drawn_desk():
    from backend.film import graphics as g
    p = Shot(id="p", beat_ids=["b1"], type="phone_notify", frame="full", pulses=1, title="Messages", body="New message")
    img = g.draw_phone(p, 0.5, 3.0, 540, 960, g.NIGHT, None)
    a = np.asarray(img.convert("RGB"), dtype=float)
    r, gg, b = a[..., 0].mean(), a[..., 1].mean(), a[..., 2].mean()
    assert b >= r - 5 and a.mean() < 110   # pilot 7: an orange and purple painted blur; now the navy desk


def test_figure_cuts_to_its_second_pose_on_the_spoken_word():
    from backend.film import figure
    raw = {"shots": [{"beats": ["b1"], "type": "figure", "pose": "sigh", "pose2": "rub_nose", "switch": "rub",
                      "cue": "exhale", "frame": "full"},
                     {"beats": ["b2"], "type": "kinetic_text", "pose": "tired"}]}
    shots, _ = sanitize(raw, ["b1", "b2"], {"b1": "A sigh escapes. You rub your nose.", "b2": "Tired."})
    f, k = shots
    assert (f.pose, f.pose2, f.switch, f.cue) == ("sigh", "rub_nose", "rub", "exhale")
    assert k.pose == "" and k.cue == "none"                  # figure fields stay off other shots
    words = [("A", 0.0), ("sigh", 0.3), ("escapes.", 0.6), ("You", 1.2), ("rub", 1.4)]
    assert figure.state_at(f, 1.0, words).pose == "sigh"
    st = figure.state_at(f, 1.5, words)
    assert st.pose == "rub_nose" and st.frame == "close"    # a cut, with a new framing


def test_vision_stops_asking_once_it_has_enough_answers(monkeypatch):
    from PIL import Image
    from backend.film import vision
    from backend.painting import picture_check as pc
    calls = []
    monkeypatch.setattr(vision, "_FAILS", {})
    monkeypatch.setattr(vision, "_gemini", lambda m, i, p: calls.append(m) or ('{"ok": true}' if m == vision.GEMINI_MODELS[0] else None))
    monkeypatch.setattr(pc, "_groq_ask", lambda i, p, t: calls.append("groq") or '{"ok": true}')
    monkeypatch.setattr(pc, "_ask", lambda *a: calls.append("openrouter") or None)
    img = Image.new("RGB", (8, 8))
    for _ in range(3):
        assert len(vision.ask(img, "q", ["ok"])) == 2
    assert "openrouter" not in calls                      # never asked: two answers were already in
    assert calls.count(vision.GEMINI_MODELS[1]) == 2      # a model that failed twice running is skipped after that
