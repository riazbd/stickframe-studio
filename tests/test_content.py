"""JSON repair, script checks, storyboard schema and style isolation (no network)."""
import pytest

from backend.content.jsonfix import JSONRepairError, extract_json
from backend.content.script_model import ScriptDoc, check_script
from backend.storyboard.builder import build_rule_based, sanitize, validate
from backend.storyboard.schema import SceneSpec

DOC = {"title": "Why your phone gets warm", "hook": "Your phone is warm right now. Here is why.", "segments": [
    {"id": "seg_001", "beat": "hook", "text": "Your phone is warm right now, and it is not broken."},
    {"id": "seg_002", "beat": "setup", "text": "Every app you open makes the chip do millions of tiny jobs each second."},
    {"id": "seg_003", "beat": "build", "text": "Each job moves electric charge, and moving charge always leaves a little heat behind."},
    {"id": "seg_004", "beat": "turn", "text": "Charging adds more heat, because the battery is storing energy at the same time."},
    {"id": "seg_005", "beat": "payoff", "text": "So a warm phone is a busy phone. Give it a break and some air, and it cools down."},
    {"id": "seg_006", "beat": "cta", "text": "Follow for more small mysteries explained."}]}


def test_extract_json_repairs_common_damage():
    assert extract_json('```json\n{"a": 1,}\n```', "object") == {"a": 1}
    assert extract_json('Sure! {"a": [1, 2]} hope this helps', "object") == {"a": [1, 2]}
    with pytest.raises(JSONRepairError):
        extract_json("no json here at all", "object")


def test_script_checks_pass_for_good_script():
    res = check_script(ScriptDoc.model_validate(DOC), "short", 20, 60, [])
    assert res["passed"], [i for i in res["items"] if not i["passed"]]


def test_script_originality_against_previous():
    doc = ScriptDoc.model_validate(DOC)
    prev = [" ".join(s["text"] for s in DOC["segments"])]
    res = check_script(doc, "short", 20, 60, prev)
    assert not next(i for i in res["items"] if i["id"] == "originality")["passed"]


@pytest.mark.parametrize("style", ["B1", "B4"])
def test_rule_storyboard_is_valid(style):
    res = build_rule_based(DOC, style, "short")
    sb = validate(res["storyboard"])
    assert len(sb.scenes) == 6 and all(sc.visual_style == style for sc in sb.scenes)


def test_sanitize_drops_unknown_vocabulary():
    data = {"scenes": [{"scene_id": "scene_001", "sequence": 1, "duration": 3, "visual_style": "B1",
                        "background": {"template": "volcano_lair"}, "characters": [{"ref": "a", "character_id": "b4_rowan"}],
                        "props": [{"ref": "p", "prop_id": "lightsaber"}], "animation_events": [{"action": "hack_mainframe", "target": "a"}]}]}
    clean, notes = sanitize(data, "B1", "short")
    sc = clean["scenes"][0]
    assert sc["background"]["template"] != "volcano_lair"
    assert all(c["character_id"].startswith("b1_") for c in sc["characters"])
    assert not sc["props"] and not sc["animation_events"]
    assert notes


def test_scene_schema_rejects_bad_ids():
    with pytest.raises(Exception):
        SceneSpec.model_validate({"scene_id": "../etc", "sequence": 1, "duration": 3, "visual_style": "B1"})
