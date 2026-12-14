"""JSON repair, script checks, storyboard schema and style isolation (no network)."""
from backend.styles.registry import get_style
import pytest

from backend.content.jsonfix import JSONRepairError, extract_json
from backend.content.script_model import ScriptDoc, check_script
from backend.storyboard.builder import sanitize, validate
from tests.rule_storyboard import build_rule_based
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
                        "background": {"template": "volcano_lair"}, "characters": [{"ref": "a", "character_id": "rowan"}],
                        "props": [{"ref": "p", "prop_id": "lightsaber"}], "animation_events": [{"action": "hack_mainframe", "target": "a"}]}]}
    clean, notes = sanitize(data, "B1", "short")
    sc = clean["scenes"][0]
    assert sc["background"]["template"] != "volcano_lair"
    assert all(c["character_id"] in get_style("B1").characters() for c in sc["characters"])
    assert not sc["props"] and not sc["animation_events"]
    assert notes


def test_scene_schema_rejects_bad_ids():
    with pytest.raises(Exception):
        SceneSpec.model_validate({"scene_id": "../etc", "sequence": 1, "duration": 3, "visual_style": "B1"})


def test_long_script_is_grown_when_the_model_writes_short(monkeypatch):
    """Free models wrote 200-470 words for a 650+ word long script, four tries running. The draft is grown by adding
    lines between the existing ones, which stay word for word."""
    import copy
    import types
    from backend.content import engine
    calls = []

    def fake(prompt, kind, max_tokens, validate=None, use_cache=False):
        if kind.startswith("script:"):  # the chapter writer fails here, so the one-ask draft and its growth run
            raise engine.GenerationFailed("no outline")
        calls.append(prompt)
        if not prompt.startswith("This narration script"):
            d = copy.deepcopy(DOC)
        else:
            src = engine.json.loads(prompt[prompt.index("{"):])
            d = {**src, "segments": []}
            for seg in src["segments"]:
                d["segments"].append(seg)
                d["segments"].append({"id": seg["id"] + "b", "beat": "build",
                                      "text": "Here is a worked example with real numbers so the idea sticks for good."})
        return validate(d), types.SimpleNamespace(source="ai:test", attempts=[1])

    monkeypatch.setattr(engine, "_ask_json", fake)
    out = engine.generate_script("B1", "long", {"title": "Warm phones"}, {"min_s": 120, "max_s": 150}, [])
    segs = out["doc"]["segments"]
    assert len(calls) == 3  # first draft + two growth passes
    assert [s["id"] for s in segs] == [f"seg_{k:03d}" for k in range(1, len(segs) + 1)]
    assert [s["text"] for s in segs if "worked example" not in s["text"]] == [s["text"] for s in DOC["segments"]]
    assert sum(len(s["text"].split()) for s in segs) > 3 * sum(len(s["text"].split()) for s in DOC["segments"])
    short = engine.generate_script("B1", "short", {"title": "Warm phones"}, {"min_s": 30, "max_s": 50}, [])
    assert len(calls) == 4 and len(short["doc"]["segments"]) == 6


def test_long_script_is_written_chapter_by_chapter(monkeypatch):
    """A long video reaches its length: an outline, then one chapter per call, each seeing the lines before it."""
    import types
    from backend.content import engine
    seen = []

    def fake(prompt, kind, max_tokens, validate=None, use_cache=False):
        seen.append((kind, prompt))
        if kind == "script:outline":
            n = int(prompt.split("exactly ")[1].split()[0])
            d = {"title": "The leaky bucket", "hook": "Your money leaks before you even touch it.",
                 "chapters": [{"title": f"Part {i}", "point": f"point {i}", "example": f"Maya at the shop {i}"} for i in range(n)]}
        else:
            k = len(seen)
            if k == 4:   # one chapter comes back far too short: asked again
                d = {"segments": [{"text": "Too short."}]}
            else:
                tag = lambda n: "".join(chr(97 + int(c)) for c in str(n)) + "qx"  # a word of its own per line
                d = {"segments": [{"beat": "build", "text": f"Line {k}.{j} where you watch Maya count {tag(k)} {tag(j)} "
                                   f"{tag(k * 100 + j)} {tag(k * 1000 + j)} coins twice over."}
                                  for j in range(16)]}
        try:
            return validate(d), types.SimpleNamespace(source="ai:test", attempts=[1])
        except ValueError as e:
            raise engine.GenerationFailed(str(e), [1])

    monkeypatch.setattr(engine, "_ask_json", fake)
    out = engine.generate_script("CARTOON", "long", {"title": "Leaky bucket"}, {"min_s": 600, "max_s": 760, "notes": "x"}, [])
    doc = out["doc"]
    words = sum(len(s["text"].split()) for s in doc["segments"])
    chapters = [p for k, p in seen if k == "script:chapter"]
    assert seen[0][0] == "script:outline" and len(chapters) >= 8
    assert words >= 1300                      # about 10 minutes of narration, not the 200-600 words of one ask
    assert len(doc["segments"]) > 120         # past the old 120-segment ceiling
    assert [s["id"] for s in doc["segments"]][:3] == ["seg_001", "seg_002", "seg_003"]
    assert doc["segments"][0]["beat"] == "hook"
    assert "Your money leaks" in chapters[0] and "The lines just before" in chapters[-1]
    assert "ONLY chapter 1 of" in chapters[0] and "call to action" in chapters[-1]
