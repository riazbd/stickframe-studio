"""Create the sample projects (one per style) and render their final videos.

    .venv\\Scripts\\python scripts\\make_samples.py            # create missing samples
    .venv\\Scripts\\python scripts\\make_samples.py --force    # delete and rebuild them
    .venv\\Scripts\\python scripts\\make_samples.py --only B9  # just one style's sample

Uses the real data folder (projects/, renders/, data/stickframe.db) through the same API and job
queue as the app. Stop the studio first (stop-studio.bat) so two processes do not share the queue.

Narration: when Gemini TTS is configured and consented, real voices are generated; otherwise each
segment gets the built-in synthetic placeholder voice and the render is flagged "not for
publishing" (it can be watched and reviewed, never approved for upload).
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from backend.api.app import create_app  # noqa: E402

H = {"X-StickFrame": "1"}


def _doc(title, lines):
    beats = ["hook", "setup", "build", "turn", "payoff", "cta"]
    return {"title": title, "hook": lines[0],
            "segments": [{"id": f"seg_{i + 1:03d}", "beat": b, "text": t} for i, (b, t) in enumerate(zip(beats, lines))]}


SAMPLES = [
    {"id": "prj_sample_b1", "style": "CARTOON", "name": "Sample (calm): Why your brain loves unfinished tasks",
     "settings": {"topic": "why unfinished tasks stick in your mind", "pillar": "Psychology", "audience": "curious adults",
                  "premise": "An open task is an open note your mind keeps re-reading.",
                  "opening_setup": "Unfinished tasks", "opening_payoff": "follow you around"},
     "doc": _doc("Why your brain loves unfinished tasks", [
         "Ever notice how an unfinished task follows you around all day?",
         "Your brain keeps a little open note for every job you start.",
         "Finished jobs get filed away, but open ones keep tapping you on the shoulder.",
         "That nagging feeling is your memory trying to help you, not trying to annoy you.",
         "So when a worry will not leave, write the next small step on paper, and your mind can finally let it rest.",
         "Try it tonight, and follow for more brain quirks."])},
    {"id": "prj_sample_b4", "style": "CARTOON", "name": "Sample (tense): If the hallway light flickers three times",
     "settings": {"topic": "a night-time survival rule at home", "pillar": "Survival rules", "audience": "suspense fans",
                  "premise": "A simple house rule that only makes sense at the very end.",
                  "opening_setup": "If the light flickers three times", "opening_payoff": "stay in your room"},
     "doc": _doc("If the hallway light flickers three times", [
         "The hallway light flickered three times. Then it went dark.",
         "You are home alone, and you are sure you locked the front door.",
         "Then you hear slow footsteps on the other side of your bedroom door.",
         "Grab the flashlight, but do not turn it on. The light shows them where you are.",
         "Stay still and count to sixty. When the lamp comes back on, the footsteps are gone.",
         "Follow if you would have stayed in your room."])},
    {"id": "prj_sample_b9", "style": "CARTOON", "name": "Sample (money): How a small saving snowballs",
     "settings": {"topic": "how compound growth turns small savings into a lot", "pillar": "Money basics", "audience": "beginners",
                  "premise": "Growth that grows on itself starts slow, then runs away.",
                  "opening_setup": "Save one coin a day", "opening_payoff": "watch it snowball"},
     "doc": _doc("How a small saving snowballs", [
         "Put one coin in a jar every single day.",
         "After a month the jar looks almost empty, and most people quit right there.",
         "But the coins you saved start earning coins of their own.",
         "Each year the new coins earn coins too, so the pile grows faster and faster.",
         "Time does the heavy lifting, which is why starting small and early beats starting big and late.",
         "Start your jar today, and follow for more money basics."])},
]


def ok(r):
    if r.status_code >= 400:
        raise SystemExit(f"{r.request.method} {r.request.url.path} -> {r.status_code}: {r.text[:400]}")
    return r.json() if "json" in r.headers.get("content-type", "") else r


def wait(c, jid, label):
    t0 = time.time()
    while True:
        j = ok(c.get(f"/api/jobs/{jid}"))
        if j["state"] in ("COMPLETED", "FAILED", "CANCELLED"):
            print(f"  {label}: {j['state']} in {time.time() - t0:.0f}s {j.get('error') or ''}")
            if j["state"] != "COMPLETED":
                raise SystemExit(1)
            return j
        time.sleep(1.0)


def build(c, s, force, placeholder=False):
    from backend.story import projects
    exists = any(p["id"] == s["id"] for p in projects.list_projects(True, None, None, None)) or \
        any(p["id"] == s["id"] for p in projects.list_projects(False, None, None, None))
    if exists and not force:
        print(f"{s['id']} exists - skipped (use --force to rebuild)")
        return
    if exists:
        name = ok(c.get(f"/api/projects/{s['id']}"))["name"]
        ok(c.post(f"/api/projects/{s['id']}/delete", json={"confirm_name": name}, headers=H))
    print(f"Building {s['name']}")
    projects.create_project(s["name"], "short", s["style"], s["settings"], origin="sample", project_id=s["id"])
    pid = s["id"]
    ok(c.post(f"/api/projects/{pid}/ideas/choose", json={"title": s["doc"]["title"], "premise": s["settings"]["premise"],
                                                         "opening_setup": s["settings"]["opening_setup"],
                                                         "opening_payoff": s["settings"]["opening_payoff"]}, headers=H))
    sc = ok(c.post(f"/api/projects/{pid}/script", json={"doc": s["doc"]}, headers=H))
    ok(c.post(f"/api/projects/{pid}/script/{sc['id']}/approve", headers=H))
    wait(c, ok(c.post(f"/api/projects/{pid}/storyboard/generate", json={"method": "rule"}, headers=H))["id"], "storyboard")
    sb = ok(c.get(f"/api/projects/{pid}/storyboard"))["latest"]
    ok(c.post(f"/api/projects/{pid}/storyboard/{sb['id']}/approve", headers=H))
    tts = ok(c.get("/api/settings"))["settings"].get("gemini_tts_consent")
    gem = next((p for p in ok(c.get("/api/providers")) if p["id"] == "gemini"), {})
    if tts and gem.get("configured") and not placeholder:
        wait(c, ok(c.post(f"/api/projects/{pid}/segments/generate-all", json={}, headers=H))["id"], "Gemini narration")
    else:
        print("  Gemini TTS not configured/consented: using the synthetic placeholder voice (render will be flagged)")
        for seg in ok(c.get(f"/api/projects/{pid}/segments")):
            ok(c.post(f"/api/projects/{pid}/segments/{seg['id']}/placeholder", headers=H))
    j = wait(c, ok(c.post(f"/api/projects/{pid}/render", json={"mode": "final"}, headers=H))["id"], "final render")
    r = j["result"]
    print(f"  video: {r['video']}  ({r['duration']:.1f}s, QC {'passed' if r['qc_passed'] else 'has failures'}, "
          f"render {r['elapsed_s']:.0f}s = {r['realtime_factor']}x real time)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--only", help="style id, e.g. B9")
    ap.add_argument("--placeholder", action="store_true", help="skip Gemini; use the synthetic placeholder voice")
    args = ap.parse_args()
    with TestClient(create_app(start_workers=True), base_url="http://127.0.0.1") as c:
        for s in SAMPLES:
            if args.only and s["style"] != args.only.upper():
                continue
            build(c, s, args.force, args.placeholder)


if __name__ == "__main__":
    main()
