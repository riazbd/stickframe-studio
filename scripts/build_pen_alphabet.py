"""Convert a Hershey .jhf font (single-stroke vector glyphs) into StickFrame's pen alphabet JSON.

Usage: python scripts/build_pen_alphabet.py <path/to/futural.jhf>

Writes backend/styles/kit/data/pen_alphabet.json. The Hershey font data may be used for any purpose and converted to
any format except the U.S. NTIS one, provided the acknowledgements in HERSHEY_NOTICE.txt travel with it.
Source used: https://github.com/kamalmostafa/hershey-fonts (hershey-fonts/futural.jhf, Hershey licence).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "backend" / "styles" / "kit" / "data" / "pen_alphabet.json"


def parse_jhf(text: str) -> list[dict]:
    lines = text.replace("\r", "").split("\n")
    glyphs, i = [], 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if not line.strip():
            continue
        count = int(line[5:8])
        data = line[8:]
        while len(data) < count * 2 and i < len(lines):  # long glyphs continue on the next line
            data += lines[i]
            i += 1
        pairs = [data[k:k + 2] for k in range(0, count * 2, 2)]
        left, right = ord(pairs[0][0]) - ord("R"), ord(pairs[0][1]) - ord("R")
        strokes, cur = [], []
        for p in pairs[1:]:
            if p == " R":
                if len(cur) > 1:
                    strokes.append(cur)
                cur = []
                continue
            cur.append([ord(p[0]) - ord("R") - left, ord(p[1]) - ord("R")])
        if len(cur) > 1:
            strokes.append(cur)
        glyphs.append({"w": right - left, "strokes": strokes})
    return glyphs


def main() -> None:
    src = Path(sys.argv[1])
    glyphs = parse_jhf(src.read_text(encoding="ascii"))
    if len(glyphs) < 95:
        raise SystemExit(f"expected the 95 printable ASCII glyphs (32..126), found {len(glyphs)}")
    glyphs = glyphs[:95]  # futural.jhf also carries 127 (DEL) as a filled box
    out = {"source": "Hershey futural (simplex roman), converted for StickFrame; see HERSHEY_NOTICE.txt",
           "units": "Hershey units, y down; cap height 21 (-12..9), baseline y=9",
           "glyphs": {chr(32 + n): g for n, g in enumerate(glyphs)}}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
