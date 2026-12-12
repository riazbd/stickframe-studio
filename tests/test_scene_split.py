"""A Shorts scene the model loads with many narration lines is cut in two, so one staging isn't held for 10+ s."""
import copy

from backend.storyboard.builder import build_rule_based, finish

HORO = {
    "title": "Horoscopes", "hook": "That horoscope nailed you", "segments": [
        {"id": "seg_001", "text": "That horoscope nailed your week, but it was written for everyone."},
        {"id": "seg_002", "text": "A student reads it and remembers a failed exam."},
        {"id": "seg_003", "text": "A retiree reads the same words and pictures a leaky roof in winter."},
        {"id": "seg_004", "text": "Each reader fills the vague line with their own life and feels it was just for them."},
        {"id": "seg_005", "text": "Psychologists call it the Barnum effect, and it works on nearly everyone."},
        {"id": "seg_006", "text": "So next time a prediction fits perfectly, ask who else it would fit."},
        {"id": "seg_007", "text": "Follow for more mind tricks."},
    ]}


def _merged():
    sb = build_rule_based(HORO, "B1", "short")["storyboard"]
    keep = sb["scenes"][:3]
    rest = [i for sc in sb["scenes"][3:] for i in sc["narration_segment_ids"]]
    keep[-1]["narration_segment_ids"] = keep[-1]["narration_segment_ids"] + rest
    keep[-1]["duration"] = 16.0
    sb["scenes"] = keep
    return sb


def test_a_scene_with_many_lines_is_split():
    sb = _merged()
    narr = {s["id"]: s["text"] for s in HORO["segments"]}
    out = finish(sb, "B1", "short", "", "", narration=narr)["storyboard"]
    ids = [i for sc in out["scenes"] for i in sc["narration_segment_ids"]]
    assert ids == [s["id"] for s in HORO["segments"]]  # every line once, in order
    assert all(len(sc["narration_segment_ids"]) <= 3 for sc in out["scenes"])
    assert [sc["scene_id"] for sc in out["scenes"]] == [f"scene_{i:03d}" for i in range(1, len(out["scenes"]) + 1)]
    a, b = out["scenes"][-2], out["scenes"][-1]
    sig = lambda sc: (sc["shots"] and sc["shots"][-1].get("label"), [e["action"] for e in sc["animation_events"]],
                      [t["text"] for t in sc["texts"]])
    assert sig(a) != sig(b)  # the halves are staged differently


def test_short_scenes_are_left_alone():
    sb = build_rule_based(HORO, "B1", "short")["storyboard"]
    narr = {s["id"]: s["text"] for s in HORO["segments"]}
    out = finish(copy.deepcopy(sb), "B1", "short", "", "", narration=narr)["storyboard"]
    assert len(out["scenes"]) == len(sb["scenes"])
