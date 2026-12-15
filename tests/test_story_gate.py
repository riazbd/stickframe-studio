"""2026-12-12: a muddled ghost story with a floating figure passed at 5/10 and was scheduled. The owner was ashamed of it."""
from agency import judge, story_check

VENT = {"segments": [{"text": "Three a.m., you lean to the vent and whisper."},
                     {"text": "Your breath rides invisible ripples into darkness."},
                     {"text": "The vent's metal amplifies frequencies below 200 hertz, turning whispers into roars."}]}


def test_a_muddled_script_fails_the_story_check_and_the_next_draft_hears_why():
    def ask(prompt, max_tokens):
        assert "invisible ripples" in prompt and "plain spoken words" in prompt
        return {"sense": 4, "plain": 3, "one_story": 3, "payoff": 4, "hook": 7, "believable": 3,
                "problems": ["physics lecture in a ghost story"], "fixes": ["cut the hertz line"]}
    v = story_check.review(ask, VENT, "survival rules", "short")
    assert v["verdict"] == "fail"
    notes = story_check.notes_for_rewrite("keep it spooky", v)
    assert notes.startswith("keep it spooky") and "physics lecture" in notes and "plain spoken words" in notes


def test_a_clear_script_passes_and_a_silent_model_is_not_a_pass():
    v = story_check.review(lambda p, m: {k: 8 for k in story_check.KEYS}, VENT, "t")
    assert v["verdict"] == "pass" and v["score"] == 8
    def boom(p, m):
        raise RuntimeError("no free model")
    assert story_check.review(boom, VENT, "t")["verdict"] == "unchecked"
    assert story_check.review(lambda p, m: {k: 6.5 for k in story_check.KEYS}, VENT, "t")["verdict"] == "fail"
    assert story_check.review(lambda p, m: {**{k: 9 for k in story_check.KEYS}, "plain": 5}, VENT, "t")["verdict"] == "fail"


def test_the_visual_judge_fails_a_floating_figure_even_when_the_rest_is_fine():
    good = {k: 8 for k in judge.KEYS}
    assert judge._score(good, "m")["verdict"] == "pass"
    assert judge._score({**good, "grounded": 3}, "m")["verdict"] == "fail"
    assert judge._score({**good, "story": 5}, "m")["verdict"] == "fail"
    # the vent video's own scores (hook 5, match 6, variety 6, clarity 4, overall 5) no longer pass
    assert judge._score({"hook": 5, "match": 6, "variety": 6, "clarity": 4, "overall": 5}, "m")["verdict"] == "fail"


def test_rewrite_notes_keep_the_channel_brief_and_only_the_latest_rejection():
    brief = "CHANNEL BRIEF: money explained with one everyday story. " + "x" * 3000
    v1 = {"problems": ["first problem"], "fixes": ["first fix"]}
    v2 = {"problems": ["second problem"], "fixes": ["second fix"]}
    n = story_check.notes_for_rewrite(story_check.notes_for_rewrite(brief, v1), v2)
    assert n.startswith("CHANNEL BRIEF") and "second problem" in n and "first problem" not in n
    assert len(n) <= story_check.NOTES_MAX


def test_the_plans_place_gives_way_to_the_chosen_ideas_place():
    from agency.factory import settle_place
    notes = "RULES\nMAIN SETTING: a library (use it unless the idea truly needs another place; other scenes can move).\nSERIES: x"
    out = settle_place(notes, {"title": "The Sunk Cost Movie Ticket"})
    assert "a library" not in out and "Sunk Cost Movie Ticket" in out and out.startswith("RULES") and out.endswith("SERIES: x")
    assert settle_place("no setting here", {"title": "t"}) == "no setting here"


def test_a_new_idea_does_not_repeat_the_last_videos_thing():
    from agency.factory import pick_fresh
    cands = [{"title": "The Shrinking Swing Set"}, {"title": "The Gym Card You Never Use"}]
    recent = ["The Sunk Cost Trap: 40 Hours Lost", "The Sunk Cost Swing Set"]
    assert pick_fresh(cands, recent)["title"] == "The Gym Card You Never Use"
    assert pick_fresh(cands[:1], recent)["title"] == "The Shrinking Swing Set"  # nothing else: the best one
    assert pick_fresh(cands, [])["title"] == "The Shrinking Swing Set"


def test_recent_titles_include_the_chosen_idea(monkeypatch):
    from agency import strategist
    monkeypatch.setattr(strategist.db, "rows", lambda sql, args=(): [
        {"title": "The Sunk Cost Trap: 40 Hours Lost", "idea": '{"title": "The Sunk Cost Swing Set"}'},
        {"title": None, "idea": None}])
    assert strategist.recent_titles("n1") == ["The Sunk Cost Trap: 40 Hours Lost", "The Sunk Cost Swing Set"]


def test_next_idea_skips_tried_ideas():
    from agency.factory import next_idea
    cands = [{"title": "The Echoed Promise"}, {"title": "The Laundry Pile Summit"}, {"title": "The Phone in the Fridge"}]
    assert next_idea(cands, [{"title": "The Echoed Promise"}], [])["title"] == "The Laundry Pile Summit"
    assert next_idea(cands, cands, []) is None
