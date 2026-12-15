"""The film's one character: a plain, flat 2D figure drawn in code, always the same design, always seen in profile at
the same desk.

It exists for narration about the body and feelings ("a sigh escapes", "tired eyes"), which the painters can't show
because they never draw people. It is deliberately restrained:
- a fixed set of still poses; a shot holds one pose, or cuts once to a second pose on a spoken word;
- no walking, talking, gestures in motion or handling of objects;
- the only movements are ones the words ask for (shoulders dropping on a sigh, the breath leaving), plus the camera;
- no face beyond an eye mark and a nose, so there is no expression to get wrong.

Everything is drawn at twice the size and scaled down, so the edges stay clean.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .shots import Shot

# ------------------------------------------------------------------ design
SKIN = (196, 148, 116)
SKIN_SHADE = (156, 112, 88)
HAIR = (30, 27, 33)
HOODIE = (74, 94, 130)
HOODIE_SHADE = (56, 72, 102)
PANTS = (40, 44, 58)
SS = 2                 # supersampling
OVER = 1.12            # drawn larger than the frame so the camera can move inside it

# design space is the 1080x1920 frame; x grows right, y down. The character sits left, facing the desk on the right.
HIP = (330.0, 1470.0)
DESK_Y = 1380.0
DESK_X0 = 470.0


@dataclass(frozen=True)
class Pose:
    lean: float = 8.0          # degrees the torso leans toward the desk
    head: float = 4.0          # degrees the head tilts down
    drop: float = 0.0          # how far the shoulders have sunk (px)
    arm: str = "desk"          # desk | face | lap
    eye: str = "open"          # open | tired | closed | hidden
    laptop: str = "open"       # open | shut
    lamp: bool = True
    phone: bool = False        # the phone on the desk is lit
    screen: str = ""           # a word on the laptop screen, big enough to read (the stare shot shows "Okay")


POSES: dict[str, tuple[Pose, str]] = {
    # name: (pose, what the shot shows, for the meaning check)
    "listen": (Pose(lean=4, head=-3), "a drawn person sitting very still at a desk at night, head turned slightly "
               "toward the open laptop, faint sound lines by the laptop"),
    "sigh": (Pose(lean=14, head=16, drop=26), "a drawn person at a desk at night letting out a sigh, head lowered, "
             "shoulders dropping, faint breath lines leaving the nose"),
    "rub_nose": (Pose(lean=16, head=14, drop=20, arm="face", eye="hidden"), "a drawn person at a desk at night, elbow "
                 "on the desk, fingers pressed to the bridge of the nose, head bowed"),
    "ignore_phone": (Pose(lean=9, head=4, phone=True), "a drawn person facing an open laptop and not looking at the "
                     "phone lit up on the desk beside them"),
    "stare": (Pose(lean=12, head=12, screen="Okay"), "a drawn person staring at an open laptop at night whose screen "
              "shows the word Okay, still and waiting"),
    "tired": (Pose(lean=18, head=24, drop=34, eye="tired", laptop="shut", lamp=False), "a drawn tired person slumped "
              "at a desk in the dark, eyes half shut, the laptop closed with a faint light at its edge"),
    "lean_back": (Pose(lean=-9, head=-4, arm="lap", eye="closed", laptop="shut"), "a drawn person leaning back in a "
                  "chair in a dark room with a moonlit window, eyes closed, calm, the laptop shut, a lamp on"),
}
POSE_NAMES = tuple(POSES)
CUES = ("none", "hum", "exhale", "blink")


def describe(name: str) -> str:
    return POSES.get(name, POSES["stare"])[1]


# ------------------------------------------------------------------ geometry helpers
def _rot(p, c, deg):
    a = math.radians(deg)
    x, y = p[0] - c[0], p[1] - c[1]
    return (c[0] + x * math.cos(a) - y * math.sin(a), c[1] + x * math.sin(a) + y * math.cos(a))


def _ellipse_pts(cx, cy, rx, ry, a0, a1, n=40):
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
            for i in range(n + 1)]


class _View:
    """Design coordinates -> canvas pixels. full: the whole room; close: head and shoulders."""

    def __init__(self, W: int, H: int, frame: str, head_xy: tuple[float, float]):
        self.cw, self.ch = int(W * OVER) * SS, int(H * OVER) * SS
        self.kx = W / 1080.0
        if frame == "close":
            self.z = 1.85
            fx, fy = head_xy[0] + 70, head_xy[1] + 150
        elif frame == "medium":   # the face and the laptop screen together, for words about looking at the screen
            self.z = 1.5
            fx, fy = 570.0, 1180.0
        elif frame == "wide":     # the whole room with the figure well inside it, for the closing lines
            self.z = 1.15
            fx, fy = 480.0, 1160.0
        else:   # the room, framed on the desk so the figure reads on a phone
            self.z = 1.2
            fx, fy = 560.0, 1170.0
        self.f = self.kx * SS * self.z
        self.ox, self.oy = self.cw / 2 - fx * self.f, self.ch / 2 - fy * self.f

    def p(self, pt):
        return (pt[0] * self.f + self.ox, pt[1] * self.f + self.oy)

    def ps(self, pts):
        return [self.p(q) for q in pts]

    def s(self, v):
        return v * self.f


# ------------------------------------------------------------------ the room
@lru_cache(maxsize=2)    # a drawn room is ~30 MB at twice the size; the dev box gives a render 1.2 GB in all
def _room(W: int, H: int, frame: str, head_xy: tuple, laptop: str, lamp: bool, phone: bool, bg_top: tuple, bg_bot: tuple,
          cool: tuple, accent: tuple) -> Image.Image:
    v = _View(W, H, frame, head_xy)
    # wall: a vertical gradient
    img = Image.composite(Image.new("RGB", (v.cw, v.ch), bg_bot), Image.new("RGB", (v.cw, v.ch), bg_top),
                          Image.linear_gradient("L").resize((v.cw, v.ch)))
    dr = ImageDraw.Draw(img)
    # window with a night sky and a few lit windows across the street
    wx0, wy0, wx1, wy1 = 150, 520, 560, 1060
    sky = Image.linear_gradient("L")
    box = tuple(int(c) for c in (*v.p((wx0, wy0)), *v.p((wx1, wy1))))
    if box[2] > box[0] and box[3] > box[1]:
        g = Image.composite(Image.new("RGB", (box[2] - box[0], box[3] - box[1]), (22, 30, 54)),
                            Image.new("RGB", (box[2] - box[0], box[3] - box[1]), (44, 60, 98)),
                            sky.resize((box[2] - box[0], box[3] - box[1])))
        img.paste(g, box[:2])
    for bx0, bh, lit in ((160, 180, [(190, 920), (220, 960)]), (280, 120, [(310, 990)]), (390, 220, [(420, 880), (450, 940)]),
                         (500, 150, [])):
        dr.rectangle(v.ps([(bx0, wy1 - bh), (bx0 + 100, wy1)]), fill=(16, 20, 34))
        for lx, ly in lit:
            dr.rectangle(v.ps([(lx, ly), (lx + 14, ly + 18)]), fill=(150, 120, 70))
    moon = Image.new("L", img.size, 0)
    mx, my = v.p((470, 640))
    ImageDraw.Draw(moon).ellipse((mx - v.s(34), my - v.s(34), mx + v.s(34), my + v.s(34)), fill=230)
    img.paste((214, 222, 236), (0, 0), moon)
    halo = Image.new("L", (img.width // 8, img.height // 8), 0)
    ImageDraw.Draw(halo).ellipse(((mx - v.s(120)) / 8, (my - v.s(120)) / 8, (mx + v.s(120)) / 8, (my + v.s(120)) / 8), fill=60)
    img.paste((170, 190, 230), (0, 0), halo.filter(ImageFilter.GaussianBlur(6)).resize(img.size))
    for seg in (((wx0, (wy0 + wy1) / 2), (wx1, (wy0 + wy1) / 2)), (((wx0 + wx1) / 2, wy0), ((wx0 + wx1) / 2, wy1))):
        dr.line(v.ps(seg), fill=(18, 22, 34), width=int(v.s(10)))
    dr.rectangle(v.ps([(wx0, wy0), (wx1, wy1)]), outline=(18, 22, 34), width=int(v.s(16)))
    # light on the wall from the lamp
    small = Image.new("L", (img.width // 8, img.height // 8), 0)
    if lamp:
        lx, ly = v.p((990, 1240))
        r = v.s(430)
        ImageDraw.Draw(small).ellipse(((lx - r) / 8, (ly - r) / 8, (lx + r) / 8, (ly + r) / 8), fill=44)
        img.paste(accent, (0, 0), small.filter(ImageFilter.GaussianBlur(18 * v.z)).resize(img.size))
    # chair behind the figure: a rounded back, a cushioned seat, one post and a low base
    dr.rounded_rectangle(v.ps([(168, 1050), (240, 1452)]), radius=int(v.s(34)), fill=(26, 28, 37))
    dr.rounded_rectangle(v.ps([(186, 1466), (476, 1508)]), radius=int(v.s(20)), fill=(30, 32, 41))
    dr.rounded_rectangle(v.ps([(318, 1500), (340, 1716)]), radius=int(v.s(8)), fill=(22, 24, 31))
    dr.rounded_rectangle(v.ps([(214, 1708), (446, 1726)]), radius=int(v.s(9)), fill=(22, 24, 31))
    for x in (222, 438):
        dr.ellipse(v.ps([(x - 14, 1722), (x + 14, 1746)]), fill=(18, 20, 26))
    return img


LAPTOP = (566, 1196, 816, DESK_Y - 16)   # the open screen, turned toward the viewer so what is on it can be read


PHONE = (840, 934)                    # where the phone lies, flat


def _screen_img(w: int, h: int, cool: tuple, text: str) -> Image.Image:
    """The laptop's screen: the same dark document page as the screen shots, with the word when there is one."""
    from . import graphics as g
    img = Image.new("RGB", (w, h), (30, 33, 41))
    dr = ImageDraw.Draw(img)
    dr.rectangle((0, 0, w, int(h * 0.1)), fill=(46, 50, 60))
    for i, c in enumerate(((232, 96, 86), (238, 190, 80), (110, 196, 110))):
        r = max(1, int(h * 0.025))
        cx, cy = int(w * 0.05) + i * int(r * 3), int(h * 0.05)
        dr.ellipse((cx - r, cy - r, cx + r, cy + r), fill=c)
    y0 = int(h * 0.22)
    if text:
        f = g.font("nunito", int(h * 0.26), 800)
        dr.text((int(w * 0.08), y0), text, font=f, fill=(226, 230, 238))
        bx = int(w * 0.08) + int(dr.textlength(text, font=f)) + int(w * 0.012)
        dr.rectangle((bx, y0 + int(h * 0.03), bx + max(2, int(w * 0.008)), y0 + int(h * 0.22)), fill=cool)
        y0 += int(h * 0.34)
    for i in range(4):
        y = y0 + i * int(h * 0.12)
        if y > h * 0.92:
            break
        dr.rounded_rectangle((int(w * 0.08), y, int(w * (0.86 - 0.14 * (i % 2))), y + max(2, int(h * 0.028))),
                             radius=max(1, int(h * 0.014)), fill=(52, 56, 68))
    return img


def _desk_layer(img: Image.Image, v: _View, pose: Pose, cool: tuple, accent: tuple, u: float, cue: str):
    """The desk and what is on it, drawn in front of the figure's legs and behind the near arm."""
    dr = ImageDraw.Draw(img)
    dr.polygon(v.ps([(DESK_X0, DESK_Y), (1300, DESK_Y), (1300, DESK_Y + 22), (DESK_X0, DESK_Y + 22)]), fill=(74, 56, 46))
    dr.polygon(v.ps([(DESK_X0 + 12, DESK_Y + 22), (1300, DESK_Y + 22), (1300, 2100), (DESK_X0 + 12, 2100)]), fill=(40, 31, 29))
    dr.line(v.ps([(DESK_X0, DESK_Y + 1), (1300, DESK_Y + 1)]), fill=(112, 86, 66), width=max(1, int(v.s(3))))
    # lamp: a weighted base, a jointed arm and a shade pointing down at the desk
    dr.ellipse(v.ps([(1030, DESK_Y - 14), (1120, DESK_Y + 2)]), fill=(34, 34, 40))
    dr.line(v.ps(_cr([(1075, DESK_Y - 8), (1094, 1240), (1100, 1170)], 6)), fill=(46, 46, 54), width=int(v.s(9)),
            joint="curve")
    dr.line(v.ps(_cr([(1100, 1170), (1060, 1130), (1020, 1110)], 6)), fill=(46, 46, 54), width=int(v.s(9)), joint="curve")
    shade = _cr([(1038, 1092), (992, 1132), (970, 1168), (1024, 1176), (1046, 1120)], 6, closed=True)
    dr.polygon(v.ps(shade), fill=(58, 56, 62))
    if pose.lamp:
        dr.polygon(v.ps(_cr([(972, 1166), (998, 1170), (1024, 1176), (1000, 1180), (976, 1174)], 4, closed=True)),
                   fill=(255, 222, 160))
    # mug
    dr.rounded_rectangle(v.ps([(956, DESK_Y - 60), (1000, DESK_Y)]), radius=int(v.s(8)), fill=(120, 72, 62))
    dr.arc(v.ps([(988, DESK_Y - 50), (1016, DESK_Y - 20)]), -90, 90, fill=(120, 72, 62), width=int(v.s(7)))
    # phone lying flat beside the laptop
    px0, px1 = PHONE
    dr.rounded_rectangle(v.ps([(px0, DESK_Y - 9), (px1, DESK_Y)]), radius=int(v.s(3)), fill=(20, 20, 24))
    if pose.phone:
        dr.rounded_rectangle(v.ps([(px0 + 6, DESK_Y - 10), (px1 - 6, DESK_Y - 6)]), radius=int(v.s(2)), fill=(200, 218, 255))
    # laptop: the base, and the screen turned toward the viewer, or the lid shut flat
    x0, y0, x1, y1 = LAPTOP
    dr.rounded_rectangle(v.ps([(x0 - 22, DESK_Y - 16), (x1 + 16, DESK_Y)]), radius=int(v.s(4)), fill=(64, 68, 80))
    dr.line(v.ps([(x0 - 18, DESK_Y - 15), (x1 + 12, DESK_Y - 15)]), fill=(92, 96, 110), width=max(1, int(v.s(2))))
    if pose.laptop == "open":
        dr.rounded_rectangle(v.ps([(x0, y0), (x1, y1)]), radius=int(v.s(10)), fill=(38, 40, 48))
        bx0, by0, bx1, by1 = (int(c) for c in (*v.p((x0 + 12, y0 + 12)), *v.p((x1 - 12, y1 - 10))))
        if bx1 > bx0 + 4 and by1 > by0 + 4:
            img.paste(_screen_img(bx1 - bx0, by1 - by0, cool, pose.screen), (bx0, by0))
    else:
        dr.rounded_rectangle(v.ps([(x0 - 22, DESK_Y - 28), (x1 + 16, DESK_Y - 15)]), radius=int(v.s(4)), fill=(70, 74, 88))
        if cue == "blink" and (u % 1.06) < 0.53:   # "the cursor still blinks underneath": a thread of light at the seam
            dr.line(v.ps([(x0, DESK_Y - 15), (x0 + 110, DESK_Y - 15)]), fill=cool, width=max(1, int(v.s(3))))


def _glows(img: Image.Image, v: _View, pose: Pose, cool: tuple, u: float, cue: str):
    """Light with a shape: the screen's light falls on the desk in front of it and on the figure's face side; a lit
    phone throws a narrow fan of light straight up. Never a round blob."""
    small = Image.new("L", (img.width // 6, img.height // 6), 0)
    sd = ImageDraw.Draw(small)
    q = lambda pts: [(x / 6, y / 6) for x, y in v.ps(pts)]  # noqa: E731
    x0, y0, x1, y1 = LAPTOP
    if pose.laptop == "open":
        sd.polygon(q([(x0 - 10, y1 + 4), (x1 + 10, y1 + 4), (x1 + 60, DESK_Y + 2), (x0 - 160, DESK_Y + 2)]), fill=70)
        sd.polygon(q([(x0 - 6, y0 + 20), (x0 - 6, y1), (x0 - 300, y1 + 30), (x0 - 300, y0 - 120)]), fill=22)
    if pose.phone:
        px0, px1 = PHONE
        sd.polygon(q([(px0 + 10, DESK_Y - 10), (px1 - 10, DESK_Y - 10), (px1 + 24, DESK_Y - 120), (px0 - 24, DESK_Y - 120)]),
                   fill=44)
    if cue == "blink" and (u % 1.06) < 0.53:
        sd.polygon(q([(x0, DESK_Y - 16), (x0 + 110, DESK_Y - 16), (x0 + 130, DESK_Y - 60), (x0 - 20, DESK_Y - 60)]), fill=60)
    img.paste(cool, (0, 0), small.filter(ImageFilter.GaussianBlur(max(1.0, v.s(14) / 6))).resize(img.size))


# ------------------------------------------------------------------ curves
def _cr(pts, n=10, closed=False):
    """A smooth Catmull-Rom curve through the points (sampled), so a silhouette has no corners where parts meet."""
    P = list(pts)
    if len(P) < 3:
        return P
    if closed:
        P = [P[-1]] + P + [P[0], P[1]]
    else:
        P = [P[0]] + P + [P[-1]]
    out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for k in range(n):
            t = k / n
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * ((2 * p1[j]) + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2
                                    + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3) for j in (0, 1)))
    if not closed:
        out.append(P[-2])
    return out


def _tapered(spine, widths):
    """A limb: a smooth centre line with a width that narrows along it, returned as (outline, left edge, right edge).
    The width changes gradually, so an elbow or a wrist is a soft bend, not a joint."""
    c = _cr(spine, 12)
    n = len(c)
    # widths given at the spine points; spread them along the sampled curve
    seg = max(1, (len(spine) - 1))
    left, right = [], []
    for i, p in enumerate(c):
        f = i / max(1, n - 1) * seg
        j = min(int(f), seg - 1)
        t = f - j
        t = t * t * (3 - 2 * t)
        w = (widths[j] * (1 - t) + widths[j + 1] * t) / 2
        a = c[max(0, i - 1)]
        b = c[min(n - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / L, dx / L
        left.append((p[0] + nx * w, p[1] + ny * w))
        right.append((p[0] - nx * w, p[1] - ny * w))
    # round ends: a half circle from one edge to the other around each end
    def cap(p, q, w0):
        a = math.atan2(p[1] - q[1], p[0] - q[0])           # pointing out of the limb
        return [(p[0] + w0 * math.cos(a + math.pi / 2 - s * math.pi / 8),
                 p[1] + w0 * math.sin(a + math.pi / 2 - s * math.pi / 8)) for s in range(1, 8)]
    end = cap(c[-1], c[-2], widths[-1] / 2)
    start = cap(c[0], c[1], widths[0] / 2)
    return left + end + right[::-1] + start, left, right


# ------------------------------------------------------------------ the figure
SKIN_LIT = (212, 166, 132)
HOODIE_LIT = (88, 110, 150)
HOODIE_DEEP = (46, 60, 88)
INK = (18, 20, 32)            # the one contour colour, drawn at one weight all round the figure


def _T(pose: Pose):
    """Body frame: x toward the desk, y down, origin at the hip; the torso leans about the hip and the shoulders sink
    with `drop`. Points above the waist are pulled back a little as the shoulders drop, so a slump rounds the back."""
    hip = HIP

    def T(x, y):
        k = max(0.0, (-y - 120) / 230.0)                     # 0 at the waist, 1 at the shoulders
        x2 = x - pose.drop * 0.35 * k
        y2 = y + pose.drop * k
        return _rot((hip[0] + x2, hip[1] + y2), hip, pose.lean)
    return T


def _skeleton(pose: Pose):
    """World points of the figure for a pose."""
    T = _T(pose)
    neck_top = T(10, -352)
    head_c = _rot(T(20, -432), neck_top, pose.head)
    return {"shoulder": T(18, -290), "neck_base": T(8, -330), "neck_top": neck_top, "head_c": head_c, "T": T}


def head_point(pose: Pose, local: tuple[float, float]):
    sk = _skeleton(pose)
    hc = sk["head_c"]
    return _rot((hc[0] + local[0], hc[1] + local[1]), hc, pose.lean + pose.head)


# the head in profile, facing right, about its centre: one closed outline from crown to the base of the neck
_HEAD = [(0, -80), (34, -74), (58, -52), (66, -26), (65, -12), (68, -2), (78, 12), (86, 22), (78, 29), (70, 31),
         (71, 41), (67, 46), (70, 53), (64, 60), (66, 70), (58, 80), (40, 86), (22, 88), (16, 104), (18, 150),
         (-34, 150), (-36, 112), (-44, 80), (-62, 44), (-70, 0), (-62, -44), (-36, -72)]
_HAIR = [(-38, -76), (0, -88), (40, -80), (62, -58), (66, -40), (54, -44), (42, -50), (24, -46), (14, -34), (2, -18),
         (-12, -12), (-24, -4), (-40, 24), (-58, 46), (-68, 30), (-74, -6), (-66, -46)]
# the hoodie in profile, back on the left, chest on the right; the hood is folded behind the neck
_TORSO = [(-56, 30), (-68, -30), (-64, -110), (-70, -190), (-76, -250), (-66, -300), (-60, -332), (-44, -358),
          (-16, -366), (6, -352), (20, -340), (42, -330), (62, -306), (76, -250), (78, -180), (76, -110), (72, -40),
          (70, 14), (40, 34), (-10, 36)]


def _arm_spine(pose: Pose, T, R):
    """Shoulder, elbow, wrist and the hand's end for the pose (world)."""
    sh = T(18, -290)
    if pose.arm == "face":
        el = (DESK_X0 + 46, DESK_Y - 18)
        tip = R(72, -4)                     # fingertips on the bridge of the nose
        wr = R(104, 62)
        return sh, el, wr, tip
    if pose.arm == "lap":
        el = (sh[0] + 30, sh[1] + 170)
        wr = (HIP[0] + 92, HIP[1] - 34)            # resting on the thigh, in front of the desk's edge
        return sh, el, wr, (wr[0] + 58, wr[1] + 10)
    el = (sh[0] + 92, sh[1] + 156)
    wr = (604, DESK_Y - 24)
    return sh, el, wr, (wr[0] + 62, wr[1] + 10)


def _hand(wr, tip, kind):
    """A hand as one smooth shape from the wrist to the fingertips, with the thumb tucked along it."""
    ang = math.atan2(tip[1] - wr[1], tip[0] - wr[0])
    L = math.hypot(tip[0] - wr[0], tip[1] - wr[1])
    ca, sa = math.cos(ang), math.sin(ang)
    P = lambda x, y: (wr[0] + (x * L) * ca - y * sa, wr[1] + (x * L) * sa + y * ca)  # noqa: E731
    if kind == "face":   # the back of the hand toward us, fingers up to the bridge of the nose, thumb below it
        outline = [P(0, -16), P(0.3, -22), P(0.6, -22), P(0.84, -15), P(1.0, -7), P(1.03, 3), P(0.92, 11),
                   P(0.66, 18), P(0.48, 26), P(0.3, 30), P(0.14, 24), P(0, 16)]
        knuckle = [P(0.6, -16), P(0.64, 2), P(0.6, 15)]
    else:                # resting: palm down, fingers curled over the edge of what it rests on
        outline = [P(0, -14), P(0.4, -18), P(0.7, -16), P(0.92, -9), P(1.02, 0), P(1.0, 9), P(0.9, 15), P(0.72, 15),
                   P(0.5, 13), P(0.3, 16), P(0.12, 15), P(0, 13)]
        knuckle = [P(0.68, -15), P(0.72, -2), P(0.7, 12)]
    return _cr(outline, 8, closed=True), _cr(knuckle, 6)


def _paint_figure(v: _View, pose: Pose, size, cool, lit_front: bool):
    """The figure as one illustrated shape: returns (colour layer, mask). Parts overlap the way the body does (sleeve
    over chest, collar over neck, hair over head); only the outer silhouette and the arm's edge carry the contour."""
    fig = Image.new("RGB", size, (0, 0, 0))
    m = Image.new("L", size, 0)
    d, md = ImageDraw.Draw(fig), ImageDraw.Draw(m)
    sk = _skeleton(pose)
    T = sk["T"]
    hc = sk["head_c"]
    ang = pose.lean + pose.head
    R = lambda x, y: _rot((hc[0] + x, hc[1] + y), hc, ang)  # noqa: E731
    k = max(1, int(round(v.s(3.2))))           # contour weight on the canvas

    def fill(pts, col, mask=True):
        q = v.ps(pts)
        d.polygon(q, fill=col)
        if mask:
            md.polygon(q, fill=255)

    def line(pts, col, w=None):
        d.line(v.ps(pts), fill=col, width=w or k, joint="curve")

    # thigh, from under the hoodie to the knee behind the desk
    thigh, _, _ = _tapered([(HIP[0] - 20, HIP[1] - 4), (HIP[0] + 120, HIP[1] - 6), (HIP[0] + 280, HIP[1] - 2)], [86, 74, 62])
    fill(thigh, PANTS)
    # head and neck as one outline, then the collar over the base of the neck
    head = _cr([R(x, y) for x, y in _HEAD], 8, closed=True)
    fill(head, SKIN)
    # shade under the jaw and down the neck
    fill(_cr([R(16, 92), R(20, 150), R(-30, 150), R(-28, 104), R(-6, 96)], 6, closed=True), SKIN_SHADE, mask=False)
    # torso and hood: one smooth outline
    torso = _cr([T(x, y) for x, y in _TORSO], 10, closed=True)
    fill(torso, HOODIE)
    # the hood's rim round the neck: one quiet line, no patch
    line(_cr([T(-52, -340), T(-26, -356), T(0, -352), T(22, -340), T(44, -326)], 6), HOODIE_DEEP, max(1, int(v.s(4))))
    # ear
    ear = _cr([R(-6, -8), R(6, -6), R(10, 10), R(4, 24), R(-6, 22)], 6, closed=True)
    fill(ear, SKIN_SHADE, mask=False)
    d.line(v.ps(_cr([R(0, 0), R(4, 10), R(0, 16)], 4)), fill=(132, 94, 74), width=max(1, k - 1))
    # hair over the head
    hair = _cr([R(x, y) for x, y in _HAIR], 8, closed=True)
    fill(hair, HAIR)
    # brow and eye: small marks, never an expression
    ink = (26, 22, 26)
    if pose.eye != "hidden":
        brow_y = -26 if pose.eye == "open" else -22
        line(_cr([R(38, brow_y + 2), R(48, brow_y - 1), R(60, brow_y + 1)], 4), HAIR, max(1, int(v.s(4.2))))
    if pose.eye == "open":
        ex, ey = v.p(R(50, -4))
        r = v.s(4.4)
        d.ellipse((ex - r * 0.8, ey - r, ex + r * 0.8, ey + r), fill=ink)
        line(_cr([R(42, -11), R(50, -12), R(57, -9)], 4), ink, max(1, int(v.s(2.4))))
    elif pose.eye == "tired":
        line(_cr([R(42, -4), R(50, -2), R(57, -3)], 4), ink, max(1, int(v.s(3.2))))
        line(_cr([R(44, 4), R(50, 6), R(55, 5)], 4), SKIN_SHADE, max(1, int(v.s(2.4))))      # a shadow under it
    elif pose.eye == "closed":
        line(_cr([R(42, -4), R(50, 1), R(58, -3)], 4), ink, max(1, int(v.s(3.0))))
    # near arm: the upper sleeve and the forearm as two tapered forms joined by a rounded elbow, filled as one shape
    sh, el, wr, tip = _arm_spine(pose, T, R)
    mid1 = ((sh[0] + el[0]) / 2, (sh[1] + el[1]) / 2)
    mid2 = ((el[0] + wr[0]) / 2, (el[1] + wr[1]) / 2)
    upper, _, _ = _tapered([sh, mid1, el], [66, 54, 46])
    fore, _, _ = _tapered([el, mid2, wr], [46, 42, 36])
    arm_m = Image.new("L", size, 0)
    am = ImageDraw.Draw(arm_m)
    for shape in (upper, fore):
        am.polygon(v.ps(shape), fill=255)
    ex, ey = v.p(el)
    r = v.s(23)
    am.ellipse((ex - r, ey - r, ex + r, ey + r), fill=255)
    col_arm = HOODIE_LIT if lit_front else HOODIE
    fig.paste(col_arm, (0, 0), arm_m)
    m.paste(255, (0, 0), arm_m)
    hand, knuckle = _hand(wr, tip, "face" if pose.arm == "face" else "rest")
    hand_m = Image.new("L", size, 0)
    ImageDraw.Draw(hand_m).polygon(v.ps(hand), fill=255)
    # the arm's own contour, so it reads in front of the body; it fades out toward the shoulder, where the sleeve
    # grows out of the torso instead of being pinned to it
    box = arm_m.getbbox()
    if box:
        kk = k if k % 2 else k + 1
        pad = kk + 2
        bx = (max(0, box[0] - pad), max(0, box[1] - pad), min(size[0], box[2] + pad), min(size[1], box[3] + pad))
        crop = arm_m.crop(bx)
        edge = ImageChops.subtract(crop, crop.filter(ImageFilter.MinFilter(kk)))
        fade = Image.new("L", crop.size, 255)
        sx, sy = v.p(sh)
        rr = v.s(70)
        ImageDraw.Draw(fade).ellipse((sx - rr - bx[0], sy - rr - bx[1], sx + rr - bx[0], sy + rr - bx[1]), fill=0)
        fade = fade.filter(ImageFilter.GaussianBlur(v.s(18)))
        edge = ImageChops.multiply(edge, fade)
        fig.paste(INK, bx[:2], edge)
    fill(hand, SKIN)
    line(knuckle, SKIN_SHADE, max(1, int(v.s(2.4))))
    line(_cr(hand + hand[:1], 1), INK, max(1, k - 1))
    return fig, m, arm_m, hand_m, k


def _shade_and_line(fig: Image.Image, m: Image.Image, arm_m: Image.Image, v: _View, pose: Pose, cool, accent, k: int):
    """Soft form shading, the light of the screen and lamp, and one contour of even weight around the silhouette.
    Done on the figure's own box so it stays cheap."""
    box = m.getbbox()
    if not box:
        return fig, m
    pad = int(v.s(40))
    box = (max(0, box[0] - pad), max(0, box[1] - pad), min(m.width, box[2] + pad), min(m.height, box[3] + pad))
    f, mm, am = fig.crop(box), m.crop(box), arm_m.crop(box)
    lit = pose.lamp or pose.laptop == "open"
    f = Image.blend(f, Image.new("RGB", f.size, (8, 10, 18)), 0.22 if lit else 0.42)
    # form shadow: the back of every form, away from the screen, falls into a soft deeper tone
    off = int(v.s(26))
    back = ImageChops.subtract(mm, ImageChops.offset(mm, -off, 0)).filter(ImageFilter.GaussianBlur(v.s(10)))
    f.paste((22, 28, 46), (0, 0), back.point(lambda a: int(a * 0.45)))
    # under the arm, a soft shadow on the chest
    sh = ImageChops.offset(am, int(v.s(-10)), int(v.s(12))).filter(ImageFilter.GaussianBlur(v.s(8)))
    sh = ImageChops.subtract(ImageChops.multiply(sh, mm), am)
    f.paste((14, 18, 30), (0, 0), sh.point(lambda a: int(a * 0.5)))
    # the screen lights the front edge, the lamp warms it, the window rims the back
    r = max(2, int(v.s(5)))
    front = ImageChops.subtract(mm, ImageChops.offset(mm, -r, 0)).filter(ImageFilter.GaussianBlur(max(1, r // 2)))
    if pose.laptop == "open" or pose.phone:
        f.paste(cool, (0, 0), front.point(lambda a: int(a * 0.6)))
    if pose.lamp:
        f.paste(accent, (0, 0), front.point(lambda a: int(a * 0.18)))
    rim = ImageChops.subtract(mm, ImageChops.offset(mm, r, 0)).filter(ImageFilter.GaussianBlur(max(1, r // 2)))
    f.paste((120, 140, 190), (0, 0), rim.point(lambda a: int(a * 0.22)))
    # one contour round the whole silhouette
    kk = k if k % 2 else k + 1
    inner = mm.filter(ImageFilter.MinFilter(kk))
    edge = ImageChops.subtract(mm, inner)
    f.paste(INK, (0, 0), edge)
    fig.paste(f, box[:2])
    return fig, m


def _cue_layer(img: Image.Image, v: _View, pose: Pose, cue: str, u: float, t_cue: float, cool):
    dr = ImageDraw.Draw(img, "RGBA")
    if cue == "hum":   # the fan's hum: three faint arcs at the back of the laptop, fading in once
        a = int(90 * min(1.0, max(0.0, (u - 0.3) / 0.8)))
        for i, r in enumerate((26, 46, 66)):
            box = v.ps([(890 - r, DESK_Y - 30 - r), (890 + r, DESK_Y - 30 + r)])
            dr.arc(box, -50, 40, fill=(*cool, max(0, a - i * 20)), width=max(1, int(v.s(3))))
    if cue == "exhale":   # the breath leaving on the sigh, once
        k = (u - t_cue) / 1.6
        if 0 <= k <= 1:
            a = int(150 * math.sin(math.pi * k))
            nose = head_point(pose, (88, 24))
            for i in range(3):
                pts = [(nose[0] + 12 + s * 1.6, nose[1] + 10 + i * 14 + s * (0.45 + i * 0.12) + 6 * math.sin(s / 14))
                       for s in range(0, int(30 + 110 * k), 6)]
                if len(pts) > 1:
                    dr.line(v.ps(pts), fill=(210, 220, 240, max(0, a - i * 30)), width=max(1, int(v.s(3))))


@dataclass
class FigureState:
    pose: str
    frame: str
    cue: str
    t_cue: float


def state_at(shot: Shot, u: float, words: list[tuple[str, float]]) -> FigureState:
    """Which pose shows at local time u: the shot's pose, then pose2 from the moment its switch word is spoken."""
    t_switch = _word_time(words, shot.switch) if shot.pose2 else None
    t_cue = _word_time(words, "sigh") if shot.cue == "exhale" else 0.0
    if t_switch is not None and u >= t_switch:
        return FigureState(shot.pose2, "close" if shot.frame == "full" else "full", "none", 0.0)
    return FigureState(shot.pose, shot.frame, shot.cue, t_cue or 0.0)


def _word_time(words, w: str):
    w = (w or "").lower().strip(".,!?")
    for text, t in words:
        if text.lower().strip(".,!?;:") == w:
            return t
    return None


def _pose_at(st: FigureState, u: float) -> Pose:
    p = POSES.get(st.pose, POSES["stare"])[0]
    if st.cue == "exhale":   # the shoulders sink as the breath leaves, from upright to the sigh pose
        k = min(1.0, max(0.0, (u - st.t_cue) / 1.2))
        k = k * k * (3 - 2 * k)
        up = POSES["stare"][0]
        p = Pose(lean=up.lean + (p.lean - up.lean) * k, head=up.head + (p.head - up.head) * k, drop=p.drop * k,
                 arm=p.arm, eye=p.eye, laptop=p.laptop, lamp=p.lamp, phone=p.phone, screen=p.screen)
    return p


@lru_cache(maxsize=2)    # consecutive frames share a state; each entry is ~30 MB, so keep few (OOM on pilot 7)
def _render(W: int, H: int, st_key: tuple, pose: Pose, u_key: float, look_key: tuple) -> Image.Image:
    name, frame, cue, t_cue = st_key
    bg_top, bg_bot, cool, accent = look_key
    head_xy = _skeleton(POSES.get(name, POSES["stare"])[0])["head_c"]
    head_xy = (round(head_xy[0]), round(head_xy[1]))
    v = _View(W, H, frame, head_xy)
    img = _room(W, H, frame, head_xy, pose.laptop, pose.lamp, pose.phone, bg_top, bg_bot, cool, accent).copy()
    fig, m, arm_m, hand_m, k = _paint_figure(v, pose, img.size, cool, pose.laptop == "open" or pose.phone)
    fig, m = _shade_and_line(fig, m, arm_m, v, pose, cool, accent, k)
    # the near arm must sit in front of the desk edge, the thigh behind it: draw the desk, then the figure clipped
    # to the space above the desk's front panel, then the arm again is part of the figure (always in front)
    _desk_layer(img, v, pose, cool, accent, u_key, cue)
    _glows(img, v, pose, cool, u_key, cue)
    panel = Image.new("L", img.size, 255)
    ImageDraw.Draw(panel).polygon(v.ps([(DESK_X0 + 12, DESK_Y + 22), (1300, DESK_Y + 22), (1300, 2100), (DESK_X0 + 12, 2100)]),
                                  fill=0)
    img.paste(fig, (0, 0), ImageChops.multiply(m, panel))
    _cue_layer(img, v, pose, cue, u_key, t_cue, cool)
    return img.resize((img.width // SS, img.height // SS), Image.LANCZOS)


def draw_figure(shot: Shot, u: float, d: float, W: int, H: int, look, words: list[tuple[str, float]], camera_box) -> Image.Image:
    st = state_at(shot, u, words)
    pose = _pose_at(st, u)
    if st.cue in ("exhale", "blink"):
        uq = round(u * 15) / 15
    elif st.cue == "hum":
        uq = round(min(u, 1.2) * 15) / 15        # the arcs fade in, then hold
    else:
        uq = 0.0                                  # a still pose is drawn once
    img = _render(W, H, (st.pose, st.frame, st.cue, round(st.t_cue, 2)), pose, uq,
                  (look.bg_top, look.bg_bottom, look.cool, look.accent))
    box = camera_box(shot.camera, u / max(0.01, d), img.width, img.height, W, H)
    return img.resize((W, H), Image.BICUBIC, box=box)


# ------------------------------------------------------------------ the desk from above, for the phone shots
@lru_cache(maxsize=2)
def desk_top(W: int, H: int, bg_top: tuple, bg_bot: tuple, cool: tuple, accent: tuple) -> Image.Image:
    """The same desk, seen from above as the phone lies on it: the wood, the laptop's corner with its screen lit, the
    mug, and the foot of the moonlit window behind. Flat shapes in the room's colours; light with edges, not blobs."""
    img = Image.new("RGB", (W, H), (0, 0, 0))
    dr = ImageDraw.Draw(img)
    wall = int(H * 0.2)
    grad = Image.linear_gradient("L").resize((W, wall))
    img.paste(Image.composite(Image.new("RGB", (W, wall), bg_bot), Image.new("RGB", (W, wall), bg_top), grad), (0, 0))
    # the bottom of the window: sky, the tops of the buildings across the street, the sash
    wx0, wx1, wy1 = int(W * 0.06), int(W * 0.5), int(H * 0.165)
    sky = Image.linear_gradient("L").resize((wx1 - wx0, wy1))
    img.paste(Image.composite(Image.new("RGB", sky.size, (26, 34, 60)), Image.new("RGB", sky.size, (44, 60, 98)), sky),
              (wx0, 0))
    for bx, bh in ((0.08, 0.07), (0.19, 0.045), (0.29, 0.09), (0.4, 0.06)):
        x0 = int(W * bx)
        dr.rectangle((x0, wy1 - int(H * bh), x0 + int(W * 0.09), wy1), fill=(16, 20, 34))
        dr.rectangle((x0 + int(W * 0.02), wy1 - int(H * bh) + int(H * 0.015), x0 + int(W * 0.035),
                      wy1 - int(H * bh) + int(H * 0.025)), fill=(150, 120, 70))
    dr.line((((wx0 + wx1) // 2, 0), ((wx0 + wx1) // 2, wy1)), fill=(18, 22, 34), width=max(2, W // 90))
    dr.rectangle((wx0, -20, wx1, wy1), outline=(18, 22, 34), width=max(3, W // 60))
    dr.rectangle((wx0 - W // 40, wy1, wx1 + W // 40, wy1 + H // 90), fill=(30, 34, 48))       # the sill
    # the desk: its back edge, then the wood toward us
    wood = Image.linear_gradient("L").resize((W, H - wall))
    img.paste(Image.composite(Image.new("RGB", wood.size, (44, 34, 30)), Image.new("RGB", wood.size, (70, 53, 44)), wood),
              (0, wall))
    dr.line(((0, wall), (W, wall)), fill=(112, 86, 66), width=max(2, H // 400))
    for i, y in enumerate((0.33, 0.47, 0.62, 0.78, 0.9)):
        yy = int(H * y)
        dr.line(((0, yy), (W, yy + int(H * 0.004 * (1 if i % 2 else -1)))), fill=(60, 46, 39), width=max(1, H // 900))
    # the laptop's corner, top right: base and keys, with the screen standing behind it, lit
    lx0, ly0, ly1 = int(W * 0.6), int(H * 0.235), int(H * 0.37)
    dr.rounded_rectangle((lx0, int(H * 0.205), W + 40, ly0), radius=W // 80, fill=(38, 40, 48))
    dr.rectangle((lx0 + W // 60, int(H * 0.209), W + 40, ly0 - H // 300), fill=tuple(int(c * 0.55) for c in cool))
    dr.rounded_rectangle((lx0, ly0, W + 40, ly1), radius=W // 60, fill=(64, 68, 80))
    for r in range(4):
        y = ly0 + int((ly1 - ly0) * (0.18 + r * 0.17))
        for c in range(8):
            x = lx0 + int(W * 0.03) + c * int(W * 0.06)
            dr.rounded_rectangle((x, y, x + int(W * 0.045), y + int((ly1 - ly0) * 0.11)), radius=3, fill=(52, 55, 66))
    # the mug, top left, from above
    mx, my, mr = int(W * 0.15), int(H * 0.3), int(W * 0.075)
    dr.ellipse((mx - mr, my - mr, mx + mr, my + mr), fill=(120, 72, 62))
    dr.ellipse((mx - mr * 0.78, my - mr * 0.78, mx + mr * 0.78, my + mr * 0.78), fill=(44, 26, 22))
    dr.rounded_rectangle((mx + mr - 4, my - mr // 4, mx + int(mr * 1.5), my + mr // 4), radius=mr // 4, outline=(120, 72, 62),
                         width=max(3, mr // 5))
    # light: the screen's cool light falls on the desk in front of the laptop; the lamp warms the right edge
    small = Image.new("L", (W // 4, H // 4), 0)
    sd = ImageDraw.Draw(small)
    sd.polygon([(lx0 / 4, ly1 / 4), (W / 4, ly1 / 4), (W / 4, H * 0.55 / 4), (lx0 * 0.8 / 4, H * 0.48 / 4)], fill=46)
    img.paste(cool, (0, 0), small.filter(ImageFilter.GaussianBlur(W / 60)).resize((W, H)))
    warm = Image.new("L", (W // 4, H // 4), 0)
    ImageDraw.Draw(warm).polygon([(W * 0.8 / 4, 0), (W / 4, 0), (W / 4, H * 0.7 / 4)], fill=34)
    img.paste(accent, (0, 0), warm.filter(ImageFilter.GaussianBlur(W / 30)).resize((W, H)))
    return Image.blend(img, Image.new("RGB", (W, H), (6, 8, 14)), 0.2)
