"""Agency logic without the network: slots, scoring, niche exploration, notes."""
from tests.rule_storyboard import build_rule_based
import importlib
import json
import time

import pytest


@pytest.fixture()
def agency(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENCY_DB", str(tmp_path / "agency.db"))
    from agency import db
    importlib.reload(db)
    from agency import market, playbook, runner, strategist
    for m in (market, strategist, runner):
        importlib.reload(m)
    strategist.ensure_niches()
    return db, playbook, strategist, runner


def test_niches_seeded_and_explored_evenly(agency):
    db, playbook, strategist, _ = agency
    ids = {n["id"] for n in strategist.niches()}
    assert ids == {n["id"] for n in playbook.NICHES}
    picks = []
    for i in range(2 * len(playbook.NICHES)):
        n = strategist.pick_niche()
        picks.append(n["id"])
        db.execute("INSERT INTO videos (id,niche,status,created_at) VALUES (?,?,?,?)", (f"v{i}", n["id"], "published", time.time()))
    assert sorted(picks) == sorted([n["id"] for n in playbook.NICHES] * 2)


def test_score_orders_sensibly(agency):
    _, _, strategist, _ = agency
    low = strategist.score({"views": 50, "avg_pct": 40, "subs": 0})
    high = strategist.score({"views": 20000, "avg_pct": 90, "subs": 40})
    assert strategist.score(None) is None and high > low


def test_slots_skip_taken_and_past(agency):
    db, playbook, _, runner = agency
    now = time.time()
    s = runner._slots(now)
    assert s and all(t > now for t in s) and s == sorted(s)
    db.execute("INSERT INTO videos (id,niche,status,publish_at,created_at) VALUES ('x','psych','scheduled',?,?)", (s[0], now))
    assert runner._slots(now)[0] == s[1]


def test_notes_include_rules_lessons_and_cap(agency):
    db, playbook, strategist, _ = agency
    db.kv_set("lessons", ["Open with a question about the viewer"])
    n = strategist.niches()[0]
    notes = strategist.notes_for(n)
    assert "VIRAL SHORT RULES" in notes and "Open with a question" in notes


def test_packaging_cleans_untrusted_llm_output():
    from agency import packaging
    junk = {"title": "#viral THE UNFINISHED THREAD OF YOUR BRAIN THAT NEVER ENDS AT ALL EVER AGAIN", "description": "x",
            "keywords": ["All", "zeigarnik effect", "video", "Zeigarnik Effect", "psychology facts", "a" * 60],
            "hashtags": ["#psychology", "psychology", "fyp", "brain facts!"], "pinned_comment": "What's yours?"}
    out = packaging.build(lambda p, n: junk, {"name": "Psych", "pillar": "Psychology", "audience": "adults"},
                          {"title": "T", "premise": "Why unfinished tasks stick in your head all day long."},
                          {"segments": [{"text": "[calm] hello"}]}, [], {})
    assert len(out["title"]) <= 60 and "#" not in out["title"] and not out["title"].isupper()
    assert out["tags"] == ["zeigarnik effect", "psychology facts"]
    assert out["hashtags"] == ["psychology", "brainfacts"]
    assert "#shorts" in out["description"] and len(out["description"]) > 30
    fallback = packaging.build(lambda p, n: (_ for _ in ()).throw(RuntimeError("down")),
                               {"name": "n", "pillar": "Money"}, {"title": "Idea title"}, {}, [], {"titles": ["Meta title"]})
    assert fallback["title"] == "Meta title" and fallback["llm"] is False


def test_storage_never_deletes_outside_workdir(tmp_path, monkeypatch):
    from agency import storage
    work = tmp_path / "work"
    (work / "renders" / "prj_abc" / "job_1" / "stems").mkdir(parents=True)
    (work / "renders" / "prj_abc" / "job_1" / "final.mp4").write_bytes(b"v")
    (work / "renders" / "prj_abc" / "job_1" / "mix.wav").write_bytes(b"w" * 10)
    (work / "renders" / "prj_abc" / "job_0").mkdir()
    (work / "renders" / "prj_abc" / "_segments").mkdir()
    outside = tmp_path / "keep.txt"
    outside.write_text("x")
    monkeypatch.setattr(storage, "WORK", work.resolve())
    assert storage._rm(tmp_path, "keep.txt") == 0 and outside.exists()
    assert storage._rm(work, "..", "keep.txt") == 0 and outside.exists()
    assert storage.purge_project("../..") == 0
    storage.slim_render("prj_abc", work / "renders" / "prj_abc" / "job_1" / "final.mp4")
    left = sorted(p.name for p in (work / "renders" / "prj_abc").rglob("*"))
    assert left == ["final.mp4", "job_1"]
    storage.purge_project("prj_abc")
    assert not (work / "renders" / "prj_abc").exists() and outside.exists()


def test_frame_sheets_are_validated_and_capped(tmp_path, monkeypatch):
    import os
    from agency import storage
    work = (tmp_path / "work").resolve()
    monkeypatch.setattr(storage, "WORK", work)
    monkeypatch.setattr(storage, "SHEETS", work / "data" / "sheets")
    for bad in ("../x", "v1/../../a", "prj_1", ""):
        with pytest.raises(ValueError):
            storage.sheet_path(bad)
    for i in range(storage.SHEETS_KEEP + 3):
        f = storage.sheet_path(f"v17969{i:05d}")
        f.write_bytes(b"jpg")
        os.utime(f, (1000 + i, 1000 + i))
    storage._trim_sheets()
    left = sorted(x.name for x in storage.SHEETS.glob("*.jpg"))
    assert len(left) == storage.SHEETS_KEEP and "v1796900000.jpg" not in left and "v1796900032.jpg" in left


@pytest.mark.parametrize("lights", [[], [{"ref": "l1", "kind": "point", "x": 0.5, "y": 0.3, "on": True}]])
def test_b4_density_fills_scenes_without_characters(lights):
    from backend.animation.motion_analysis import motion_report, static_gaps
    from backend.styles.cartoon import motion_rules
    sc = {"scene_id": "scene_002", "duration": 4.0, "characters": [], "lights": lights,
          "props": [{"ref": "p1", "prop_id": "streetlight", "x": 0.5, "visible": True}],
          "animation_events": [{"id": "e1", "action": "light_flicker", "target": "p1", "start": 0.0, "duration": 4.0}]}
    motion_rules.ensure_motion_density(sc)
    assert max((b - a for a, b in static_gaps(sc, False)), default=0) <= motion_rules.MAX_STATIC
    assert not motion_report(sc, False, 3.0)["only_camera_or_decorative"]


def test_stage_direction_narration_is_detected():
    from agency.factory import stage_lines
    bad = {"segments": [{"text": 'A tiny counter "1" appears on the heart icon.'},
                        {"text": "Screen flashes your top track in bold."},
                        {"text": "You skipped this song twice."}]}
    good = {"segments": [{"text": "You skipped this song twice. Now it's on repeat."},
                         {"text": "Your brain just logged it. One play."}]}
    assert stage_lines(bad) == 2
    assert stage_lines(good) == 0
    # ordinary speech that used to be flagged (and cost whole script attempts live)
    speech = {"segments": [{"text": "Research shows we remember unfinished tasks."}, {"text": "The feeling fades by morning."},
                           {"text": 'Rule one: "Never answer the 3 AM call."'}]}
    assert stage_lines(speech) == 0


def test_stage_repair_rewrites_only_bad_lines_and_keeps_the_picture():
    from agency.factory import Factory

    class Fake(Factory):
        def __init__(self, rewrite):
            self.rewrite, self.calls, self.saved = rewrite, [], None

        def post(self, path, body=None):
            self.calls.append(path)
            if path.endswith("revise-segment"):
                return {"text": self.rewrite}
            self.saved = body["doc"]
            return {"id": "scr_2", "doc": body["doc"], "checks": {"passed": True}}

    cand = {"doc": {"segments": [{"text": "They cut you off.", "visual": "car swerves"},
                                 {"text": "A thought bubble reads total jerk.", "visual": "driver fumes"},
                                 {"text": "Cut to the other driver showing a hospital badge."}]}}
    f = Fake("Your brain has already decided they are a jerk.")
    out = f._repair_stage("prj_x", cand, lambda m: None)
    segs = out["doc"]["segments"]
    assert segs[0] == {"text": "They cut you off.", "visual": "car swerves"}
    assert segs[1]["text"].startswith("Your brain") and segs[1]["visual"] == "driver fumes; A thought bubble reads total jerk."
    assert segs[2]["visual"].startswith("Cut to the other driver")
    assert f.calls.count("/projects/prj_x/script/revise-segment") == 2
    assert cand["doc"]["segments"][1]["text"].startswith("A thought bubble")   # original untouched
    # 2026-12-13: a repair that keeps describing the screen no longer throws the draft away: after one stricter
    # try the line leaves the narration and its picture joins the line before
    stubborn = Fake('Then a badge appears.')
    out = stubborn._repair_stage("prj_x", cand, lambda m: None)
    assert stubborn.calls.count("/projects/prj_x/script/revise-segment") == 4
    segs = out["doc"]["segments"]
    assert [s["text"] for s in segs] == ["They cut you off."]
    assert "thought bubble" in segs[0]["visual"] and "hospital badge" in segs[0]["visual"]


def test_flagged_lines_are_rewritten_in_place_and_bad_edits_are_ignored():
    from agency import story_check
    from agency.factory import is_stage
    doc = {"segments": [{"text": "You find a treehouse for sale.", "visual": "pines"},
                        {"text": "A tow driver pays five hundred dollars for a fifty thousand dollar treehouse."},
                        {"text": "You learn that cash in hand beats a price on paper."}]}
    verdict = {"problems": ["line 2: the price is not believable"], "fixes": ["make the offer fair"]}
    def ask(prompt, max_tokens):
        assert "2. A tow driver" in prompt and "price is not believable" in prompt
        return {"edits": [{"line": 2, "text": "A neighbor offers you half what you paid, in cash, tonight."},
                          {"line": 9, "text": "out of range"}, {"line": 1, "text": "A price tag appears on screen."},
                          {"line": "x", "text": "junk"}]}
    out = story_check.patch_lines(ask, doc, verdict, "money", "short", is_stage)
    assert [s["text"] for s in out["segments"]] == ["You find a treehouse for sale.",
                                                    "A neighbor offers you half what you paid, in cash, tonight.",
                                                    "You learn that cash in hand beats a price on paper."]
    assert out["segments"][0]["visual"] == "pines" and doc["segments"][1]["text"].startswith("A tow driver")
    assert story_check.patch_lines(lambda p, m: {"edits": []}, doc, verdict, "money") is None
    assert story_check.patch_lines(lambda p, m: "nonsense", doc, verdict, "money") is None


def test_a_close_draft_is_fixed_line_by_line_before_a_fresh_one_is_written():
    from agency import factory, story_check

    class Fake(factory.Factory):
        def __init__(self):
            self.saved = None

        def post(self, path, body=None):
            self.saved = body["doc"]
            return {"id": "scr_3", "doc": body["doc"], "checks": {"passed": True}}

        def ask_json(self, prompt, max_tokens=1200):
            if "numbered lines" in prompt:
                return {"edits": [{"line": 1, "text": "You pay twenty dollars for water you could get free."}]}
            return {**{k: 8 for k in story_check.KEYS}, "problems": [], "fixes": []}

    cand = {"doc": {"segments": [{"text": "Water costs a fortune, ten thousand dollars a bottle."}]}}
    got = Fake()._patch("prj_x", cand, {"problems": ["fake price"], "fixes": []}, {"topic": "money"}, "short", 3, print)
    saved, verdict = got
    assert verdict["verdict"] == "pass" and saved["doc"]["segments"][0]["text"].startswith("You pay twenty")


def test_shorts_layout_moves_props_off_figures_but_not_furniture():
    from backend.storyboard.builder import shorts_layout
    sc = {"characters": [{"ref": "a", "x": 0.5}],
          "props": [{"ref": "h", "prop_id": "heart", "x": 0.52}, {"ref": "c", "prop_id": "chair", "x": 0.5},
                    {"ref": "p", "prop_id": "phone", "x": 0.5, "held_by": "a.f"}],
          "texts": [{"text": "one two three four five", "y": 0.1}, {"text": "Key idea", "y": 0.1}]}
    shorts_layout(sc, 0.78)
    props = {p["ref"]: p for p in sc["props"]}
    assert abs(props["h"]["x"] - 0.5) >= 0.2
    assert props["c"]["x"] == 0.5 and props["p"]["x"] == 0.5
    assert [t["text"] for t in sc["texts"]] == ["Key idea"] and sc["texts"][0]["y"] == 0.3
    assert sc["shots"][0]["zoom"] == 1.4 and "zoom" not in sc.get("camera", {})


def test_shorts_layout_varies_pose_and_adds_close_up():
    from backend.storyboard.builder import shorts_layout
    poses = {"stand", "talk", "think", "point", "slump", "react"}
    a = {"duration": 3.0, "characters": [{"ref": "a", "x": 0.5, "expression": "neutral"}], "props": [], "texts": []}
    b = {"duration": 3.0, "characters": [{"ref": "a", "x": 0.5, "expression": "neutral"}], "props": [], "texts": []}
    shorts_layout(a, 0.78, index=0, poses=poses)
    shorts_layout(b, 0.78, index=1, poses=poses, prev_pose=a["characters"][0]["pose"])
    assert a["characters"][0]["pose"] in poses - {"stand"}
    assert b["characters"][0]["pose"] != a["characters"][0]["pose"]
    assert len(a["shots"]) == 1 and len(b["shots"]) == 2 and b["shots"][1]["zoom"] == 2.0


def test_close_up_ends_keywords_at_the_cut():
    from backend.storyboard.builder import shorts_layout
    sc = {"duration": 4.0, "characters": [{"ref": "a", "x": 0.5}], "props": [],
          "texts": [{"text": "Key idea", "start": 0.2, "y": 0.4}, {"text": "Late", "start": 2.5, "y": 0.4}]}
    shorts_layout(sc, 0.78, index=1)
    assert [t["text"] for t in sc["texts"]] == ["Key idea"] and sc["texts"][0]["end"] == 2.0


def test_painting_step_never_blocks_a_video():
    from agency.factory import Factory, FactoryError

    class Fake(Factory):
        def __init__(self, places, fail):
            self.places, self.fail, self.posted = places, fail, []

        def get(self, path, **kw):
            return {"paintable": True, "places": self.places}

        def post(self, path, body=None):
            self.posted.append(path)
            if self.fail:
                raise FactoryError("POST paint -> 500")
            return {"id": "job1"}

        def wait(self, job, label, limit_s=3600):
            return {"result": {"painted": [{"id": "p1"}], "unpainted": ["b@night"], "notes": ["Modal painted 1"]}}

    logs = []
    Fake([{"key": "a@day"}], fail=False)._paint("prj_x", logs.append)
    assert logs and logs[0].startswith("painted 1 place(s), 1 hand-built")
    logs.clear()
    Fake([{"key": "a@day"}], fail=True)._paint("prj_x", logs.append)
    assert logs[0].startswith("painting skipped")
    f = Fake([], fail=False)
    f._paint("prj_x", logs.append)
    assert f.posted == []  # nothing to paint: no job


def test_stale_tick_lock_is_cleared(monkeypatch, tmp_path):
    """A deploy restarted the container mid-tick; the old lock blocked every tick for 3 hours."""
    from agency import runner
    monkeypatch.setattr(runner, "LOCK", tmp_path / "tick.lock")
    runner.LOCK.write_text("999999:12345")
    monkeypatch.setattr(runner, "_owner_alive", lambda text: False)
    runner._lock()                      # dead owner: taken over
    assert runner.LOCK.read_text().startswith(str(__import__("os").getpid()))
    monkeypatch.setattr(runner, "_owner_alive", lambda text: True)
    import pytest
    with pytest.raises(runner.Busy):
        runner._lock()                  # live owner: still busy
    runner._unlock()


def test_niche_failing_the_judge_gets_only_a_small_share(agency, monkeypatch):
    db, playbook, strategist, _ = agency
    t = time.time()
    for i in range(3):
        db.execute("INSERT INTO videos (id,niche,status,created_at) VALUES (?,?,?,?)", (f"r{i}", "adhd_life", "rejected", t + i))
    assert strategist.judge_failing("adhd_life") and not strategist.judge_failing("adhd_brain")
    monkeypatch.setattr(strategist.random, "random", lambda: 0.5)   # the usual case: no probe
    assert all(strategist.pick_niche()["id"] != "adhd_life" for _ in range(20))
    monkeypatch.setattr(strategist.random, "random", lambda: 0.05)  # a probe: the failing niche can be picked again
    assert strategist.pick_niche()["id"] == "adhd_life"
    # one pass among the last three ends the failing state
    db.execute("INSERT INTO videos (id,niche,status,created_at) VALUES (?,?,?,?)", ("p1", "adhd_life", "ready", t + 10))
    assert not strategist.judge_failing("adhd_life")


def test_deploys_dont_cost_attempts(agency, monkeypatch, tmp_path):
    """Deploys cut off videos mid-render; those must not use the day's attempts, and a waiting deploy stops new ones."""
    db, _, _, runner = agency
    t = time.time()
    db.execute("INSERT INTO videos (id,niche,status,error,created_at) VALUES (?,?,?,?,?)",
               ("a", "psych", "failed", "interrupted (server restart)", t))
    db.execute("INSERT INTO videos (id,niche,status,error,created_at) VALUES (?,?,?,?,?)", ("b", "psych", "failed", "final render failed QC", t))
    db.execute("INSERT INTO videos (id,niche,status,created_at) VALUES (?,?,?,?)", ("c", "psych", "ready", t))
    day = runner.attempts_today()
    assert day["n"] == 2 and day["good"] == 1
    monkeypatch.setattr(runner, "HOLD", tmp_path / "agency.hold")
    assert not runner.deploy_hold()
    runner.HOLD.touch()
    assert runner.deploy_hold()
    old = time.time() - runner.HOLD_MAX_AGE - 60
    __import__("os").utime(runner.HOLD, (old, old))
    assert not runner.deploy_hold()     # a hold left behind by a crashed deploy expires


def test_second_acting_beat_changes_the_held_pose():
    """Judge: 'minimal pose variation'. A long Short scene gets a second held pose half way, never the same pose."""
    from backend.storyboard.builder import second_beat
    poses = {"stand", "talk", "think", "lean_in", "shrug", "point", "slump", "cower", "freeze"}
    sc = {"duration": 5.0, "characters": [{"ref": "a", "pose": "think", "expression": "neutral"}], "animation_events": []}
    second_beat(sc, poses, index=0)
    beat = [e for e in sc["animation_events"] if e["id"].startswith("beat_")]
    assert len(beat) == 1 and beat[0]["action"] != "think" and beat[0]["params"]["hold"] and 2.0 < beat[0]["start"] < 3.0
    second_beat(sc, poses, index=1)          # the scene already acts in its second half: nothing added
    assert len(sc["animation_events"]) == 1
    short = {"duration": 2.0, "characters": [{"ref": "a"}], "animation_events": []}
    assert not second_beat(short, poses)["animation_events"]


@pytest.mark.parametrize("style", ["B1", "B4", "B9"])
def test_opening_question_and_answer_never_share_a_line(style):
    # live judge: "doubled text" -- the Shorts rule pushed both opening lines to y=0.3, one over the other
    from backend.storyboard.builder import SHORTS_TEXT_GAP, finish
    from tests.rule_storyboard import build_rule_based
    from tests.scripts import SCRIPTS
    sb = finish(build_rule_based(SCRIPTS["phone"], style, "short")["storyboard"], style, "short",
                "Why phones die", "Heat kills batteries")["storyboard"]
    ys = {t["ref"]: t["y"] for t in sb["scenes"][0]["texts"]}
    assert ys["open_payoff"] - ys["open_setup"] >= SHORTS_TEXT_GAP - 1e-6


def test_texts_on_screen_together_are_unstacked():
    from backend.storyboard.builder import SHORTS_TEXT_GAP, unstack_texts
    a = {"text": "One", "y": 0.3, "start": 0.0}
    a["end"] = 1.9
    b = {"text": "Two", "y": 0.3, "start": 1.0, "end": 1.8}
    c = {"text": "Three", "y": 0.3, "start": 0.0, "end": 0.5}
    d = {"text": "Later", "y": 0.3, "start": 2.0}
    unstack_texts([a, b, c, d])
    assert abs(b["y"] - a["y"]) >= SHORTS_TEXT_GAP - 1e-6 and abs(c["y"] - a["y"]) >= SHORTS_TEXT_GAP - 1e-6
    assert d["y"] == 0.3  # alone on screen by then


@pytest.mark.parametrize("style", ["B1", "B4", "B9"])
def test_hook_question_is_whole_on_the_first_frame(style):
    # live judge: "First frame visual is overly minimalist and fails to hook viewers" -- frame one held one pen stroke
    from backend.storyboard.builder import finish
    from tests.rule_storyboard import build_rule_based
    from tests.scripts import SCRIPTS
    sb = finish(build_rule_based(SCRIPTS["phone"], style, "short")["storyboard"], style, "short",
                "Why phones get warm", "Heat is work")["storyboard"]
    hook = next(t for t in sb["scenes"][0]["texts"] if t["ref"] == "open_setup")
    assert hook["start"] == 0.0 and hook["reveal"] == "none"
    pay = next(t for t in sb["scenes"][0]["texts"] if t["ref"] == "open_payoff")
    assert pay["reveal"] != "none"  # the answer still writes on


def test_each_niche_is_a_numbered_series(agency):
    db, playbook, strategist, _ = agency
    from agency import packaging
    now = time.time()
    for i, st in enumerate(("published", "scheduled", "rejected", "failed")):
        db.execute("INSERT INTO videos (id,niche,status,created_at,updated_at,attempts) VALUES (?,?,?,?,?,1)",
                   (f"v{i}", "adhd_life", st, now, now))
    s = strategist.series_for("adhd_life")
    assert s["name"] == "ADHD Moments" and s["episode"] == 3  # rejected and failed videos don't count
    assert len(s["cta"].rstrip(".").split()) <= 5
    notes = strategist.notes_for(next(n for n in strategist.niches() if n["id"] == "adhd_life"))
    assert "episode 3" in notes and s["cta"] in notes
    out = packaging.build(lambda p, n: {"title": "The keys in your hand", "description": "You searched ten minutes for the keys you were holding."},
                          {"name": "ADHD moments", "pillar": "ADHD everyday life"}, {"title": "T"}, {"segments": []}, [], {}, series=s)
    assert out["description"].startswith("ADHD Moments #3\n") and "#ADHDMoments" in out["description"]


def test_judge_looks_at_each_scene_finished():
    """The judge's frames are each scene's finished picture (just before its cut), not evenly spaced moments that
    catch a pen mid-drawing."""
    from agency import judge
    scenes = [{"start": i * 3.0, "duration": 3.0} for i in range(15)]
    ts = judge.sample_times(45.0, scenes)
    assert len(ts) == 12 and ts == sorted(ts)
    assert ts[0] == pytest.approx(3.0 - judge.SETTLE) and ts[-1] == pytest.approx(45.0 - judge.SETTLE)
    for t in ts:  # every frame sits in the last moment of its scene
        assert (t % 3.0) == pytest.approx(3.0 - judge.SETTLE)
    few = [{"start": 0.0, "duration": 10.0}, {"start": 10.0, "duration": 4.0}, {"start": 14.0, "duration": 6.0}]
    ts = judge.sample_times(20.0, few)
    assert len(ts) == 12 and all(0 < t < 20 for t in ts)
    assert 10.0 - judge.SETTLE in ts and 20.0 - judge.SETTLE in ts
    assert len(judge.sample_times(30.0, None)) == 12  # no timeline: evenly spaced as before


def test_market_ranks_topics_by_proven_demand_and_keeps_the_channels_line():
    from agency import market
    now = time.time()
    vids = [
        {"title": "My ADHD brain when the task is due by 3pm", "views": 99_701, "subs": 308, "t": now - 3 * 86400,
         "channel": "a"},
        {"title": "When your ADHD brain opens 27 tabs at once", "views": 29_280, "subs": 111, "t": now - 12 * 86400,
         "channel": "b"},
        {"title": "ADHD racing thoughts at 3am", "views": 9_000, "subs": 200, "t": now - 4 * 86400, "channel": "c"},
        {"title": "ADHD and running late again", "views": 20_000, "subs": 900, "t": now - 2 * 86400, "channel": "d"},
        {"title": "The ADHD Leash Trend!", "views": 4_343_507, "subs": 99_000, "t": now - 5 * 86400, "channel": "e"},
        {"title": "This ADHD Leash is loud", "views": 1_404_432, "subs": 11_000, "t": now - 3 * 86400, "channel": "e"},
        {"title": "2 Hour ADHD Focus Music timer", "views": 500_000, "subs": 900, "t": now - 3 * 86400, "channel": "f"},
        {"title": "5 Signs of ADHD in adults", "views": 900_000, "subs": 50, "t": now - 86400},     # a self-test
        {"title": "ADHD at work: the meeting", "views": 1_500, "subs": 90_000, "t": now - 86400},  # no breakout
    ]
    ranked = market.rank(vids, now)
    # one channel's viral pair proves nothing; focus music is not a story; a self-test is off the channel's line
    assert [t["id"] for t in ranked] == ["time", "thoughts"]
    assert ranked[0]["count"] == 2 and ranked[0]["proof"][0]["title"].startswith("My ADHD brain")
    assert market.clean_title("I&#39;m lazy 😭 #shorts #adhd") == "I'm lazy"
    assert not market.english("Warum ich niemals stillsitzen kann") and not market.english("Cómo hacer TDAH")
    assert market.english("POV: When ADHD strikes right before he leaves")


def test_every_video_takes_the_most_wanted_topic_it_has_not_just_covered(agency):
    db, playbook, strategist, runner = agency
    from agency import market
    assert not market.ready()                     # no scan: no new video starts on a guess
    db.kv_set(market.KEY, {"day": time.strftime("%Y-%m-%d"), "short": [
        {"id": "time", "name": "time blindness and deadlines", "score": 9, "count": 3,
         "proof": [{"title": "My ADHD brain when the task is due by 3pm", "views": 99701, "days": 3, "subs": 308}]},
        {"id": "thoughts", "name": "a busy mind", "score": 5, "count": 2,
         "proof": [{"title": "27 tabs at once", "views": 29280, "days": 12, "subs": 111}]}]})
    assert market.ready()
    niche = strategist.niches()[0]
    plan = strategist.plan_for(niche)
    assert plan["topic"] == "time"
    notes = strategist.notes_for(niche, "short", plan)
    assert notes.startswith("TOPIC FROM THE MARKET") and "99,701 views in 3 days" in notes
    assert "time blindness" in strategist.with_topic(niche, plan)["topic"]
    db.execute("INSERT INTO videos (id,niche,status,created_at,experiment) VALUES (?,?,?,?,?)",
               ("v1", niche["id"], "ready", time.time(), json.dumps({"plan": plan})))
    assert strategist.plan_for(niche)["topic"] == "thoughts"    # just covered: the next most wanted



def test_every_series_has_one_recurring_host():
    """Channel identity: each series stars the same original figure, and the studio casts it as the lead."""
    from agency import playbook
    from backend.storyboard import builder
    from backend.styles.registry import get_style
    from tests.scripts import SCRIPTS

    hosts = {n["id"]: (playbook.SERIES[n["id"]]["host"], n["style"]) for n in playbook.NICHES}
    assert len({h for h, _ in hosts.values()}) == len(hosts)
    for host, style in hosts.values():
        assert host in get_style(style).characters()
    sb = build_rule_based(SCRIPTS["phone"], "B4", "short")["storyboard"]
    sb["scenes"][0]["characters"].append({"ref": "other", "character_id": "mara", "x": 0.8})
    lead = builder.cast_host(sb, "mara", "B4")
    ids = {c["ref"]: c["character_id"] for sc in sb["scenes"] for c in sc.get("characters", [])}
    assert ids[lead] == "mara" and ids["other"] != "mara"
    assert builder.cast_host(sb, "b9_lena", "B4") is None  # a host from another style is ignored


def test_long_videos_daily_in_their_own_slot(agency):
    """A long video every day (owner: no limit of our own), one per day, never in a Shorts slot or queue."""
    import calendar
    db, playbook, strategist, runner = agency
    from agency import packaging
    on = calendar.timegm((2027, 1, 4, 9, 0, 0))
    assert all(runner.long_due(on + k * 86400) for k in range(7))  # every weekday
    db.execute("INSERT INTO videos (id,niche,fmt,status,created_at) VALUES ('L1','money','long','ready',?)", (on - 3600,))
    assert not runner.long_due(on)          # one is already made today
    assert runner.long_due(on + 86400)      # and the next is due tomorrow
    assert runner.backlog() == 0             # and it doesn't fill the Shorts queue
    slot = runner._slots(on, fmt="long")[0]
    assert time.strftime("%H:%M", time.gmtime(slot)) == playbook.LONG["slot_utc"]
    assert all(time.strftime("%H:%M", time.gmtime(t)) in playbook.PUBLISH_SLOTS_UTC for t in runner._slots(on))
    assert "LONG VIDEO RULES" in strategist.notes_for(strategist.niches()[0], "long")
    assert "HORIZONTAL" in strategist.storyboard_notes_for(strategist.niches()[0], "long")
    meta = packaging.build(lambda p, n: {"title": "How banks really make money", "description": "Where your deposit goes."},
                           {"name": "Money", "pillar": "Money basics", "audience": "adults"}, {"title": "t"},
                           {"segments": []}, [], {}, fmt="long")
    assert "#shorts" not in meta["description"]
    assert runner.watch_url({"fmt": "long", "yt_id": "abc"}).endswith("watch?v=abc")


def test_long_tries_dont_use_up_the_shorts_cap(agency):
    """2026-12-12: two failed long tries counted in the Shorts' daily attempts and stopped the day's Shorts."""
    db, _, _, runner = agency
    t = time.time()
    for i in range(2):
        db.execute("INSERT INTO videos (id,niche,fmt,status,error,created_at) VALUES (?,?,?,?,?,?)",
                   (f"L{i}", "money", "long", "failed", "narration missing", t - i))
    db.execute("INSERT INTO videos (id,niche,status,created_at) VALUES (?,?,?,?)", ("s1", "psych", "ready", t))
    day = runner.attempts_today()
    assert day["n"] == 1 and day["good"] == 1


def test_playbook_changes_reach_the_live_ledger(agency):
    """A niche moves when the playbook moves it; review weight and status are kept. Owner 2026-12-13: every video is
    about ADHD, so the old niches and any non-ADHD one are retired, and an ADHD angle the review opened stays."""
    db, playbook, strategist, _ = agency
    db.execute("UPDATE niches SET style='B9', weight=2.5, status='winning' WHERE id='adhd_hacks'")
    for nid in ("money", "ai1", "adhd_naps"):
        db.execute("INSERT INTO niches (id,name,style,pillar,audience,topic,direction,queries,status,weight,created_at) "
                   "VALUES (?,?,'B9','p','a','t','d','[]','testing',1.0,0)", (nid, nid))
    strategist.ensure_niches()
    rows = {r["id"]: r for r in db.rows("SELECT * FROM niches")}
    want = next(n for n in playbook.NICHES if n["id"] == "adhd_hacks")
    assert rows["adhd_hacks"]["style"] == want["style"] != "B9"
    assert rows["adhd_hacks"]["weight"] == 2.5 and rows["adhd_hacks"]["status"] == "winning"
    assert rows["money"]["status"] == rows["ai1"]["status"] == "killed" and rows["adhd_naps"]["status"] == "testing"
    assert {n["id"] for n in strategist.niches()} == {"adhd_life", "adhd_brain", "adhd_hacks", "adhd_kind", "adhd_naps"}
    assert all(n["style"] == playbook.ENGINE for n in strategist.niches(False))
    assert all("never tell a viewer they have ADHD" in n["direction"] and "not broken" in n["direction"]
               for n in playbook.NICHES)
    assert set(playbook.SERIES) == {n["id"] for n in playbook.NICHES}


def test_shorts_vary_in_length_story_form_and_place(agency):
    """Phase 6: Shorts come in three lengths (up to about 2 minutes), each video gets a story form that suits its
    niche and wasn't used in the niche's last videos, and a main setting the channel hasn't used lately."""
    import json as _json
    import random
    db, playbook, strategist, runner = agency
    random.seed(3)
    rules = next(n for n in strategist.niches() if n["id"] == "adhd_life")
    seen_len, seen_form = set(), []
    for i in range(12):
        plan = strategist.plan_for(rules)
        seen_len.add(plan["length"])
        seen_form.append(plan["form"])
        assert plan["form"] in {f["id"] for f in playbook.STORY_FORMS if not f["niches"] or "adhd_life" in f["niches"]}
        db.execute("INSERT INTO videos (id,niche,fmt,status,created_at,experiment) VALUES (?,?,?,?,?,?)",
                   (f"P{i}", "adhd_life", "short", "ready", time.time() + i, _json.dumps({"plan": plan})))
    assert seen_len == {"quick", "extended", "story"}
    assert all(a != b for a, b in zip(seen_form, seen_form[1:]))          # never the same form twice in a row
    notes = strategist.notes_for(rules, "short", plan)
    L = next(x for x in playbook.SHORT_LENGTHS if x["id"] == plan["length"])
    assert f"LENGTH: {L['words']} spoken words" in notes and "{{" not in notes
    assert "STORY FORM FOR THIS EPISODE" in notes and "MAIN SETTING" in notes
    assert all(L["max_s"] * 1.15 < playbook.SHORT_MAX_S for L in playbook.SHORT_LENGTHS)
    # the weekly review moves the length weights from measured scores
    perf = [{"score": 8.0 if p["length"] == "story" else 4.0, "experiment": _json.dumps({"plan": p})}
            for p in [{"length": "story"}] * 4 + [{"length": "quick"}] * 4]
    strategist._weigh_lengths(perf)
    w = db.kv_get("length_weights")
    assert w["story"] > w["quick"] >= 0.08


def test_upload_times_follow_the_numbers(agency):
    """Phase 7: once three upload times each have a fair sample, a time clearly behind the best is swapped for an
    untried one; the next uploads use the new times."""
    import calendar
    db, playbook, strategist, runner = agency
    day = calendar.timegm((2027, 1, 4, 0, 0, 0))
    perf = []
    for slot, sc in (("13:00", 7.0), ("16:00", 6.5), ("20:00", 3.0)):
        h, m = map(int, slot.split(":"))
        perf += [{"publish_at": day + k * 86400 + h * 3600 + m * 60, "score": sc} for k in range(playbook.SLOT_SAMPLE)]
    lines = strategist._tune_slots(perf)
    new = strategist.publish_slots()
    assert "20:00" not in new and playbook.SLOT_CANDIDATES_UTC[0] in new and len(new) == len(playbook.PUBLISH_SLOTS_UTC)
    assert any("dropped" in x for x in lines)
    times = {time.strftime("%H:%M", time.gmtime(t)) for t in runner._slots(day)}
    assert times == set(new)
    assert strategist._tune_slots(perf[:4]) and strategist.publish_slots() == new   # too little data: no change


def test_videos_the_owner_took_off_the_schedule_dont_use_up_attempts(agency):
    db, _, _, runner = agency
    t = time.time()
    db.execute("INSERT INTO videos (id,niche,status,error,created_at) VALUES (?,?,?,?,?)",
               ("h1", "money", "rejected", "held back by the owner on 2026-12-12: taken off the schedule", t))
    db.execute("INSERT INTO videos (id,niche,status,error,created_at) VALUES (?,?,?,?,?)",
               ("r1", "money", "rejected", "judge: weak hook", t))
    assert runner.attempts_today()["n"] == 1


def test_editing_talk_counts_as_a_stage_line():
    from agency.factory import is_stage
    assert is_stage("In the cut it shrinks to a keychain, a quick visual metaphor.")
    assert is_stage("The camera lingers on the empty swing.")
    assert not is_stage("The frame leans, crooked and unsafe.")
    assert not is_stage("You cut the rope and walk away.")


def test_a_video_keeps_its_project_from_the_start_so_a_cut_off_one_is_swept(agency):
    db, _, _, runner = agency
    db.execute("INSERT INTO videos (id,niche,status,created_at) VALUES (?,?,?,?)", ("v1", "n", "producing", time.time()))
    runner._produce_log("v1", "project prj_1a26f422a069c74560c (CARTOON)")
    runner._produce_log("v1", "idea: something about a project prj_zzz")
    assert db.rows("SELECT project_id FROM videos WHERE id='v1'")[0]["project_id"] == "prj_1a26f422a069c74560c"


def test_nothing_of_an_uploaded_video_stays_and_cut_off_failures_are_swept(agency, tmp_path, monkeypatch):
    # the owner, 2026-12-13: nothing is kept on the server after YouTube; paintings of uploaded videos stayed
    import importlib as _il
    from agency import storage
    _il.reload(storage)
    db = agency[0]
    work = (tmp_path / "work").resolve()
    monkeypatch.setattr(storage, "WORK", work)
    for pid in ("prj_up1", "prj_up2", "prj_cut", "prj_new", "prj_mine"):
        (work / "projects" / pid / "paintings").mkdir(parents=True)
        (work / "projects" / pid / "paintings" / "p.png").write_bytes(b"x" * 100)
        (work / "renders" / pid).mkdir(parents=True)
    old, now = time.time() - 2 * 86400, time.time()
    db.execute("INSERT INTO videos (id,niche,status,project_id,video_path,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
               ("v1000001", "n", "published", "prj_up1", None, old, old))
    db.execute("INSERT INTO videos (id,niche,status,project_id,video_path,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
               ("v1000002", "n", "scheduled", "prj_up2", "renders/prj_up2/final.mp4", now, now))
    db.execute("INSERT INTO videos (id,niche,status,created_at,updated_at) VALUES (?,?,?,?,?)",
               ("v1000003", "n", "failed", old, old))
    db.execute("INSERT INTO videos (id,niche,status,created_at,updated_at) VALUES (?,?,?,?,?)",
               ("v1000004", "n", "failed", now, now))
    db.log("produce", "v1000003: project prj_cut (CARTOON)")
    db.log("produce", "v1000004: project prj_new (CARTOON)")
    storage.sweep()
    for pid in ("prj_up1", "prj_up2", "prj_cut"):
        assert not (work / "projects" / pid / "paintings").exists() and not (work / "renders" / pid).exists(), pid
    assert (work / "projects" / "prj_new" / "paintings" / "p.png").exists()  # failed today: kept a day for checks
    assert (work / "projects" / "prj_mine" / "paintings" / "p.png").exists()  # not the agency's: never touched


def test_a_failed_ai_storyboard_is_asked_again_and_never_falls_back_to_the_rule_one():
    # 2026-12-13: the rule-based fallback drew a laundromat story in an office and a classroom (judge 3.72)
    from agency.factory import Factory, FactoryError

    class Fake(Factory):
        def __init__(self, fails):
            self.fails, self.posted = fails, []

        def post(self, path, body=None):
            self.posted.append((path, (body or {}).get("method")))
            return {"id": "job"}

        def wait(self, job, label, limit_s=3600):
            if self.fails:
                self.fails -= 1
                raise FactoryError("storyboard FAILED: missing segments")
            return {"result": {}}

        def get(self, path, **kw):
            return {"latest": {"id": "sb1"}}

    logs = []
    f = Fake(1)
    f._storyboard("prj_x", "short", logs.append)
    assert [m for _, m in f.posted if m] == ["ai", "ai"] and "asking again" in logs[0]
    assert f.posted[-1][0].endswith("/storyboard/sb1/approve")
    f = Fake(2)
    with pytest.raises(FactoryError, match="before painting"):
        f._storyboard("prj_x", "short", logs.append)
    assert "rule" not in [m for _, m in f.posted] and not any("approve" in p for p, _ in f.posted)


def test_a_cut_off_videos_leftover_studio_jobs_are_cancelled(agency):
    # 2026-12-13: after a deploy the cut-off video's queued storyboard ran 15 minutes and the next Short waited on it
    db, _, _, _ = agency
    from agency import factory
    importlib.reload(factory)
    f = factory.Factory.__new__(factory.Factory)
    seen = {"get": None, "cancel": []}

    def get(path, **kw):
        seen["get"] = (path, kw.get("params"))
        return [{"id": "job1"}, {"id": "job2"}]

    f.get = get
    f.post = lambda path, body=None: seen["cancel"].append(path)
    assert f.drop_jobs("prj_x") == 2
    assert seen["get"] == ("/jobs", {"project_id": "prj_x", "state": "QUEUED,RUNNING,PAUSED"})
    assert seen["cancel"] == ["/jobs/job1/cancel", "/jobs/job2/cancel"]
    assert any("cancelled 2 leftover" in r["text"] for r in db.rows("SELECT text FROM log"))


def test_streak_counts_judged_passes_in_a_row(agency, monkeypatch):
    import json
    db, _p, _s, runner = agency
    monkeypatch.setattr(runner.youtube, "channel", lambda: (_ for _ in ()).throw(RuntimeError("offline")))
    rows = [("v1", "rejected", {"judge": {"verdict": "fail"}}), ("v2", "ready", {"judge": {"verdict": "pass"}}),
            ("v3", "failed", {}), ("v4", "rejected", {"judge": {"verdict": "unjudged"}}),
            ("v5", "scheduled", {"judge": {"verdict": "pass"}})]
    for i, (vid, status, exp) in enumerate(rows):
        db.execute("INSERT INTO videos (id,niche,fmt,status,created_at,updated_at,attempts,experiment) VALUES (?,?,?,?,?,?,1,?)",
                   (vid, "n", "short", status, 1000 + i, 1000 + i, json.dumps(exp)))
    assert runner.streak() == 2
    assert "Shorts passed in a row: 2" in runner.daily_report()


def test_a_line_about_the_face_is_seen_on_the_face():
    from backend.storyboard.builder import FACE_LINE, shorts_layout
    # Homework Short 2026-12-13: "Eyebrows shoot up. Mouth twists." was a small figure across the kitchen
    assert FACE_LINE.search("eyebrows shoot up. mouth twists. of course.")
    assert not FACE_LINE.search("footsteps pad toward the kitchen.")
    sc = {"duration": 3.0, "characters": [{"ref": "a", "x": 0.6}], "props": [], "texts": []}
    shorts_layout(sc, 0.78, index=0, face=True)
    close = [s for s in sc["shots"] if s["label"] == "close"]
    assert close and close[0]["start"] <= 0.6 and close[0]["zoom"] >= 1.9
    plain = {"duration": 3.0, "characters": [{"ref": "a", "x": 0.6}], "props": [], "texts": []}
    shorts_layout(plain, 0.78, index=0)
    assert all(s["label"] != "close" for s in plain["shots"])


def test_a_close_shot_never_leaves_the_feet_on_the_screen_edge():
    """Judge 2026-12-13/14: "floating in mid-air in almost every frame". A 1.9x close at focus 0.494 with a push-in
    put the soles in the last tenth of the screen, with no floor under them."""
    from backend.storyboard import builder as B
    sc = {"characters": [{"ref": "a", "x": 0.4, "scale": 1.0, "visible": True}],
          "camera": {"move": "push_in", "intensity": 0.1},
          "shots": [{"start": 0, "zoom": 1.32, "focus_y": 0.48}, {"start": 2, "zoom": 1.9, "focus_y": 0.494, "label": "close"},
                    {"start": 3, "zoom": 2.0, "focus_y": 0.52, "label": "insert"}]}
    B.feet_clear(sc, 0.70)
    for sh in sc["shots"][:2]:
        z, f = sh["zoom"], sh["focus_y"]
        g_start, g_end = 0.5 + (0.70 - f) * z, 0.5 + (0.70 - f) * z * 1.1
        assert g_end <= B.FEET_SHOWN_MAX + 1e-3 or g_start >= B.FEET_CUT_MIN - 1e-3, sh
        assert 0.5 + (0.70 - B.FIGURE_H_Y - f) * z >= B.HEAD_TOP_MIN - 1e-3, sh   # the head stays in
    assert sc["shots"][2]["focus_y"] == 0.52   # a shot of a thing is left alone


def test_words_leave_the_head_alone_in_a_close_shot():
    from backend.storyboard import builder as B
    sc = {"duration": 4.0, "characters": [{"ref": "a", "x": 0.4, "scale": 1.0, "visible": True}], "camera": {"move": "push_in", "intensity": 0.1},
          "texts": [{"text": "2:00", "y": 0.3, "start": 0.2}, {"text": "later", "y": 0.3, "start": 2.5, "end": 3.0}],
          "shots": [{"start": 0, "zoom": 1.32, "focus_y": 0.48}, {"start": 1.96, "zoom": 1.9, "focus_y": 0.494, "label": "close"}]}
    B.feet_clear(sc, 0.70)
    assert [(t["text"], t["end"]) for t in sc["texts"]] == [("2:00", 1.66)]


def test_a_restart_carries_the_video_on_from_its_approved_script(agency, monkeypatch):
    """2026-12-14: every deploy that day failed the long video in production, 7 in a row. A video with an approved
    script is carried on (storyboard kept when approved); one without starts over; one cut off twice already stops."""
    db, _, strategist, runner = agency
    from agency.factory import Factory
    calls = []

    class Fake(Factory):
        def __init__(self, sb_ok):
            self.sb_ok = sb_ok

        def get(self, path, **kw):
            if path.endswith("/script"):
                return {"approved": None if "noscript" in path else {"id": "scr", "doc": {"segments": []}}}
            if path.endswith("/storyboard"):
                return {"latest": {"approved": self.sb_ok}}
            return {"episode": {"idea": {"title": "Tab Tornado", "score": 7}}}

        def drop_jobs(self, pid):
            calls.append(("drop", pid))
            return 0

        def _make(self, pid, fmt, log, sc, idea, storyboard=True, paint=True):
            calls.append(("make", pid, storyboard, idea))
            return {"project_id": pid}

    finished = []
    monkeypatch.setattr(runner, "_finish", lambda f, vid, niche, plan, fmt, out: finished.append((vid, out)) or out)
    niche = strategist.niches()[0]["id"]
    t = time.time()
    for vid, pid, n in (("v1", "prj_a", 1), ("v2", "prj_noscript", 1), ("v3", "prj_c", 3)):
        db.execute("INSERT INTO videos (id,niche,fmt,status,project_id,created_at,attempts) VALUES (?,?,?,?,?,?,?)",
                   (vid, niche, "long", "producing", pid, t, n))
    rows = {r["id"]: r for r in db.rows("SELECT * FROM videos")}
    assert runner.resume_cut(Fake(True), rows["v1"]) == {"project_id": "prj_a"}
    assert ("make", "prj_a", False, {"title": "Tab Tornado"}) in calls and finished[0][0] == "v1"
    assert db.rows("SELECT attempts FROM videos WHERE id='v1'")[0]["attempts"] == 2
    runner.resume_cut(Fake(False), rows["v2"])
    assert db.rows("SELECT status FROM videos WHERE id='v2'")[0]["status"] == "failed"
    runner.resume_cut(Fake(False), rows["v3"])
    assert db.rows("SELECT error FROM videos WHERE id='v3'")[0]["error"] == "interrupted (server restart)"
    assert not any(c[0] == "make" and c[1] in ("prj_noscript", "prj_c") for c in calls)
    # a deploy is not the video's fault: one cut off by a deploy is carried on whatever its count, and the count stays
    db.execute("INSERT INTO videos (id,niche,fmt,status,project_id,created_at,attempts) VALUES (?,?,?,?,?,?,?)",
               ("v4", niche, "short", "producing", "prj_d", t, 3))
    row = db.rows("SELECT * FROM videos WHERE id='v4'")[0]
    assert runner.resume_cut(Fake(True), row, by_deploy=True) == {"project_id": "prj_d"}
    assert db.rows("SELECT attempts FROM videos WHERE id='v4'")[0]["attempts"] == 3


def test_a_deploy_mark_is_read_once_and_only_when_fresh(agency, monkeypatch, tmp_path):
    db, _, _, runner = agency
    monkeypatch.setattr(runner, "DEPLOYED", tmp_path / "agency.deployed")
    assert not runner.cut_by_deploy()          # no mark: a crash
    runner.DEPLOYED.write_text("1")
    assert runner.cut_by_deploy()              # the swap just happened
    assert not runner.cut_by_deploy()          # read once: the next restart without a new mark is a crash
    db.kv_set("deploy_seen", 0)
    old = time.time() - runner.DEPLOY_CUT_S - 60
    __import__("os").utime(runner.DEPLOYED, (old, old))
    assert not runner.cut_by_deploy()          # an old mark says nothing about this restart


def test_looks_are_weighed_by_results_and_sent_to_the_studio(agency):
    db, _, strategist, _ = agency
    good = {"grade": "punchy", "captions": "cobalt", "camera": "handheld"}
    bad = {"grade": "moody", "captions": "poster", "camera": "steady"}
    for i, (look, sc) in enumerate([(good, 8.6), (good, 8.2), (bad, 5.0), (bad, 5.4), (good, 7.9)]):
        db.execute("INSERT INTO videos (id,niche,status,experiment,created_at) VALUES (?,?,?,?,?)",
                   (f"l{i}", "psych", "ready", json.dumps({"look": look, "judge": {"score": sc}}), time.time() + i))
    w = strategist.look_weights([])
    assert w["grade"]["punchy"] > 1.0 > w["grade"]["moody"]
    assert w["captions"]["cobalt"] > w["captions"]["poster"]
    sent = {}

    class F:
        def put(self, path, body):
            sent[path] = body
    lines = strategist._weigh_looks(F(), [])
    assert sent["/settings"]["look_weights"] == w and any("punchy" in x for x in lines)


def test_a_restart_does_not_paint_a_video_twice():
    """2026-12-14: a Short cut off while it waited for its voice was painted again after the restart, and waited
    another 20 minutes on Kaggle for nothing."""
    from agency.factory import Factory
    f = Factory()
    jobs = [{"kind": "paint_scenes", "created_at": "2026-12-14T19:25:00"}]
    answers = {"/projects/p/script": {"approved": {"doc": {}}}, "/projects/p": {"episode": {"idea": {"title": "t"}}},
               "/projects/p/storyboard": {"latest": {"approved": True, "created_at": "2026-12-14T19:00:00"}}}
    f.get = lambda path, **kw: jobs if path == "/jobs" else answers[path]
    seen = {}
    f._make = lambda pid, fmt, log, sc, idea, storyboard=True, paint=True: seen.update(paint=paint, storyboard=storyboard)
    logs = []
    f.resume("p", "short", logs.append)
    assert seen == {"paint": False, "storyboard": False} and "from the voice" in logs[0]
    jobs[0]["created_at"] = "2026-12-14T18:00:00"     # painted for an older storyboard: paint this one
    f.resume("p", "short", logs.append)
    assert seen["paint"] is True


def test_a_video_with_no_voice_to_be_had_is_kept_and_carried_on_later(agency, monkeypatch):
    """2026-12-14: with Orpheus spent and Kaggle starting no run, a painted Short failed after its voice wait and all of
    its work went with it. Now it waits for a voice, and is carried on (no attempt used) once one is free."""
    db, _, strategist, runner = agency
    from agency.factory import VoiceWait, voice_busy
    assert voice_busy("Chatterbox could not voice it (Kaggle had no free GPU for 90 minutes); no Kokoro")
    assert not voice_busy("Chatterbox could not voice it (the Kaggle voice run failed: CUDA error)")
    niche = strategist.niches()[0]
    monkeypatch.setattr(strategist, "plan_for", lambda n, fmt: {"form": "f", "setting": "s", "length": "45s"})

    class F:
        def produce(self, *a, **k):
            k["on_project"]("prj_w")
            raise VoiceWait("no voice to be had now (Kaggle had no free GPU for 90 minutes)")
    assert runner.produce_one(F()) is None
    row = db.rows("SELECT * FROM videos")[0]
    assert row["status"] == "waiting_voice" and row["project_id"] == "prj_w"
    resumed = []
    monkeypatch.setattr(runner, "resume_cut", lambda f, r, by_deploy=False: resumed.append((r["id"], by_deploy)))
    monkeypatch.setattr(runner, "voice_open", lambda f, fmt: False)
    assert runner.unpark(F()) is False and not resumed
    monkeypatch.setattr(runner, "voice_open", lambda f, fmt: True)
    assert runner.unpark(F()) is True and resumed == [(row["id"], True)]
    # one that keeps finding no voice is let go
    for _ in range(runner.PARK_TRIES):
        runner.park(row["id"], "still busy")
    assert db.rows("SELECT status FROM videos")[0]["status"] == "failed"
