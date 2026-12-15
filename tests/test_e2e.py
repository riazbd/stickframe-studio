"""End-to-end through the HTTP API with the real job queue (no network; synthetic test narration).

The fast test covers the workflow up to the studio and project export/import. The `slow` tests
render real B1 and B4 videos and check them with ffprobe; they take minutes on a slow CPU.
"""
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.core.paths import from_root
from backend.rendering import encoder

H = {"X-StickFrame": "1"}
from tests.scripts import SCRIPTS


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(start_workers=True)) as c:
        yield c


def ok(r):
    assert r.status_code < 400, f"{r.request.method} {r.request.url} -> {r.status_code} {r.text[:500]}"
    return r.json() if "json" in r.headers.get("content-type", "") else r


def wait(c, jid, limit=1800):
    t0 = time.time()
    while time.time() - t0 < limit:
        j = ok(c.get(f"/api/jobs/{jid}"))
        if j["state"] in ("COMPLETED", "FAILED", "CANCELLED"):
            return j
        time.sleep(0.5)
    raise AssertionError(f"job {jid} did not finish in {limit}s")


def make_project(c, style, topic):
    doc = SCRIPTS[topic]
    pid = ok(c.post("/api/projects", json={"name": f"E2E {style}", "format": "short", "style_id": style,
                                            "settings": {"topic": "why phones get warm"}}, headers=H))["id"]
    ok(c.post(f"/api/projects/{pid}/ideas/choose", json={"title": doc["title"], "premise": "Heat is work being done"}, headers=H))
    sc = ok(c.post(f"/api/projects/{pid}/script", json={"doc": doc}, headers=H))
    ok(c.post(f"/api/projects/{pid}/script/{sc['id']}/approve", headers=H))
    # the software has no offline storyboard; a test storyboard is saved the way the AI one is
    from backend.story import workflow
    from tests.rule_storyboard import build_rule_based
    workflow.save_storyboard(pid, build_rule_based(doc, style, "short")["storyboard"], "test", finish_rules=True,
                             opening=(doc["hook"][:80], ""))
    sb = ok(c.get(f"/api/projects/{pid}/storyboard"))["latest"]
    ok(c.post(f"/api/projects/{pid}/storyboard/{sb['id']}/approve", headers=H))
    for s in ok(c.get(f"/api/projects/{pid}/segments")):
        ok(c.post(f"/api/projects/{pid}/segments/{s['id']}/placeholder", headers=H))
    return pid, sb


@pytest.mark.parametrize("style", ["B1", "B4"])
def test_workflow_to_studio_and_portability(client, style):
    c = client
    pid, sb = make_project(c, style, {"B1": "phone", "B4": "bread"}[style])
    tl = ok(c.get(f"/api/projects/{pid}/timeline"))
    assert tl["timeline"]["duration"] > 15 and tl["captions"]
    key = sb["storyboard"]["scenes"][0]["scene_id"]
    assert ok(c.get(f"/api/projects/{pid}/studio/frame", params={"scene_id": key, "t": 1.0, "w": 360})).content[:2] == b"\xff\xd8"
    st = ok(c.get(f"/api/projects/{pid}/studio/scene", params={"scene_id": key}))
    scene = st["scene"]
    scene["animation_events"] = scene.get("animation_events", []) + [
        {"action": "transform", "target": scene["characters"][0]["ref"], "start": 0.0, "end": 1.0, "params": {"x": 0.6}}]
    r = c.post(f"/api/projects/{pid}/studio/frame", json={"scene": scene, "t": 0.5, "w": 360}, headers=H)
    assert r.status_code == 200 and r.content[:2] == b"\xff\xd8"
    # a scene from an engine the project does not use is refused (the retired labels all mean the cartoon engine)
    bad = dict(scene, visual_style="A7")
    assert c.post(f"/api/projects/{pid}/studio/frame", json={"scene": bad, "t": 0.5, "w": 360}, headers=H).status_code == 400
    foreign = json.loads(json.dumps(scene))
    foreign["characters"][0]["character_id"] = "zorblax_the_unknown"
    assert c.post(f"/api/projects/{pid}/studio/frame", json={"scene": foreign, "t": 0.5, "w": 360}, headers=H).status_code == 400
    assert c.put(f"/api/projects/{pid}/storyboard/scenes/{key}", json=foreign, headers=H).status_code == 400
    ex = ok(c.post(f"/api/projects/{pid}/export", headers=H))
    data = c.get("/api/files", params={"path": ex["path"]}).content
    im = ok(c.post("/api/projects/import", files={"file": ("p.zip", data, "application/zip")}, headers=H))
    summ = ok(c.get(f"/api/projects/{im['project']['id']}"))["summary"]
    assert summ["segments"]["total"] == 6 and summ["segments"]["with_audio"] == 6 and summ["storyboard"]


def test_final_render_requires_audio(client):
    c = client
    pid = ok(c.post("/api/projects", json={"name": "No audio", "format": "short", "style_id": "B1"}, headers=H))["id"]
    sc = ok(c.post(f"/api/projects/{pid}/script", json={"doc": SCRIPTS["yawn"]}, headers=H))
    ok(c.post(f"/api/projects/{pid}/script/{sc['id']}/approve", headers=H))
    assert c.post(f"/api/projects/{pid}/render", json={"mode": "final"}, headers=H).status_code >= 400


@pytest.mark.slow
@pytest.mark.parametrize("style", ["B1", "B4"])
def test_final_render_and_ffprobe(client, style):
    from backend.database.repo import set_setting
    set_setting("video_engine", "puppet")   # this test covers the retired puppet renderer, kept as evidence
    c = client
    pid, _ = make_project(c, style, {"B1": "ice", "B4": "sky"}[style])
    j = wait(c, ok(c.post(f"/api/projects/{pid}/render", json={"mode": "final"}, headers=H))["id"])
    assert j["state"] == "COMPLETED", j.get("error")
    out = next(o for o in ok(c.get(f"/api/projects/{pid}/outputs")) if o["kind"] == "final")
    video = from_root(out["path"])
    probe = json.loads(encoder.run([encoder.ffprobe(), "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video)]).stdout)
    v = next(s for s in probe["streams"] if s["codec_type"] == "video")
    a = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    assert (v["width"], v["height"]) == (1080, 1920)
    assert v["codec_name"] == "h264" and v["pix_fmt"] == "yuv420p" and v["r_frame_rate"] == "30/1"
    assert a["codec_name"] == "aac" and int(a["sample_rate"]) == 48000
    assert abs(float(probe["format"]["duration"]) - j["result"]["duration"]) < 0.2
    assert j["result"]["flags"]["synthetic_narration"] and j["result"]["flags"]["not_for_publishing"]
    assert from_root(out["meta"]["srt"]).read_text(encoding="utf-8").startswith("1\n")
    # synthetic narration can never be approved for publishing
    crit = ok(c.get(f"/api/projects/{pid}/review"))["criteria"]
    r = c.post(f"/api/projects/{pid}/review", json={"output_id": out["id"], "result": "approved", "reviewer": "test",
                                                    "criteria": {x["id"]: "pass" for x in crit},
                                                    "viewing": {"watched_full": True, "normal_speed": True, "phone_size": True}}, headers=H)
    assert r.status_code == 400
    assert c.post(f"/api/projects/{pid}/publish/export", headers=H).status_code == 409
    # a second render reuses every scene from the checkpoints
    j2 = wait(c, ok(c.post(f"/api/projects/{pid}/render", json={"mode": "final"}, headers=H))["id"])
    assert j2["state"] == "COMPLETED"
    stats = json.loads((Path(from_root(j2["result"]["video"])).parent / "render_final.json").read_text(encoding="utf-8"))["scenes"]
    assert stats and all(s["reused"] for s in stats)


