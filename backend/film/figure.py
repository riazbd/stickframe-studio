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


POSES: dict[str, tuple[Pose, str]] = {
    # name: (pose, what the shot shows, for the meaning check)
    "listen": (Pose(lean=4, head=-3), "a simply drawn person sitting very still at a desk at night, head turned slightly "
               "toward the open laptop, faint sound lines by the laptop"),
    "sigh": (Pose(lean=14, head=14, drop=26), "a simply drawn person at a desk at night letting out a sigh, shoulders "
             "dropping, faint breath lines leaving the nose"),
    "rub_nose": (Pose(lean=16, head=16, drop=20, arm="face", eye="hidden"), "a simply drawn person at a desk at night, "
                 "elbow on the desk, a hand pressed to the bridge of the nose, head bowed"),
    "ignore_phone": (Pose(lean=9, head=2, phone=True), "a simply drawn person facing an open laptop and not looking at "
                     "the phone lit up on the desk beside them"),
    "stare": (Pose(lean=12, head=0), "a simply drawn person staring at an open laptop at night, face lit by the screen, "
              "still and waiting"),
    "tired": (Pose(lean=18, head=22, drop=30, eye="tired", laptop="shut", lamp=False), "a simply drawn tired person "
              "slumped at a desk in the dark, eyes half shut, the laptop closed with a faint light at its edge"),
    "lean_back": (Pose(lean=-9, head=-4, arm="lap", eye="closed", laptop="shut"), "a simply drawn person leaning back "
                  "in a chair, eyes closed, calm, the laptop shut, a lamp on"),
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


def _skeleton(pose: Pose):
    """World points of the figure for a pose."""
    lean = pose.lean
    hip = HIP
    L = lambda x, y: _rot((hip[0] + x, hip[1] + y + (pose.drop * (abs(y) / 345.0) if y < -150 else 0)), hip, lean)  # noqa: E731
    torso = [L(-62, 8), L(-76, -110), L(-70, -250), L(-50, -314), L(-16, -338), L(24, -334), L(66, -296), L(76, -170),
             L(80, -30), L(70, 14)]
    hood = L(-30, -330)
    shoulder = L(8, -300)
    neck_base = L(4, -330)
    neck_top = L(8, -362)
    head_c = _rot(L(16, -430), neck_top, pose.head)
    return {"torso": torso, "hood": hood, "shoulder": shoulder, "neck_base": neck_base, "neck_top": neck_top,
            "head_c": head_c}


def head_point(pose: Pose, local: tuple[float, float]):
    sk = _skeleton(pose)
    hc = sk["head_c"]
    ang = pose.lean + pose.head
    return _rot((hc[0] + local[0], hc[1] + local[1]), hc, ang)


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
    # chair behind the figure
    dr.rounded_rectangle(v.ps([(170, 1060), (236, 1450)]), radius=int(v.s(22)), fill=(26, 28, 36))
    dr.rectangle(v.ps([(190, 1470), (470, 1505)]), fill=(28, 30, 38))
    dr.rectangle(v.ps([(318, 1505), (338, 1720)]), fill=(22, 24, 30))
    dr.rectangle(v.ps([(220, 1712), (440, 1728)]), fill=(22, 24, 30))
    return img


def _desk_layer(img: Image.Image, v: _View, pose: Pose, cool: tuple, accent: tuple, u: float, cue: str):
    """The desk and what is on it, drawn in front of the figure's legs and behind the near arm."""
    dr = ImageDraw.Draw(img)
    dr.polygon(v.ps([(DESK_X0, DESK_Y), (1300, DESK_Y), (1300, DESK_Y + 22), (DESK_X0, DESK_Y + 22)]), fill=(74, 56, 46))
    dr.polygon(v.ps([(DESK_X0 + 12, DESK_Y + 22), (1300, DESK_Y + 22), (1300, 2100), (DESK_X0 + 12, 2100)]), fill=(40, 31, 29))
    dr.line(v.ps([(DESK_X0, DESK_Y + 1), (1300, DESK_Y + 1)]), fill=(112, 86, 66), width=max(1, int(v.s(3))))
    # lamp
    if True:  # noqa: SIM108 - always on the desk; lit or not
        base = v.ps([(1000, DESK_Y - 12), (1090, DESK_Y)])
        dr.ellipse(base, fill=(34, 34, 40))
        dr.line(v.ps([(1045, DESK_Y - 8), (1070, 1170), (990, 1100)]), fill=(46, 46, 54), width=int(v.s(10)), joint="curve")
        shade = [(1010, 1080), (950, 1150), (1010, 1170)]
        dr.polygon(v.ps(shade), fill=(58, 56, 62))
        if pose.lamp:
            dr.polygon(v.ps([(955, 1152), (1008, 1170), (990, 1176), (960, 1166)]), fill=(255, 222, 160))
    # mug
    dr.rounded_rectangle(v.ps([(900, DESK_Y - 62), (950, DESK_Y)]), radius=int(v.s(8)), fill=(120, 72, 62))
    dr.arc(v.ps([(938, DESK_Y - 52), (968, DESK_Y - 22)]), -90, 90, fill=(120, 72, 62), width=int(v.s(7)))
    # phone lying flat by the near edge
    dr.rectangle(v.ps([(500, DESK_Y - 8), (600, DESK_Y)]), fill=(20, 20, 24))
    if pose.phone:
        dr.rectangle(v.ps([(504, DESK_Y - 9), (596, DESK_Y - 6)]), fill=(190, 210, 255))
    # laptop: base, and the lid open toward the figure or shut flat
    dr.polygon(v.ps([(600, DESK_Y - 14), (880, DESK_Y - 14), (884, DESK_Y), (596, DESK_Y)]), fill=(64, 68, 80))
    if pose.laptop == "open":
        lid = [(874, DESK_Y - 12), (888, DESK_Y - 16), (838, 1050), (822, 1052)]
        dr.polygon(v.ps(lid), fill=(70, 74, 88))
        dr.line(v.ps([(874, DESK_Y - 12), (822, 1052)]), fill=tuple(min(255, int(c * 0.9)) for c in cool),
                width=max(1, int(v.s(3))))
    else:
        dr.polygon(v.ps([(600, DESK_Y - 26), (880, DESK_Y - 26), (880, DESK_Y - 14), (600, DESK_Y - 14)]), fill=(70, 74, 88))
        if cue == "blink" and (u % 1.06) < 0.53:   # "the cursor still blinks underneath": a thread of light at the seam
            dr.line(v.ps([(610, DESK_Y - 14), (700, DESK_Y - 14)]), fill=cool, width=max(1, int(v.s(3))))


def _glows(img: Image.Image, v: _View, pose: Pose, cool: tuple, u: float, cue: str):
    small = Image.new("L", (img.width // 8, img.height // 8), 0)
    sd = ImageDraw.Draw(small)
    if pose.laptop == "open":   # a soft spill of screen light in front of the lid
        x, y = v.p((760, 1200))
        r = v.s(150)
        sd.ellipse(((x - r) / 8, (y - r * 1.3) / 8, (x + r) / 8, (y + r * 1.3) / 8), fill=34)
    if pose.phone:
        x, y = v.p((550, DESK_Y - 30))
        r = v.s(120)
        sd.ellipse(((x - r) / 8, (y - r) / 8, (x + r) / 8, (y + r) / 8), fill=110)
    if cue == "blink" and (u % 1.06) < 0.53:
        x, y = v.p((650, DESK_Y - 14))
        r = v.s(60)
        sd.ellipse(((x - r) / 8, (y - r) / 8, (x + r) / 8, (y + r) / 8), fill=60)
    img.paste(cool, (0, 0), small.filter(ImageFilter.GaussianBlur(10 * v.z)).resize(img.size))


# ------------------------------------------------------------------ the figure
def _figure_mask_and_paint(v: _View, pose: Pose, size) -> tuple[Image.Image, Image.Image]:
    """Returns (figure RGB, mask) on the canvas."""
    fig = Image.new("RGB", size, (0, 0, 0))
    m = Image.new("L", size, 0)
    d, md = ImageDraw.Draw(fig), ImageDraw.Draw(m)
    sk = _skeleton(pose)

    def poly(pts, col):
        q = v.ps(pts)
        d.polygon(q, fill=col)
        md.polygon(q, fill=255)

    def limb(a, b, wdt, col):
        q = v.ps([a, b])
        w = int(v.s(wdt))
        d.line(q, fill=col, width=w)
        md.line(q, fill=255, width=w)
        for x, y in q:
            r = w / 2
            d.ellipse((x - r, y - r, x + r, y + r), fill=col)
            md.ellipse((x - r, y - r, x + r, y + r), fill=255)

    def ell(c, rx, ry, col, ang=0.0, a0=0, a1=360):
        pts = [_rot(p, c, ang) for p in _ellipse_pts(c[0], c[1], rx, ry, a0, a1, 48)]
        poly(pts, col)

    hip = HIP
    # thigh, toward the desk (its far end is hidden by the desk)
    limb((hip[0] + 10, hip[1] - 6), (hip[0] + 230, hip[1] - 2), 64, PANTS)
    # torso and hood
    poly(sk["torso"], HOODIE)
    ell(sk["hood"], 44, 26, HOODIE_SHADE, pose.lean)
    # neck
    nb, nt = sk["neck_base"], sk["neck_top"]
    limb(nb, nt, 50, SKIN_SHADE)
    # head: skull, jaw, nose, ear, hair
    hc = sk["head_c"]
    ang = pose.lean + pose.head
    R = lambda x, y: _rot((hc[0] + x, hc[1] + y), hc, ang)  # noqa: E731
    skull = [_rot(p, hc, ang) for p in _ellipse_pts(hc[0], hc[1], 64, 76, 0, 360, 60)]
    poly(skull, SKIN)
    poly([R(30, 40), R(56, 40), R(44, 70), R(16, 80), R(-10, 70)], SKIN)          # jaw and chin
    poly([R(56, -8), R(80, 14), R(58, 22)], SKIN)                                   # nose
    ell(R(-10, 6), 11, 17, SKIN_SHADE, ang)                                          # ear
    hair = [_rot(p, hc, ang) for p in _ellipse_pts(hc[0], hc[1] - 4, 70, 82, -64, -230, 40)]
    hair += [R(-58, 36), R(-40, 30), R(-24, -16), R(10, -40), R(40, -52)]
    poly(hair, HAIR)
    # eye: a mark, never an expression
    ex, ey = R(36, -2)
    if pose.eye == "open":
        r = v.s(5.5)
        d.ellipse((ex - r, ey - r, ex + r, ey + r), fill=(28, 24, 26))
    elif pose.eye == "tired":
        a, b = v.p(R(28, 0)), v.p(R(44, 2))
        d.line((a, b), fill=(28, 24, 26), width=int(v.s(5)))
        a, b = v.p(R(26, -6)), v.p(R(46, -4))
        d.line((a, b), fill=SKIN_SHADE, width=int(v.s(4)))      # a heavy lid above it
    elif pose.eye == "closed":
        d.arc(v.ps([R(26, -8), R(46, 6)]), 20, 160, fill=(28, 24, 26), width=int(v.s(4)))
    # near arm
    sh = sk["shoulder"]
    if pose.arm == "desk":
        el = (sh[0] + 34, sh[1] + 176)
        hand = (622, DESK_Y - 22)
    elif pose.arm == "face":
        el = (DESK_X0 + 36, DESK_Y - 22)
        hand = R(62, -24)
    else:   # lap
        el = (sh[0] - 6, sh[1] + 186)
        hand = (hip[0] + 110, hip[1] - 40)
    limb(sh, el, 46, HOODIE_SHADE)
    limb(el, hand, 40, HOODIE)
    if pose.arm == "face":
        ell(hand, 20, 26, SKIN, ang + 20)
        ell(R(66, -34), 9, 18, SKIN, ang - 10)   # fingertips on the bridge of the nose
    else:
        ell(hand, 22, 15, SKIN, 10 if pose.arm == "desk" else 0)
    return fig, m


def _light_figure(img: Image.Image, fig: Image.Image, m: Image.Image, v: _View, pose: Pose, cool, accent):
    """Night: the figure is darker than its flat colours; the screen and lamp light its front edge, the window its back."""
    fig = Image.blend(fig, Image.new("RGB", fig.size, (8, 10, 18)), 0.28 if (pose.lamp or pose.laptop == "open") else 0.48)
    k = max(2, int(v.s(4)))
    right = ImageChops.subtract(m, ImageChops.offset(m, -k, 0))
    left = ImageChops.subtract(m, ImageChops.offset(m, k, 0))
    if pose.laptop == "open" or pose.phone:
        fig.paste(cool, (0, 0), right.point(lambda a: a * 0.55))
    if pose.lamp:
        fig.paste(accent, (0, 0), ImageChops.subtract(m, ImageChops.offset(m, -k * 2, 0)).point(lambda a: a * 0.22))
    fig.paste((120, 140, 190), (0, 0), left.point(lambda a: a * 0.18))
    img.paste(fig, (0, 0), m)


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
            nose = head_point(pose, (80, 14))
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
                 arm=p.arm, eye=p.eye, laptop=p.laptop, lamp=p.lamp, phone=p.phone)
    return p


@lru_cache(maxsize=2)    # consecutive frames share a state; each entry is ~30 MB, so keep few (OOM on pilot 7)
def _render(W: int, H: int, st_key: tuple, pose: Pose, u_key: float, look_key: tuple) -> Image.Image:
    name, frame, cue, t_cue = st_key
    bg_top, bg_bot, cool, accent = look_key
    head_xy = _skeleton(POSES.get(name, POSES["stare"])[0])["head_c"]
    head_xy = (round(head_xy[0]), round(head_xy[1]))
    v = _View(W, H, frame, head_xy)
    img = _room(W, H, frame, head_xy, pose.laptop, pose.lamp, pose.phone, bg_top, bg_bot, cool, accent).copy()
    fig, m = _figure_mask_and_paint(v, pose, img.size)
    # the near arm must sit in front of the desk edge, the thigh behind it: draw the desk, then the figure clipped
    # to the space above the desk's front panel, then the arm again is part of the figure (always in front)
    _desk_layer(img, v, pose, cool, accent, u_key, cue)
    _glows(img, v, pose, cool, u_key, cue)
    panel = Image.new("L", img.size, 255)
    ImageDraw.Draw(panel).polygon(v.ps([(DESK_X0 + 12, DESK_Y + 22), (1300, DESK_Y + 22), (1300, 2100), (DESK_X0 + 12, 2100)]),
                                  fill=0)
    _light_figure(img, fig, ImageChops.multiply(m, panel), v, pose, cool, accent)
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
