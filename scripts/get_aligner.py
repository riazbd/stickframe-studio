"""Download the pinned word aligner (wav2vec2-base-960h, Apache-2.0, int8 ONNX export) into models/aligner and verify
each file's SHA-256 and size. The revision is pinned in backend/audio/aligner.py; a file that does not match is
discarded, never used.

Usage: python scripts/get_aligner.py   (STICKFRAME_ALIGNER_DIR overrides the folder)
"""
from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.audio.aligner import FILES, MODEL_DIR, URL  # noqa: E402


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for name, (repo_path, digest, size) in FILES.items():
        dst = MODEL_DIR / name
        if dst.is_file() and dst.stat().st_size == size and sha256(dst) == digest:
            print(f"{name}: present, hash OK")
            continue
        tmp = dst.with_name(dst.name + ".part")
        print(f"{name}: downloading...")
        urllib.request.urlretrieve(URL + repo_path, tmp)
        if tmp.stat().st_size != size or sha256(tmp) != digest:
            tmp.unlink(missing_ok=True)
            print(f"{name}: hash or size mismatch, file discarded")
            return 1
        tmp.replace(dst)
        print(f"{name}: downloaded, hash OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
