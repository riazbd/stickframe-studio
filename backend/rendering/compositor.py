"""Frame compositor: turns a FrameState into pixels through the style interface.

Layer order (back to front):
  background raster (cached, oversize, camera-cropped) -> dynamic background ->
  background props -> main props -> characters -> held props -> foreground props -> fx ->
  lighting (style) -> scene text (screen space) -> captions (screen space) -> post-process.
"""
from __future__ import annotations

import copy
import math
from typing import Callable

import numpy as np
from PIL import Image

try:
    import cv2  # type: ignore
except Exception:  # noqa: BLE001
    cv2 = None

from ..animation.scene_runtime import SceneRuntime
from ..animation.state import FrameState
from ..config.settings import FORMATS
from ..rendering.sketch import seed_of
from ..styles.base_style import RenderContext
from .canvas import Camera, Canvas


class SceneRenderer:
    """Renders frames for one scene. Deterministic for a given (scene, style version, size, t)."""

    def __init__(self, scene: dict, style, fmt: str, out_w: int | None = None, fps: int = 30, scene_start: float = 0.0,
                 speech_env: Callable[[float], float] | None = None, preview: bool = False,
                 mouth: Callable[[float], str] | None = None,
                 caption_drawer: Callable[[Image.Image, float, RenderContext], None] | None = None,
                 draw_texts: bool = True):
        spec = FORMATS[fmt]
        self.fmt = fmt
        self.design_w, self.design_h = spec.width, spec.height
        self.out_w = int(out_w or spec.width)
        self.out_w -= self.out_w % 2
        self.out_h = int(round(self.out_w * self.design_h / self.design_w))
        self.out_h -= self.out_h % 2
        self.fps = fps
        self.scene = copy.deepcopy(scene)
        self.scene.pop("_light_cache", None)
        self.style = style
        self.scene_start = scene_start
        self.preview = preview
        self.caption_drawer = caption_drawer
        self.draw_texts = draw_texts
        self.speech_env = speech_env
        self.mouth = mouth
        # 2.5D: a painted room gets its camera move as a move through the room's depth (depth.py) instead of a flat
        # zoom or pan; the 2D runtime then keeps only the shot framing. Falls back to the flat move when the picture
        # has no clear perspective.
        bgs = self.scene.get("background") or {}
        self._room = None
        self._depth_move: tuple[str, float] | None = None
        self._mv = None
        if getattr(style.traits, "depth_25d", False) and bgs.get("painting") and cv2 is not None:
            cam = dict(self.scene.get("camera") or {})
            self._depth_move = (cam.get("move", "static") or "static", float(cam.get("intensity", 0.06) or 0.06))
            cam["move"] = "shake" if self._depth_move[0] == "shake" else "static"
            self.scene["camera"] = cam
        self.rt = SceneRuntime(self.scene, style, fmt, self.design_w, self.design_h, fps, scene_start, speech_env, mouth)
        self.seed = seed_of(self.scene.get("scene_id", "scene"))
        self._bg: Image.Image | None = None
        self._bg_np: np.ndarray | None = None
        self._bg_zoom = 1.0
        # painted backgrounds (see painting/scene_fit.py): static set pieces hidden, practical lights followed
        self.painted = bool((self.scene.get("background") or {}).get("painting"))
        self._hidden_props: set[str] = set()
        self._dark_np: np.ndarray | None = None
        self._light_shift: tuple[str, float, float] | None = None
        self._primary_base = 1.0
        self._half: dict[int, np.ndarray] = {}
        self._wx = None  # weather layer (rendering/weather.py), built on the first frame

    # ------------------------------------------------------------------ helpers
    def ctx(self, t: float, frame: int) -> RenderContext:
        return RenderContext(self.fmt, self.design_w, self.design_h, self.fps, frame, t, self.scene_start + t, self.seed,
                             self.scene, self.preview)

    def background(self) -> Image.Image:
        if self._bg is None:
            mz = min(2.4, self.rt.max_zoom())
            self._bg_zoom = mz
            bw, bh = int(math.ceil(self.out_w * mz)), int(math.ceil(self.out_h * mz))
            spec = self.scene.get("background", {}) or {}
            bg = None
            if spec.get("painting"):
                from ..painting.service import load_for_render
                if self._depth_move is not None:
                    # the dolly enlarges the near parts of the picture: keep more pixels so they stay sharp
                    mz = min(2.6, mz * 1.25)
                    self._bg_zoom = mz
                    bw, bh = int(math.ceil(self.out_w * mz)), int(math.ceil(self.out_h * mz))
                bg = load_for_render(spec["painting"], bw, bh)
                if bg is not None:
                    bg = self.style.grade_painting(bg, spec, self.ctx(0.0, 0))
                if bg is not None and self._depth_move is not None:
                    from . import depth
                    self._room = depth.find_room(bg, self.design_w, self.design_h)
                if self._room is None and self._depth_move is not None:
                    self._restore_flat_move()
                    mz2 = min(2.4, self.rt.max_zoom())
                    if bg is not None and mz2 > mz + 1e-6:
                        self._bg_zoom = mz2
                        bw, bh = int(math.ceil(self.out_w * mz2)), int(math.ceil(self.out_h * mz2))
                        bg = self.style.grade_painting(load_for_render(spec["painting"], bw, bh), spec,
                                                       self.ctx(0.0, 0))
            elif self._depth_move is not None:
                self._restore_flat_move()
                mz = min(2.4, self.rt.max_zoom())
                self._bg_zoom = mz
                bw, bh = int(math.ceil(self.out_w * mz)), int(math.ceil(self.out_h * mz))
            self.painted = bg is not None
            if bg is None:
                bg = self.style.render_background(spec, bw, bh, self.ctx(0.0, 0))
            self._bg = bg.convert("RGB")
            if cv2 is not None:
                self._bg_np = np.ascontiguousarray(np.asarray(self._bg))
            self.scene["_painted"] = self.painted
            if self.painted:
                self._fit_painting(spec)
        return self._bg

    def _restore_flat_move(self) -> None:
        """No depth for this picture: give the runtime back the scene's own 2D camera move."""
        kind, k = self._depth_move
        self._depth_move = None
        cam = dict(self.scene.get("camera") or {})
        cam["move"], cam["intensity"] = kind, k
        self.scene["camera"] = cam
        self.rt = SceneRuntime(self.scene, self.style, self.fmt, self.design_w, self.design_h, self.fps,
                               self.scene_start, self.speech_env, self.mouth)

    def _depth_frame(self, fs: FrameState, t: float) -> None:
        """Moves everything drawn in world space with the camera's move through the room: a figure, prop or light
        moves and scales like the floor (or surface) under it."""
        from . import depth
        kind, k = self._depth_move
        mv = depth.move_at(kind, k, t / max(1e-3, self.rt.dur))
        self._mv = mv
        room = self._room

        def floor_d(y: float) -> float:
            return max(room.d0, (y - room.vy) / room.R)

        def surf_d(x: float, y: float) -> float:
            return float(room.d(np.float64(x), np.float64(y)))

        def move(x: float, y: float, d: float):
            return mv.point(room, x, y, d)

        shifts: dict[str, tuple[float, float, float]] = {}  # character ref -> (d, x before, y before)
        for c in fs.characters:
            d = floor_d(c.y) if c.grounded else surf_d(c.x, c.y)
            shifts[c.ref] = (d, c.x, c.y)
            x2, y2, sc = move(c.x, c.y, d)
            if c.ik:
                c.ik = {limb: ((move(p[0], p[1], d)[0], move(p[0], p[1], d)[1]), w) for limb, (p, w) in c.ik.items()}
            c.x, c.y, c.scale = x2, y2, c.scale * sc
        for p in fs.props:
            holder = shifts.get((p.held_by or "").partition(".")[0])
            d = holder[0] if holder is not None else floor_d(p.y) if p.layer != "background" else surf_d(p.x, p.y)
            p.x, p.y, sc = move(p.x, p.y, d)
            p.scale *= sc
        for lt in fs.lights:
            if lt.kind == "ambient":
                continue
            lt.x, lt.y, sc = move(lt.x, lt.y, surf_d(lt.x, lt.y))
            lt.radius *= sc
        for f in fs.fx:
            f.x, f.y, sc = move(f.x, f.y, surf_d(f.x, f.y))
            f.size *= sc
        fs.camera = self._frame_follows_move(fs.camera, shifts, fs.characters, move, surf_d)

    def _frame_follows_move(self, camera, shifts, characters, move, surf_d):
        """A framed shot (close, medium) was aimed at where its subject stood before the move through the room. The
        move carries the subject outward and makes it bigger, so the frame moves with it and keeps the size the
        shot planned; otherwise a push plus a close shot frames empty scenery with the person cut off at the edge."""
        cx, cy, z, ox, oy = camera
        if z < 1.05:
            return camera
        seen = [c for c in characters if getattr(c, "opacity", 1.0) > 0.5 and c.ref in shifts]
        if seen:
            subj = min(seen, key=lambda c: abs(shifts[c.ref][1] - cx))
            d = shifts[subj.ref][0]
        else:
            d = surf_d(cx, cy)
        nx, ny, s = move(cx, cy, d)
        z2 = max(1.0, z / max(1.0, s))
        hw, hh = self.design_w / (2 * z2), self.design_h / (2 * z2)
        nx = min(max(nx, hw), self.design_w - hw)
        ny = min(max(ny, hh), self.design_h - hh)
        return (nx, ny, z2, ox, oy)

    def _fit_painting(self, spec: dict) -> None:
        from ..painting import scene_fit
        self._hidden_props = scene_fit.hidden_prop_refs(self.scene)
        if spec.get("time_of_day", "day") == "day" or self._bg_np is None:
            return
        pr = scene_fit.find(self._bg_np)
        if not pr.anchors:
            return
        self._dark_np = pr.dark
        lt = scene_fit.primary_light(self.scene)
        if lt is None:
            return
        a = pr.anchors[0]
        # anchor coordinates are fractions of the oversize raster, which spans the design frame
        self._light_shift = (lt["ref"], a.x * self.design_w - float(lt.get("x", 0.5)) * self.design_w,
                             a.y * self.design_h - float(lt.get("y", 0.3)) * self.design_h)
        self._primary_base = float(lt.get("intensity", 1.0)) or 1.0

    def _bg_view(self, cam: tuple[float, float, float, float, float], arr: np.ndarray | None = None) -> Image.Image:
        bg = self.background()
        src = self._bg_np if arr is None else arr
        if self._room is not None and self._mv is not None and src is not None:
            from . import depth
            mx, my = depth.remap_maps(self._room, self._mv, cam, self.out_w, self.out_h, self.design_w, self.design_h,
                                      src.shape[1], src.shape[0])
            # sampling far down a large raster with bilinear taps aliases: read a half-size copy instead
            ratio = src.shape[1] / (self.out_w * cam[2])
            if ratio > 1.6:
                half = self._half.get(id(src))
                if half is None:
                    half = cv2.resize(src, (src.shape[1] // 2, src.shape[0] // 2), interpolation=cv2.INTER_AREA)
                    self._half[id(src)] = half
                src, mx, my = half, (mx + 0.5) * 0.5 - 0.5, (my + 0.5) * 0.5 - 0.5
            return Image.fromarray(cv2.remap(src, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE))
        cx, cy, z, ox, oy = cam
        W, H = self.design_w, self.design_h
        x0 = cx - (W / 2 + ox) / z
        y0 = cy - (H / 2 + oy) / z
        vw, vh = W / z, H / z
        bs = bg.width / W
        # keep the crop inside the raster (shake can push a few pixels past the edge)
        x0 = min(max(0.0, x0), W - vw)
        y0 = min(max(0.0, y0), H - vh)
        bsy = bg.height / H
        box = (x0 * bs, y0 * bsy, min(bg.width, (x0 + vw) * bs), min(bg.height, (y0 + vh) * bsy))
        if abs(box[2] - box[0] - self.out_w) < 0.5 and abs(box[3] - box[1] - self.out_h) < 0.5:
            ix, iy = int(round(box[0])), int(round(box[1]))
            if src is not None:
                return Image.fromarray(np.ascontiguousarray(src[iy:iy + self.out_h, ix:ix + self.out_w]))
            return bg.crop((ix, iy, ix + self.out_w, iy + self.out_h))
        if src is not None:
            sx = (box[2] - box[0]) / self.out_w
            sy = (box[3] - box[1]) / self.out_h
            # pixel-center aligned affine map from output pixels to background pixels
            M = np.array([[sx, 0, box[0] + 0.5 * sx - 0.5], [0, sy, box[1] + 0.5 * sy - 0.5]], dtype=np.float64)
            flags = (cv2.INTER_AREA if sx > 1.6 else cv2.INTER_LINEAR) | cv2.WARP_INVERSE_MAP
            out = cv2.warpAffine(src, M, (self.out_w, self.out_h), flags=flags, borderMode=cv2.BORDER_REPLICATE)
            return Image.fromarray(out)
        return bg.resize((self.out_w, self.out_h), Image.Resampling.BILINEAR, box=box)

    def _key_light_dir(self, fs: FrameState, lights) -> float:
        best = None
        for lt in lights:
            if lt.intensity <= 0.05 or lt.kind == "ambient":
                continue
            if best is None or lt.intensity * lt.radius > best.intensity * best.radius:
                best = lt
        if best is None:
            return -1.0
        cx = fs.characters[0].x if fs.characters else self.design_w / 2
        return -1.0 if best.x < cx else 1.0

    # ------------------------------------------------------------------ render
    def state(self, t: float, frame: int = 0) -> FrameState:
        return self.rt.frame(t, frame)

    def render(self, t: float, frame: int = 0) -> Image.Image:
        fs = self.rt.frame(t, frame)
        ctx = self.ctx(t, frame)
        self.background()
        if self._light_shift is not None:
            ref, dx, dy = self._light_shift
            for lt in fs.lights:
                if lt.ref == ref:
                    lt.x += dx
                    lt.y += dy
        if self._room is not None:
            self._depth_frame(fs, t)
        look = self.scene.get("treatment") or {}
        if look.get("camera") == "handheld":
            # a hand-held operator: a hair closer, so the frame can drift a few pixels without showing an edge
            from . import treatment
            dx, dy = treatment.camera_offset("handheld", self.scene_start + t, str(look.get("seed") or ""))
            cx, cy, z, ox, oy = fs.camera
            fs.camera = (cx, cy, z * treatment.HANDHELD_ZOOM, ox + dx, oy + dy)
        img = self._bg_view(fs.camera)
        if self.painted:
            fs.props = [p for p in fs.props if p.ref not in self._hidden_props]
        if self._light_shift is not None:
            ref = self._light_shift[0]
            for lt in fs.lights:
                if lt.ref == ref:
                    level = max(0.0, min(1.0, lt.intensity / self._primary_base))
                    if level < 0.985 and self._dark_np is not None:
                        img = Image.blend(img, self._bg_view(fs.camera, self._dark_np), 1.0 - level)
        cam = Camera(*fs.camera)
        cv = Canvas(img, self.design_w, self.design_h, cam)
        style = self.style

        lights = list(fs.lights)
        if hasattr(style, "prop_light"):
            for p in fs.props:
                lt = style.prop_light(p, ctx)
                if lt is not None:
                    lights.append(lt)
        fs.lights = lights
        self.scene["_key_light_dir"] = self._key_light_dir(fs, lights)

        style.draw_background_dynamic(cv, fs, ctx)
        bg_props = [p for p in fs.props if p.layer == "background" and not p.held_by]
        main_props = [p for p in fs.props if p.layer == "main" and not p.held_by]
        held = [p for p in fs.props if p.held_by]
        fg_props = [p for p in fs.props if p.layer == "foreground" and not p.held_by]
        for p in bg_props + main_props:
            if p.opacity > 0.003:
                style.draw_prop(cv, p, ctx)
        for c in fs.characters:
            if c.opacity > 0.003:
                style.draw_character(cv, c, ctx)
        by_ref = {c.ref: c for c in fs.characters}
        for p in held:
            if p.opacity > 0.003:
                style.draw_prop(cv, p, ctx)
                cref, _, limb = p.held_by.partition(".")
                holder = by_ref.get(cref)
                if holder is not None and holder.opacity > 0.003 and hasattr(style, "draw_grip"):
                    style.draw_grip(cv, holder, limb or "f", ctx)
        for p in fg_props:
            if p.opacity > 0.003:
                style.draw_prop(cv, p, ctx)
        style.draw_fx(cv, fs, ctx)
        cv.flush()
        del cv

        img = style.apply_lighting(img, lights, fs, ctx)
        img = self._weather(img).apply(img, t)
        if look.get("grade"):
            from . import treatment
            img = treatment.grade(img, look["grade"])   # the video's colour grade; type and captions keep their colours
        if self.draw_texts:
            for ts in sorted(fs.texts, key=lambda s: s.group):
                style.draw_text(img, ts, ctx)
        if self.caption_drawer is not None:
            self.caption_drawer(img, self.scene_start + t, ctx)
        img = style.post_process(img, ctx)
        if img.mode != "RGB":
            img = img.convert("RGB")
        return img

    def _weather(self, img: Image.Image):
        if self._wx is None or self._wx.w != img.width:
            from . import weather
            gfn = getattr(self.style, "ground_y", None)
            ground = float(gfn(self.fmt)) if callable(gfn) else (0.68 if self.design_h > self.design_w else 0.84)
            ground = float(getattr(self.rt, "ground", ground))  # the painted floor, when the picture was read
            self._wx = weather.for_scene(self.scene, self.style, self.fmt, img.width, img.height, ground)
        return self._wx

    def frames(self, start_frame: int = 0, end_frame: int | None = None):
        """Yields (frame_index, image) for the scene at the configured fps."""
        n = int(round(self.rt.dur * self.fps))
        end = n if end_frame is None else min(n, end_frame)
        for i in range(start_frame, end):
            yield i, self.render(i / self.fps, i)

    @property
    def frame_count(self) -> int:
        return int(round(self.rt.dur * self.fps))
