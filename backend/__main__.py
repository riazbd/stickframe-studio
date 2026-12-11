"""Run StickFrame Studio: `python -m backend` (binds to 127.0.0.1 only)."""
from __future__ import annotations

import argparse
import sys


def main() -> int:
    ap = argparse.ArgumentParser(prog="stickframe")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--doctor", action="store_true", help="print environment checks and exit")
    args = ap.parse_args()
    from .config.settings import HOST, PORT
    if args.doctor:
        from .api.app import startup
        from .api.routes_system import CRITICAL, doctor
        startup(start_workers=False)
        rep = doctor()
        for c in rep["checks"]:
            mark = "OK  " if c["ok"] else ("FAIL" if c["id"] in CRITICAL else "WARN")
            line = f"[{mark}] {c['id']:<10} {c['detail']}"
            if not c["ok"] and c.get("fix"):
                line += f"\n         fix: {c['fix']}"
            print(line)
        print(f"\nCode folder: {rep['root']}\nData folder: {rep['workdir']}")
        return 0 if rep["ok"] else 1
    import socket

    import uvicorn
    from . import runtime
    from .api.app import create_app
    port = args.port or PORT
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        if probe.connect_ex((HOST, port)) == 0:
            print(f"Port {port} is already in use - StickFrame Studio may already be running at http://{HOST}:{port}")
            return 2
    server = uvicorn.Server(uvicorn.Config(create_app(), host=HOST, port=port, log_level="warning", access_log=False))
    runtime.attach(server)
    print(f"StickFrame Studio is running at http://{HOST}:{port}  (close this window or run stop-studio.bat to stop)")
    try:
        server.run()
    finally:
        runtime.detach()
    return 0


if __name__ == "__main__":
    sys.exit(main())
