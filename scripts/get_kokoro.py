"""Download the Kokoro-82M v1.0 model files (Apache-2.0) into models/kokoro and verify their SHA-256.

Usage: .venv\\Scripts\\python scripts\\get_kokoro.py
"""
from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.providers.kokoro_tts import FILES, MODEL_DIR, RELEASE_URL  # noqa: E402


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
        dst = MODEL_DIR / name
        if dst.is_file() and sha256(dst) == digest:
            print(f"{name}: present, hash OK")
            continue
        tmp = dst.with_suffix(dst.suffix + ".part")
        print(f"{name}: downloading...")
        urllib.request.urlretrieve(RELEASE_URL + name, tmp)
        if sha256(tmp) != digest:
            tmp.unlink(missing_ok=True)
            print(f"{name}: hash mismatch, file discarded")
            return 1
        tmp.replace(dst)
        print(f"{name}: downloaded, hash OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
