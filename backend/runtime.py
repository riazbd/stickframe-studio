"""Process-level state for the running server: a handle for graceful shutdown and the PID file
used by stop-studio.bat as a fallback."""
from __future__ import annotations

import os
from pathlib import Path

from .core.paths import DATA_DIR

PID_FILE: Path = DATA_DIR / "stickframe.pid"
_server = None


def attach(server) -> None:
    global _server
    _server = server
    PID_FILE.parent.mkdir(parents=True, exist_ok=True)
    PID_FILE.write_text(str(os.getpid()), encoding="ascii")


def detach() -> None:
    try:
        if PID_FILE.exists() and PID_FILE.read_text(encoding="ascii").strip() == str(os.getpid()):
            PID_FILE.unlink()
    except OSError:
        pass


def request_shutdown() -> bool:
    """Ask uvicorn to exit after the current requests; render workers stop at their next check.
    Interrupted renders resume from scene checkpoints after the next start."""
    if _server is None:
        return False
    _server.should_exit = True
    return True
