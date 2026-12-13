"""Scene painter: prompt kit, place planning, the money guard, Modal -> Cloudflare -> hand-built fallback, and the
compositor using a painting. Modal and Cloudflare are replaced with fakes; nothing leaves the machine."""
from tests.rule_storyboard import build_rule_based
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.api.app import create_app
from backend.database.repo import set_setting
from backend.painting import budget, cloudflare_painter, modal_client, service
from backend.styles.registry import get_style
from tests.scripts import SCRIPTS

H = {"X-StickFrame": "1"}


def _png(color, size=(64, 112)):
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, "PNG")
    return b.getvalue()


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(start_workers=False)) as c:
        yield c


@pytest.fixture(scope="module")
def project(client):
    from tests.rule_storyboard import build_rule_based
    from backend.story import workflow
    doc = SCRIPTS["ice"]
    pid = client.post("/api/projects", json={"name": "Paint test", "format": "short", "style_id": "B4", "settings": {}},
                      headers=H).json()["id"]
    sc = workflow.save_script(pid, doc, "test", approve=True)
    sb = build_rule_based(sc["doc"], "B4", "short")["storyboard"]
    workflow.save_storyboard(pid, sb, "test")
    return pid


@pytest.fixture(autouse=True)
def reset_budget():
    set_setting("painter_ledger", {})
    set_setting("painter", {"enabled": True, "order": ["modal", "cloudflare"], "modal_cap_usd_month": 12.0,
                            "workspace_ceiling_usd": 28.0, "cloudflare_images_per_day": 20,
                            "rev": budget.SETTINGS_REV})
    yield


def test_kit_prompt_is_scenery_only():
    kit = get_style("B4").paint_kit()
    p = kit.prompt("hallway", "grandmother's hallway", "night", "tense", portrait=True)
    assert kit.style_lock in p and "grandmother's hallway" in p and "deserted" in p and "vertical" in p
    # models without a negative prompt draw whatever is named, even after "no": never name people at all
    import re
    p2 = kit.prompt("store", "a crowded store full of shoppers and a cashier", "day", "tense", portrait=True,
                    features=["a stranger", "a clock"])
    assert not re.search(r"\b(people|persons?|characters?|figures?|crowded|shoppers?|strangers?|adult)\b", p + p2, re.I)
    assert "a clock" in p2
    assert get_style("B1").paint_kit() is not None  # B1 story scenes get painted daytime places


def test_budget_guard():
    assert budget.estimate_usd(8) < 0.2
    budget.check(0.1, 1.0)
    with pytest.raises(budget.BudgetRefused):
        budget.check(0.1, None)          # billing unreadable -> no Modal
    with pytest.raises(budget.BudgetRefused):
        budget.check(0.5, 27.8)          # workspace near the free credit
    budget.record_spend(11.95)
    with pytest.raises(budget.BudgetRefused):
        budget.check(0.1, 1.0)           # StickFrame's own monthly cap


def test_modal_then_cloudflare_then_handbuilt(project, monkeypatch):
    from backend.story import workflow
    pid = project
    scenes = workflow.latest_storyboard(pid)["storyboard"]["scenes"]
    places = service.plan(pid, scenes, "B4")
    assert places and all(p["painting"] is None for p in places)

    calls = {"modal": 0, "cf": 0}
    monkeypatch.setattr(modal_client, "configured", lambda: True)
    monkeypatch.setattr(modal_client, "client", lambda: object())
    monkeypatch.setattr(modal_client, "workspace_metered_usd", lambda cl=None: 2.0)

    used = []

    def fake_modal(jobs, cl=None, model="qwen"):
        used.append(model)
        calls["modal"] += 1
        assert all("deserted" in j["prompt"] and j["width"] == 1152 and j["height"] == 2048 for j in jobs)
        # one batch: main views first, then the other viewpoints asked in words alone (no reference picture)
        views = [j for j in jobs if "Viewpoint:" in j["prompt"]]
        assert all(not j["refs"] for j in views)
        assert jobs[:len(jobs) - len(views)] == [j for j in jobs if "Viewpoint:" not in j["prompt"]]
        return {"images": [{"png": _png((10, 120, 200)), "seconds": 1.5}] * len(jobs), "wall_s": 60.0, "load_s": 40.0,
                "gpu": "L40S", "model": "fake"}
    monkeypatch.setattr(modal_client, "paint", fake_modal)
    res = service.paint_project(pid, scenes, "B4", "short")
    assert any(p["view"] for p in places)  # views are on by default
    assert calls["modal"] == 1 and len(res["painted"]) == len(places) and not res["unpainted"]
    assert used[0] == "h3"  # best model first while its monthly share lasts
    assert 0 < budget.spent_this_month() < 0.1

    # every place painted: nothing to do unless forced
    assert service.paint_project(pid, scenes, "B4", "short")["painted"] == []

    # Modal refused by budget -> Cloudflare paints, one per job
    budget.record_spend(50)
    monkeypatch.setattr(cloudflare_painter, "configured", lambda: True)

    def fake_cf(prompt, seed, timeout=120.0):
        calls["cf"] += 1
        return Image.new("RGB", (1024, 1024), (200, 40, 40)), 249.6
    monkeypatch.setattr(cloudflare_painter, "paint", fake_cf)
    key = places[0]["key"]
    res = service.paint_project(pid, scenes, "B4", "short", keys=[key], force=True)
    assert calls["cf"] == 1 and res["painted"][0]["painter"] == "cloudflare"
    assert any("limit" in n for n in res["notes"])
    assert service.active_map(pid)[key]["painter"] == "cloudflare"  # the new version replaced the old one

    # attach -> the compositor draws the painting instead of the hand-built background
    att = service.attach(pid, scenes, "B4")
    sc = next(s for s in att if service.place_key(s["background"]) == key)
    assert sc["background"]["painting"]["id"] == service.active_map(pid)[key]["id"]
    from backend.rendering.compositor import SceneRenderer
    comp = SceneRenderer(sc, get_style("B4"), "short", out_w=270, preview=True)
    bg = comp.background()
    r, g, b = bg.resize((1, 1)).getpixel((0, 0))
    assert r > 150 and g < 90  # the red Cloudflare painting

    # opting a scene out keeps the hand-built background
    sc2 = dict(sc, background={**sc["background"], "paint": False})
    assert "painting" not in service.attach(pid, [sc2], "B4")[0]["background"]


def test_api_status_never_returns_secrets(client):
    r = client.get("/api/painter/status").json()
    assert r["modal"]["configured"] is False and r["modal"]["credentials"] == "none"
    assert "token" not in str(r).lower().replace("credentials", "")
    bad = client.put("/api/settings", json={"painter": {"modal_cap_usd_month": 50}}, headers=H)
    assert bad.status_code == 400


def test_static_set_pieces_hide_and_reach_the_prompt():
    from backend.painting import scene_fit
    sc = {"props": [{"ref": "p1", "prop_id": "lamp"}, {"ref": "p2", "prop_id": "door"}, {"ref": "p3", "prop_id": "flashlight"}],
          "animation_events": [{"action": "prop_state", "target": "p2", "params": {"open": 1}}]}
    assert scene_fit.hidden_prop_refs(sc) == {"p1"}          # the door opens, the flashlight is handled: both stay drawn
    assert scene_fit.set_piece_words([sc]) == ["a floor lamp"]
    # a shake, a glance or a label pinned to a window doesn't need a drawn window over the painted one
    shaken = {"props": [{"ref": "w", "prop_id": "window"}],
              "animation_events": [{"action": "prop_shake", "target": "w"}, {"action": "look", "target": "lead", "params": {"at": "w"}}]}
    assert scene_fit.hidden_prop_refs(shaken) == {"w"}
    prompt = service.kit_for("B4").prompt("hallway", "", "night", "neutral", True, features=["a floor lamp"])
    assert "a floor lamp" in prompt and "eye level" in prompt


def test_painted_lamps_are_found_and_dimmed():
    import numpy as np
    from backend.painting import scene_fit
    img = np.full((400, 225, 3), 40, np.uint8)
    img[60:72, 150:162] = (255, 220, 150)                    # one warm lamp, upper right
    pr = scene_fit.find(img)
    assert pr.anchors, "the lamp should be found"
    a = pr.anchors[0]
    assert abs(a.x - 156 / 225) < 0.05 and abs(a.y - 66 / 400) < 0.05
    assert pr.dark[66, 156].sum() < img[66, 156].sum() * 0.5  # lamp goes dark in the dimmed copy
    assert abs(int(pr.dark[350, 20].sum()) - int(img[350, 20].sum())) <= 3   # far wall untouched
    flat = np.full((400, 225, 3), 200, np.uint8)             # a bright day sky is not a lamp
    assert scene_fit.find(flat).anchors == []


def test_painting_references_cannot_come_from_scene_data(project, tmp_path):
    from backend.storyboard.builder import sanitize
    evil = {"template": "hallway", "time_of_day": "night", "painting": {"id": "x", "path": "projects/other/assets/secret.png"},
            "location": "Maya's <b>room</b>\n{{inject}}" + "x" * 200}
    clean, _ = sanitize({"scenes": [{"background": dict(evil)}]}, "B4", "short")
    bg = clean["scenes"][0]["background"]
    assert "painting" not in bg and "<" not in bg["location"] and "{" not in bg["location"] and len(bg["location"]) <= 60
    # a style without a kit (B1) drops any painting reference; the loader refuses anything outside paintings/
    assert "painting" not in service.attach(project, [{"scene_id": "s", "background": dict(evil)}], "B1")[0]["background"]
    assert service.load_for_render({"path": "projects/other/assets/secret.png"}, 64, 64) is None
    assert service.load_for_render({"path": "../../etc/passwd"}, 64, 64) is None


def test_rule_builder_keeps_one_place_until_the_story_moves():
    from tests.rule_storyboard import build_rule_based
    lines = ["The hallway light flickered twice before going dark.", "You remember locking the front door earlier.",
             "Slow footsteps stop on the other side of your bedroom door.", "Do not move and do not answer."]
    sb = build_rule_based({"segments": [{"id": f"s{i}", "text": t} for i, t in enumerate(lines)]}, "B4", "short")["storyboard"]
    assert [s["background"]["template"] for s in sb["scenes"]] == ["hallway", "hallway", "bedroom", "bedroom"]


def test_painted_lamp_follows_the_scene_light(project):
    from backend.rendering.compositor import SceneRenderer
    img = Image.new("RGB", (576, 1024), (45, 55, 70))
    img.paste((255, 215, 140), (400, 200, 424, 222))                 # painted lamp, upper right
    g = {"key": "lamptest@night", "template": "hallway", "location": "lamptest", "time_of_day": "night", "mood": "neutral"}
    saved = service._save(project, "B4", g, img, "modal", {})
    sc = {"scene_id": "scene_lamp", "sequence": 1, "duration": 3.0, "visual_style": "B4", "narration_segment_ids": [],
          "background": {"template": "hallway", "location": "lamptest", "time_of_day": "night",
                         "painting": {"id": saved["id"], "path": saved["path"]}},
          "characters": [], "props": [{"ref": "p1", "prop_id": "lamp", "x": 0.3}],
          "lights": [{"ref": "key", "kind": "point", "x": 0.2, "y": 0.25, "radius": 0.35, "intensity": 1.0}],
          "animation_events": [{"id": "e1", "action": "light_off", "target": "key", "start": 1.0, "duration": 0.1, "params": {}}],
          "camera": {"move": "static"}, "transition": {"type": "cut"}}
    r = SceneRenderer(sc, get_style("B4"), "short", out_w=288, preview=True)
    on, off = r.render(0.5, 15), r.render(2.0, 60)
    assert r._hidden_props == {"p1"}                                  # the static floor lamp is left to the painting
    ref, dx, dy = r._light_shift
    assert ref == "key" and dx > 0 and dy < 0                         # main light moved onto the painted lamp
    lamp = (round(412 / 576 * 288), round(211 / 1024 * 512))
    assert sum(off.getpixel(lamp)) < sum(on.getpixel(lamp)) * 0.6     # and the painted lamp goes out with it


def test_cloudflare_request_has_only_fields_the_endpoint_accepts():
    """Live-checked 2026-12-10: flux-1-schnell answers HTTP 400 to `seed`, `width` or `height`."""
    import base64
    import json

    import httpx

    from backend.core import secrets
    from backend.providers import http
    secrets.set_secret("CLOUDFLARE_API_TOKEN", "cf-test-token-000000")
    secrets.set_secret("CLOUDFLARE_ACCOUNT_ID", "acct123")
    seen = []

    def h(req: httpx.Request):
        seen.append(json.loads(req.content))
        return httpx.Response(200, json={"success": True, "result": {"image": base64.b64encode(_png((9, 9, 9), (32, 32))).decode()}})
    http.set_transport(httpx.MockTransport(h))
    try:
        img, neurons = cloudflare_painter.paint("an empty kitchen", seed=42)
    finally:
        http.set_transport(None)
        for n in ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"):
            secrets.delete_secret(n)
    assert set(seen[0]) == {"prompt", "steps"} and img.size == (32, 32) and neurons > 0


def test_inspector_rejects_people_and_repaints(project_with_storyboard=None):
    """A painting with a person is repainted once on a new seed; a clean one is kept; a check that cannot run accepts."""
    from backend.painting import picture_check as inspect
    from PIL import Image

    class Resp:
        def __init__(self, text):
            self.text = text

    calls = []

    class Models:
        def generate_content(self, model, contents, config):
            calls.append(model)
            return Resp('{"person": %s, "text": false}' % ("true" if len(calls) == 1 else "false"))

    class Client:
        models = Models()

    inspect.set_client_factory(lambda: Client())
    try:
        img = Image.new("RGB", (64, 64), "navy")
        assert inspect.acceptable(img) == (False, "has person")
        assert inspect.acceptable(img) == (True, "clean")
        inspect.set_client_factory(lambda: None)
        assert inspect.acceptable(img) == (True, "unchecked")
    finally:
        inspect.set_client_factory(None)
    assert inspect._parse('{"person": "yes", "text": false}') is None  # untrusted reply: booleans only


def test_views_alternate_over_the_scenes_of_a_place():
    sc = lambda i, loc: {"scene_id": f"s{i}", "background": {"template": "hallway", "location": loc, "time_of_day": "night"}}
    scenes = [sc(1, "hall"), sc(2, "hall"), sc(3, "kitchen"), sc(4, "hall"), sc(5, "hall")]
    from backend.database.repo import get_setting, set_setting
    set_setting("painter", {**(get_setting("painter", {}) or {}), "max_views": 3})
    v = service._scene_views(scenes)
    assert [v[i][1] for i in (0, 1, 3, 4)] == [0, 1, 2, 0] and v[2][1] == 0
    assert service.views_for(1) == 1 and service.views_for(2) == 2 and service.views_for(9) == 3
    assert service.views_for(9, max_views=1) == 1
    assert service.view_key("hall@night", 0) == "hall@night" and service.view_key("hall@night", 2) == "hall@night~2"


def test_best_model_first_then_fallback(project, monkeypatch):
    from backend.story import workflow
    pid = project
    scenes = workflow.latest_storyboard(pid)["storyboard"]["scenes"]
    monkeypatch.setattr(modal_client, "configured", lambda: True)
    monkeypatch.setattr(modal_client, "client", lambda: object())
    monkeypatch.setattr(modal_client, "workspace_metered_usd", lambda cl=None: 2.0)
    used = []

    def fake_modal(jobs, cl=None, model="qwen"):
        used.append(model)
        if model == "h3":
            raise modal_client.PainterUnavailable("no H200 free")
        return {"images": [{"png": _png((10, 120, 200)), "seconds": 1.5}] * len(jobs), "wall_s": 30.0, "load_s": 20.0,
                "gpu": "L40S", "model": "qwen"}
    monkeypatch.setattr(modal_client, "paint", fake_modal)
    res = service.paint_project(pid, scenes, "B4", "short", force=True)
    assert used[:2] == ["h3", "qwen"] and res["painted"] and not res["unpainted"]
    # H3's monthly share used up -> straight to Qwen
    budget.record_spend(30.0, "h3")
    assert budget.best_model(4) == ["qwen"]


def test_prop_state_words_never_crash_a_render():
    """A model wrote {"screen": "glowing_coral"} for a phone; the B4 render crashed on float('glowing_coral')."""
    from backend.storyboard.schema import PropPlacement
    assert PropPlacement(ref="p1", prop_id="phone", state={"screen": "glowing_coral"}).state == {"screen": 1.0}
    assert PropPlacement(ref="p1", prop_id="phone", state={"screen": "dark"}).state == {"screen": 0.0}
    assert PropPlacement(ref="p1", prop_id="door", state={"open": "0.3"}).state == {"open": 0.3}


def test_indoor_places_get_a_ceiling_not_sky():
    from backend.styles.cartoon.paint_kit import kit
    k = kit()
    hall = k.prompt("hallway", "", "night", "", True)
    assert "sky" not in hall.lower() and "ceiling" in hall.lower()
    street = k.prompt("street", "", "night", "", True)
    assert "sky" in street.lower()


def test_rooms_are_framed_like_sets_passages_keep_their_depth():
    """Live 2026-12-12: every place came back as a corridor under a night sky, bedrooms included."""
    from backend.painting.kit import STAGE
    from backend.styles.cartoon.paint_kit import kit
    k = kit()
    assert STAGE in k.prompt("bedroom", "bedroom", "night", "", True)
    assert STAGE not in k.prompt("hallway", "the hallway", "night", "", True)
    assert STAGE not in k.prompt("room", "the dark corridor", "night", "", True)
    assert STAGE not in k.prompt("bedroom", "bedroom", "night", "", True, view=2)  # the corner view is its own shot


def test_painter_settings_upgrade_puts_the_free_painter_first(project):
    from backend.database.repo import get_setting, set_setting
    set_setting("painter", {"enabled": True, "order": ["modal", "cloudflare"], "modal_cap_usd_month": 26.0,
                            "cloudflare_images_per_day": 20})
    cfg = budget.settings()
    assert cfg["order"] == ["kaggle", "cloudflare", "modal"] and cfg["cloudflare_images_per_day"] == 36
    assert cfg["modal_cap_usd_month"] == 26.0 and get_setting("painter")["rev"] == budget.SETTINGS_REV
    set_setting("painter", {**cfg, "order": ["modal", "cloudflare"]})  # the owner's later choice stands
    assert budget.settings()["order"] == ["modal", "cloudflare"]
    set_setting("painter", {"order": ["cloudflare", "modal"], "rev": 2})  # rev 2 settings: Kaggle joins first
    assert budget.settings()["order"] == ["kaggle", "cloudflare", "modal"]


def test_kaggle_paints_first_and_hands_the_rest_on(project, monkeypatch):
    from backend.painting import kaggle_painter
    from backend.story import workflow
    pid = project
    set_setting("painter", {"enabled": True, "order": ["kaggle", "cloudflare", "modal"], "rev": budget.SETTINGS_REV,
                            "cloudflare_images_per_day": 36})
    scenes = workflow.latest_storyboard(pid)["storyboard"]["scenes"]
    n = len(service.plan(pid, scenes, "CARTOON"))
    assert n >= 2
    seen = []

    def fake_kaggle(jobs):
        seen.append(jobs)
        assert all(set(j) == {"prompt", "width", "height", "seed"} for j in jobs)  # words only, no reference
        imgs = [{"png": _png((20, 90, 200)), "seconds": 5.0}] * len(jobs)
        imgs[0] = imgs[1] = None  # Kaggle could not paint either take of the first place
        return {"images": imgs, "model": "sdxl", "gpu": "Kaggle T4", "wall_s": 190.0, "load_s": 128.0}
    monkeypatch.setattr(kaggle_painter, "available", lambda: True)
    monkeypatch.setattr(kaggle_painter, "paint", fake_kaggle)
    monkeypatch.setattr(modal_client, "configured", lambda: False)
    monkeypatch.setattr(cloudflare_painter, "configured", lambda: True)
    monkeypatch.setattr(cloudflare_painter, "paint",
                        lambda prompt, seed, timeout=120.0: (Image.new("RGB", (576, 1024), (200, 40, 40)), 250.0))
    res = service.paint_project(pid, scenes, "CARTOON", "short", force=True)
    by = [p["painter"] for p in res["painted"]]
    assert len(seen) == 1 and by.count("kaggle") == n - 1 and by.count("cloudflare") == 1 and not res["unpainted"]
    assert any("Kaggle painted" in x for x in res["notes"])

    # a Kaggle failure (quota, no free GPU) hands the whole batch to the next painter
    def broken(jobs):
        raise kaggle_painter.PainterUnavailable("Kaggle had no free GPU for 10 minutes.")
    monkeypatch.setattr(kaggle_painter, "paint", broken)
    res = service.paint_project(pid, scenes, "CARTOON", "short", force=True)
    assert all(p["painter"] == "cloudflare" for p in res["painted"]) and len(res["painted"]) == n
    assert any("no free GPU" in x for x in res["notes"])


def test_a_place_no_painter_can_paint_reuses_a_library_painting(client, monkeypatch):
    """Free quota spent: a place another project already has a good painting of reuses it, not the hand-built set."""
    from tests.rule_storyboard import build_rule_based
    from backend.story import workflow
    monkeypatch.setattr(service, "LIBRARY_SINCE", "2000-01-01")
    monkeypatch.setattr(modal_client, "configured", lambda: False)
    monkeypatch.setattr(cloudflare_painter, "configured", lambda: True)
    pids = []
    for name in ("Library A", "Library B"):
        pid = client.post("/api/projects", json={"name": name, "format": "short", "style_id": "B4", "settings": {}},
                          headers=H).json()["id"]
        workflow.save_storyboard(pid, build_rule_based(SCRIPTS["ice"], "B4", "short")["storyboard"], "test")
        pids.append(pid)
    a, b = pids
    scenes = workflow.latest_storyboard(a)["storyboard"]["scenes"]
    monkeypatch.setattr(cloudflare_painter, "paint", lambda prompt, seed, timeout=120.0: (Image.new("RGB", (576, 1024), (30, 160, 60)), 250.0))
    first = service.paint_project(a, scenes, "B4", "short")
    assert first["painted"] and not first["unpainted"]

    def spent(prompt, seed, timeout=120.0):
        raise RuntimeError("daily free allocation used up")
    monkeypatch.setattr(cloudflare_painter, "paint", spent)
    res = service.paint_project(b, workflow.latest_storyboard(b)["storyboard"]["scenes"], "B4", "short")
    assert res["painted"] and not res["unpainted"]
    assert all(p.get("library_from") for p in res["painted"])
    assert any("library" in n for n in res["notes"])
    # the reused picture is the project's own copy, and it renders
    got = service.active_map(b)
    assert got and all(p["path"].startswith("projects/" + b) or b in p["path"] for p in got.values())


def test_painted_rooms_keep_the_middle_of_the_floor_bare():
    # frames 2026-12-12: a painted bed and coffee table sat where the cast stands
    from backend.styles.cartoon import paint_kit
    assert "no coffee table" in paint_kit.PLACES["room"]
    assert "back wall" in paint_kit.PLACES["bedroom"]
    for key in ("room", "bedroom"):
        assert "bare open floor" in paint_kit.PLACES[key]


def test_model_colour_words_never_stop_a_render():
    # 2026-12-12: a light with colour "phosphorescent" failed a whole video
    from backend.rendering.canvas import rgb
    from backend.rendering.colors import safe_color
    from backend.storyboard.schema import LightSpec
    assert rgb("phosphorescent") == rgb("#a8ffb8")
    assert safe_color("eerie blue") == "blue"
    assert safe_color("dark red") == "darkred"
    assert safe_color("") and safe_color(None) and safe_color("xyzzy")
    assert rgb("#ff0000") == (255, 0, 0)
    assert LightSpec(ref="l1", color="phosphorescent").color == "#a8ffb8"


def test_outdoor_places_are_never_framed_as_rooms():
    """2026-12-12: a lake, a dock and a campsite were painted as roofless rooms with a far wall."""
    from backend.styles.cartoon.paint_kit import kit
    k = kit()
    out = k.prompt("beach", "lake", "night", "tense", True)
    assert "far wall" not in out and "side walls" not in out and "open sky" in out and "furniture and windows" not in out
    inside = k.prompt("bedroom", "", "night", "calm", True)
    assert "far wall" in inside


def test_a_room_with_the_bed_across_the_front_is_repainted():
    from backend.painting import picture_check as inspect
    assert inspect._parse('{"person": false, "text": false, "floor_blocked": true}')["floor_blocked"] is True
    assert inspect._parse('{"person": false, "text": false}')["floor_blocked"] is False

    class Models:
        def generate_content(self, model, contents, config):
            return type("R", (), {"text": '{"person": false, "text": false, "floor_blocked": true}'})()

    inspect.set_client_factory(lambda: type("C", (), {"models": Models()})())
    try:
        from PIL import Image
        ok, why = inspect.acceptable(Image.new("RGB", (32, 32)))
        assert not ok and "front floor" in why
    finally:
        inspect.set_client_factory(None)


def test_a_messy_room_is_painted_messy_and_keeps_its_floor_open():
    from backend.painting.kit import _PEOPLE, MESSY
    kit = get_style("CARTOON").paint_kit()
    p = kit.prompt("bedroom", "a messy bedroom late at night", "night", "tired", True)
    assert MESSY in p and not _PEOPLE.search(MESSY)
    assert MESSY not in kit.prompt("bedroom", "a tidy guest bedroom", "day", "calm", True)
    assert MESSY not in kit.prompt("park", "a messy park after the fair", "day", "calm", True)
