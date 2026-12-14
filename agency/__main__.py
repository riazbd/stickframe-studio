"""python -m agency <command>

  tick          one heartbeat (market scan, measure, produce, publish, report) - the scheduler runs this hourly
  status        niches, backlog, recent videos and log
  import-keys   copy the retired studio project's credentials into the keyring (names printed, never values)
  check         verify YouTube, Telegram and the StickFrame server
  review        run the weekly review now
  report        send the daily report now
  produce       make one video now (no upload)
  pause/resume  stop/restart producing and publishing (measuring continues)
  reject <id>   never publish this finished video
  storage       sweep old media now and show disk use
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "status"
    from . import db, runner, strategist, telegram, vault, youtube
    from .factory import Factory
    if cmd == "import-keys":
        names = vault.import_from_studio(Path(r"c:\projects\studio"))
        print("stored:", ", ".join(names))
    elif cmd == "check":
        f = Factory()
        print("StickFrame server:", "up" if f.up() else "down")
        try:
            ch = youtube.channel()
            print("YouTube:", ch["snippet"]["title"], ch["statistics"])
        except Exception as e:
            print("YouTube: FAILED", e)
        print("Telegram:", "sent" if telegram.send("StickFrame Agency is connected.") else "not configured/failed")
    elif cmd == "tick":
        try:
            runner.tick(produce="--no-produce" not in argv)
        except runner.Busy as e:
            print(e)
    elif cmd == "produce":
        strategist.ensure_niches()
        f = Factory()
        f.ensure_up()
        print(runner.produce_one(f, "long" if "--long" in argv else "short"))
    elif cmd in ("pause", "resume"):
        db.kv_set("paused", cmd == "pause")
        print("paused" if cmd == "pause" else "running")
    elif cmd == "reject" and len(argv) > 1:
        db.update_video(argv[1], status="rejected")
        print(f"{argv[1]} rejected")
    elif cmd == "storage":
        from . import storage
        print(storage.sweep())
    elif cmd == "review":
        print(strategist.review(Factory()))
    elif cmd == "report":
        rep = runner.daily_report()
        print(rep)
        telegram.send(rep)
    elif cmd == "status":
        strategist.ensure_niches()
        for n in strategist.niches(False):
            print(f"niche {n['id']:8} {n['status']:8} weight {n['weight']:.2f}  {n['name']} ({n['style']})")
        for v in db.rows("SELECT * FROM videos ORDER BY created_at DESC LIMIT 15"):
            when = time.strftime("%m-%d %H:%M", time.gmtime(v["publish_at"])) if v["publish_at"] else "-"
            print(f"{v['id']} {v['status']:9} {when} {v['niche']:6} {(v['title'] or '')[:50]} {(v['error'] or '')[:80]}")
        for r in db.rows("SELECT * FROM log ORDER BY ts DESC LIMIT 12")[::-1]:
            print(time.strftime("%m-%d %H:%M", time.localtime(r["ts"])), r["kind"], r["text"][:140])
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
