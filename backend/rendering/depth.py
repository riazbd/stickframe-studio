"""2.5D depth for painted places.

Painted places are one-point-perspective rooms, halls and streets: walls, floor and ceiling all run toward one
vanishing point. That alone gives every pixel a depth, with no model to download: on the floor the inverse depth
grows with the distance below the vanishing point, on a wall with the distance to its side, and the back wall is
flat. A camera that moves forward or sideways through that box makes near things move more than far ones, so the
picture has real parallax instead of a flat zoom, and figures standing on the floor move and scale with it.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

try:
    import cv2  # type: ignore
except Exception:  # noqa: BLE001
    cv2 = None

DETECT_W = 720          # vanishing point found on a copy this wide
MIN_SEGMENTS = 6        # fewer converging lines than this: not a clear perspective picture, stay flat
BACK_WALL = 0.16        # inverse depth of the back wall (flat region around the vanishing point)


def _segments(rgb: np.ndarray) -> list[tuple[float, float, float, float, float]]:
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    e = cv2.Canny(g, 60, 160)
    H, W = g.shape
    lines = cv2.HoughLinesP(e, 1, np.pi / 360, threshold=80, minLineLength=min(H, W) // 6, maxLineGap=6)
    out = []
    for x1, y1, x2, y2 in (lines.reshape(-1, 4).tolist() if lines is not None else []):
        ang = abs(math.degrees(math.atan2(y2 - y1, x2 - x1))) % 180
        if min(ang, 180 - ang) < 8 or abs(ang - 90) < 8:  # horizontals and verticals don't converge
            continue
        out.append((float(x1), float(y1), float(x2), float(y2), math.hypot(x2 - x1, y2 - y1)))
    return out


def _vanishing_point(segs, W: int, H: int) -> tuple[float, float, float] | None:
    pts, wts = [], []
    for i in range(len(segs)):
        a = segs[i]
        for j in range(i + 1, len(segs)):
            b = segs[j]
            d = (a[0] - a[2]) * (b[1] - b[3]) - (a[1] - a[3]) * (b[0] - b[2])
            if abs(d) < 1e-6:
                continue
            t1 = a[0] * a[3] - a[1] * a[2]
            t2 = b[0] * b[3] - b[1] * b[2]
            px = (t1 * (b[0] - b[2]) - (a[0] - a[2]) * t2) / d
            py = (t1 * (b[1] - b[3]) - (a[1] - a[3]) * t2) / d
            if 0.15 * W < px < 0.85 * W and 0.15 * H < py < 0.85 * H:
                pts.append((px, py))
                wts.append(a[4] * b[4])
    if len(pts) < 3:
        return None
    P, Wt = np.array(pts), np.array(wts)
    med = np.array([np.median(P[:, 0]), np.median(P[:, 1])])
    share = 0.0
    for _ in range(4):
        r = np.hypot(P[:, 0] - med[0], P[:, 1] - med[1])
        k = r < 0.08 * W
        if k.sum() < 3:
            return None
        med = (P[k] * Wt[k, None]).sum(0) / Wt[k].sum()
        share = float(Wt[k].sum() / Wt.sum())
    return float(med[0]), float(med[1]), share


@dataclass
class Room:
    """A box seen down its axis, in design units. `d(x, y)` is inverse depth: 1 at the frame edge farthest from the
    vanishing point, BACK_WALL on the back wall."""
    vx: float
    vy: float
    R: float
    aL: float = 1.0
    aR: float = 1.0
    bc: float = 1.0
    d0: float = BACK_WALL

    def d(self, x, y):
        dx, dy = x - self.vx, y - self.vy
        wall = np.abs(dx) * np.where(dx < 0, self.aL, self.aR)
        flat = np.where(dy > 0, dy, -dy * self.bc)
        return np.maximum(np.maximum(wall, flat) / self.R, self.d0)

    def to_dict(self) -> dict:
        return {"vx": self.vx, "vy": self.vy, "R": self.R, "aL": self.aL, "aR": self.aR, "bc": self.bc}


def find_room(img, design_w: float, design_h: float) -> Room | None:
    """The room's box from a painted picture that spans the design frame, or None when it has no clear one-point
    perspective (an outdoor wide view, a close object): those stay flat."""
    if cv2 is None:
        return None
    rgb = np.asarray(img.convert("RGB"))
    H0, W0 = rgb.shape[:2]
    k = DETECT_W / W0 if W0 > DETECT_W else 1.0
    if k != 1.0:
        rgb = cv2.resize(rgb, (int(W0 * k), int(H0 * k)), interpolation=cv2.INTER_AREA)
    H, W = rgb.shape[:2]
    segs = _segments(rgb)
    if len(segs) < MIN_SEGMENTS:
        return None
    vp = _vanishing_point(segs, W, H)
    if vp is None or vp[2] < 0.12:
        return None
    vx, vy, _ = vp
    # Walls, floor and ceiling share one scale. Measuring each corner's slope was tried: in real paintings the
    # longest line through the vanishing point is as often a floor board or a skirting board as the corner itself,
    # and a wrong slope distorts far more than a shared scale does.
    sx, sy = design_w / W, design_h / H
    room = Room(vx * sx, vy * sy, 1.0)
    corners = np.array([[0, 0], [design_w, 0], [0, design_h], [design_w, design_h]], dtype=np.float64)
    room.R = float(np.max(room.d(corners[:, 0], corners[:, 1]) * 1.0)) or 1.0  # with R=1, d is the raw distance
    return room


@dataclass
class Move:
    """Camera move through the room: dz forward (fraction of the distance to the picture plane), tx/ty sideways in
    design units at inverse depth 1."""
    dz: float = 0.0
    tx: float = 0.0
    ty: float = 0.0

    def scale(self, d):
        return 1.0 / np.maximum(0.05, 1.0 - self.dz * d)

    def point(self, room: Room, x: float, y: float, d: float | None = None) -> tuple[float, float, float]:
        """Where a world point at inverse depth d (default: the room's surface there) lands; and its size factor."""
        dd = float(room.d(np.float64(x), np.float64(y))) if d is None else float(d)
        s = float(self.scale(dd))
        return (room.vx + (x - room.vx) * s - self.tx * dd * s, room.vy + (y - room.vy) * s - self.ty * dd * s, s)

    def inverse(self, room: Room, X, Y, iters: int = 4):
        """Source world points for the given output world points (fixed-point iteration)."""
        sx, sy = X.copy(), Y.copy()
        for _ in range(iters):
            d = room.d(sx, sy)
            s = self.scale(d)
            sx = room.vx + (X - room.vx + self.tx * d * s) / s
            sy = room.vy + (Y - room.vy + self.ty * d * s) / s
        return sx, sy


# The scene's camera move, as a move through the room (whole-scene amounts, eased over the scene). Every move rides
# on a small constant dolly (OVERSCAN): pushed in a little, the near edges of the picture sit outside the frame, so a
# sideways truck never shows past the painting's edge.
OVERSCAN = 0.08
MOVES = {
    "static": Move(dz=0.05),            # never quite still: a slow creep forward reads as a living camera
    "push_in": Move(dz=0.22),
    "pull_out": Move(dz=0.20),          # starts pushed in and comes back
    "pan_left": Move(dz=0.03, tx=70.0),
    "pan_right": Move(dz=0.03, tx=-70.0),
    "tilt_up": Move(dz=0.06),
    "tilt_down": Move(dz=0.06),
    "drift": Move(dz=0.07, tx=-36.0),
    "shake": Move(dz=0.03),
}


def move_at(kind: str, intensity: float, u: float) -> Move:
    """The move `u` (0..1) of the way through the scene."""
    kind = kind or "static"
    base = MOVES.get(kind, MOVES["static"])
    k = 1.0 if kind in ("static", "shake") else max(0.6, min(1.5, float(intensity or 0.06) / 0.06))
    u = max(0.0, min(1.0, u))
    e = u * u * (3 - 2 * u)
    if kind == "pull_out":
        e = 1.0 - e
    tx = base.tx * k * (e - 0.5)  # trucks run across the centre, so the overscan covers both ends
    return Move(dz=OVERSCAN + base.dz * k * e, tx=tx, ty=0.0)


def remap_maps(room: Room, mv: Move, cam: tuple, out_w: int, out_h: int, design_w: float, design_h: float,
               raster_w: int, raster_h: int, step: int = 4):
    """cv2.remap maps from output pixels to raster pixels: output pixel -> world (through the 2D camera framing)
    -> source world point (through the room move) -> raster pixel. Computed on a coarse grid and resized up; the
    field is smooth."""
    cx, cy, z, ox, oy = cam
    gw, gh = max(2, -(-out_w // step)), max(2, -(-out_h // step))
    # the grid sits where cv2.resize (pixel-centre aligned) reads it back from
    px = (np.arange(gw, dtype=np.float64) + 0.5) * out_w / gw - 0.5
    py = (np.arange(gh, dtype=np.float64) + 0.5) * out_h / gh - 0.5
    PX, PY = np.meshgrid(px, py)
    # output pixel centre -> world (design) coordinates, the inverse of the Canvas camera transform
    X = cx + ((PX + 0.5) * design_w / out_w - design_w / 2 - ox) / z
    Y = cy + ((PY + 0.5) * design_h / out_h - design_h / 2 - oy) / z
    SX, SY = mv.inverse(room, X, Y)
    MX = (SX * raster_w / design_w - 0.5).astype(np.float32)
    MY = (SY * raster_h / design_h - 0.5).astype(np.float32)
    MX = cv2.resize(MX, (out_w, out_h), interpolation=cv2.INTER_LINEAR)
    MY = cv2.resize(MY, (out_w, out_h), interpolation=cv2.INTER_LINEAR)
    return MX, MY
