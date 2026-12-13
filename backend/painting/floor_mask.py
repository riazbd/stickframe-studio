"""Where things stand on the painted floor, read from the picture's pixels (no model, no quota).

2026-12-13, owner's screenshots of "The Supermarket Floor Rule": a man stood on a painted shelf and on the checkout
counter. The vision reading that says where the open floor is had failed for every picture of that video (free quotas),
and even when it works it gives only one left..right range at one feet line. This reads the picture itself: the floor
is the large smooth region that touches the bottom of the frame; going up each column from the bottom, the first tall
stretch that is not floor is something standing on the floor (a shelf, a counter, a wall). `floor_profile` gives, for
each slice of the frame's width, how far up the open floor reaches there, as a fraction of the frame height. A person
whose feet are lower than that line in every slice their body covers stands on open floor, in front of the furniture.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter

W, H = 180, 320           # the picture is read small: painted texture is noise at this job
SMOOTH = 6.0              # a colour step under this between neighbour pixels is the same surface
SPECK = 0.004             # a mark inside the floor smaller than this share of the picture is still floor
RUN = 0.03                # a not-floor stretch at least this tall (share of height) is something on the floor
SLICES = 36


def _mask(img: Image.Image) -> np.ndarray:
    import cv2
    w, h = (W, H) if img.height >= img.width else (H, W)
    a = np.asarray(img.convert("RGB").resize((w, h)).filter(ImageFilter.GaussianBlur(1.2))).astype(np.float32)
    gy = np.abs(np.diff(a, axis=0, prepend=a[:1])).max(axis=2)
    gx = np.abs(np.diff(a, axis=1, prepend=a[:, :1])).max(axis=2)
    smooth = (np.maximum(gx, gy) < SMOOTH).astype(np.uint8)
    smooth = cv2.morphologyEx(smooth, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))  # thin tile lines don't cut it
    _, lab = cv2.connectedComponents(smooth, connectivity=4)
    seeds = set(lab[h - 2, int(w * 0.15):int(w * 0.85)].tolist()) - {0}
    if not seeds:
        return np.zeros((h, w), bool)
    m = lab == max(seeds, key=lambda k: int((lab == k).sum()))
    n, lab2, st, _ = cv2.connectedComponentsWithStats((~m).astype(np.uint8), connectivity=8)
    for k in range(1, n):
        x, y, bw, bh, area = st[k]
        if area < SPECK * h * w and x > 0 and y > 0 and x + bw < w and y + bh < h:
            m[lab2 == k] = True
    return m


def floor_profile(img: Image.Image, slices: int = SLICES) -> list[float] | None:
    """For each of `slices` equal slices of the width, the highest point of open floor there (fraction of the height,
    0 = top); the slice's worst column counts. None when no floor touches the bottom of the picture."""
    try:
        m = _mask(img)
    except Exception:  # noqa: BLE001 - a picture we can't read just gets no profile
        return None
    h, w = m.shape
    if not m[h - 2].any():
        return None
    need = max(2, int(RUN * h))
    tops = np.zeros(w)
    for x in range(w):
        col = m[:, x]
        cnt = 0
        top = 0
        for y in range(h - 1, -1, -1):
            if col[y]:
                cnt = 0
                continue
            cnt += 1
            if cnt >= need:
                top = y + need
                break
        tops[x] = top / h
    out = []
    for i in range(slices):
        a, b = int(i * w / slices), max(int(i * w / slices) + 1, int((i + 1) * w / slices))
        out.append(round(float(tops[a:b].max()), 3))
    return out
