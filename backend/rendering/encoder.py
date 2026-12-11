"""FFmpeg integration: discovery, frame-pipe encoding, segment concat, audio mux, probing.

FFmpeg is invoked with argument lists (never a shell string) and only on paths inside the
project's allowed directories.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

from ..core.logging_setup import get_logger
from ..core.paths import ROOT

log = get_logger("encoder")

_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class FFmpegError(RuntimeError):
    pass


def _candidates(name: str) -> list[str]:
    exe = name + (".exe" if os.name == "nt" else "")
    out = []
    env = os.environ.get("STICKFRAME_FFMPEG_DIR")
    if env:
        out.append(str(Path(env) / exe))
    out.append(str(ROOT / "tools" / "ffmpeg" / "bin" / exe))
    out.append(str(ROOT / "tools" / "ffmpeg" / exe))
    found = shutil.which(name)
    if found:
        out.append(found)
    if os.name == "nt":
        # winget's per-user package folder (not always on PATH for already-open shells)
        base = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
        if base.is_dir():
            for d in sorted(base.glob("*FFmpeg*"), reverse=True):
                out.extend(str(p) for p in d.glob(f"*/bin/{exe}"))
        links = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / exe
        out.append(str(links))
    return out


_cache: dict[str, str | None] = {}


def find_tool(name: str) -> str | None:
    if name in _cache:
        return _cache[name]
    for c in _candidates(name):
        if c and Path(c).is_file():
            _cache[name] = c
            return c
    _cache[name] = None
    return None


def ffmpeg() -> str:
    p = find_tool("ffmpeg")
    if not p:
        raise FFmpegError("FFmpeg was not found. Install it (see INSTALLATION.md) or set STICKFRAME_FFMPEG_DIR.")
    return p


def ffprobe() -> str:
    p = find_tool("ffprobe")
    if not p:
        raise FFmpegError("ffprobe was not found next to FFmpeg.")
    return p


def run(args: list[str], timeout: float | None = 3600, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(args, capture_output=True, timeout=timeout, creationflags=_CREATE_NO_WINDOW)
    if check and proc.returncode != 0:
        tail = proc.stderr.decode("utf-8", "replace")[-1500:]
        raise FFmpegError(f"{Path(args[0]).name} failed ({proc.returncode}): {tail}")
    return proc


def version() -> str | None:
    try:
        out = run([ffmpeg(), "-hide_banner", "-version"], timeout=20).stdout.decode("utf-8", "replace")
        return out.splitlines()[0] if out else None
    except Exception:  # noqa: BLE001
        return None


def has_encoder(name: str) -> bool:
    try:
        out = run([ffmpeg(), "-hide_banner", "-encoders"], timeout=20).stdout.decode("utf-8", "replace")
        return f" {name} " in out
    except Exception:  # noqa: BLE001
        return False


@dataclass
class VideoParams:
    width: int
    height: int
    fps: int = 30
    crf: int = 20
    preset: str = "veryfast"
    threads: int = 0


class FrameEncoder:
    """Pipes RGB frames into ffmpeg -> H.264 yuv420p MP4 (no audio)."""

    def __init__(self, out_path: Path, p: VideoParams):
        self.out_path = Path(out_path)
        self.p = p
        self.out_path.parent.mkdir(parents=True, exist_ok=True)
        args = [ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{p.width}x{p.height}", "-r", str(p.fps), "-i", "pipe:0",
                "-an", "-c:v", "libx264", "-preset", p.preset, "-crf", str(p.crf), "-pix_fmt", "yuv420p",
                "-profile:v", "high", "-level", "4.1" if p.width * p.height <= 1920 * 1088 else "5.1",
                "-g", str(p.fps * 2), "-bf", "2", "-r", str(p.fps), "-video_track_timescale", str(p.fps * 1000)]
        if p.threads:
            args += ["-threads", str(p.threads)]
        args += ["-movflags", "+faststart", str(self.out_path)]
        self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                     creationflags=_CREATE_NO_WINDOW)
        self._err = bytearray()
        self._t = threading.Thread(target=self._drain, daemon=True)
        self._t.start()
        self.frames = 0

    def _drain(self) -> None:
        assert self.proc.stderr
        for chunk in iter(lambda: self.proc.stderr.read(4096), b""):
            self._err.extend(chunk)

    def write(self, img) -> None:
        if img.size != (self.p.width, self.p.height):
            raise FFmpegError(f"frame size {img.size} != {(self.p.width, self.p.height)}")
        try:
            assert self.proc.stdin
            self.proc.stdin.write(img.tobytes())
        except (BrokenPipeError, OSError) as e:
            raise FFmpegError(f"ffmpeg closed the pipe: {self._err.decode('utf-8', 'replace')[-800:]}") from e
        self.frames += 1

    def close(self) -> None:
        if self.proc.stdin and not self.proc.stdin.closed:
            self.proc.stdin.close()
        rc = self.proc.wait(timeout=600)
        self._t.join(timeout=5)
        if rc != 0:
            raise FFmpegError(f"ffmpeg exited {rc}: {self._err.decode('utf-8', 'replace')[-800:]}")

    def abort(self) -> None:
        try:
            if self.proc.stdin and not self.proc.stdin.closed:
                self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.kill()
        except OSError:
            pass
        self.proc.wait(timeout=30)
        try:
            self.out_path.unlink(missing_ok=True)  # never leave a half-written segment behind
        except OSError:
            pass
        try:
            self.out_path.unlink(missing_ok=True)
        except OSError:
            pass


def concat_segments(segments: list[Path], out_path: Path) -> None:
    """Stream-copy concat of identically encoded segments."""
    out_path = Path(out_path)
    lst = out_path.with_suffix(".concat.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for s in segments:
            f.write("file '" + str(Path(s).resolve()).replace("\\", "/").replace("'", "'\\''") + "'\n")
    try:
        run([ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
             "-c", "copy", "-movflags", "+faststart", str(out_path)])
    finally:
        lst.unlink(missing_ok=True)


def mux(video: Path, audio: Path | None, out_path: Path, bitrate: str = "192k", duration: float | None = None) -> None:
    args = [ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(video)]
    if audio:
        args += ["-i", str(audio), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", bitrate,
                 "-ar", "48000", "-ac", "2"]
    else:
        args += ["-c:v", "copy"]
    if duration:
        args += ["-t", f"{duration:.3f}"]
    args += ["-movflags", "+faststart", str(out_path)]
    run(args)


def probe(path: Path) -> dict:
    out = run([ffprobe(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)], timeout=120)
    return json.loads(out.stdout.decode("utf-8", "replace"))


def probe_summary(path: Path) -> dict:
    d = probe(path)
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in d.get("streams", []) if s.get("codec_type") == "audio"), None)
    fr = None
    if v and v.get("avg_frame_rate") and v["avg_frame_rate"] != "0/0":
        n, _, dd = v["avg_frame_rate"].partition("/")
        fr = float(n) / float(dd or 1)
    return {
        "duration": float(d.get("format", {}).get("duration", 0) or 0),
        "size_bytes": int(d.get("format", {}).get("size", 0) or 0),
        "format": d.get("format", {}).get("format_name"),
        "video": {"codec": v.get("codec_name"), "profile": v.get("profile"), "width": v.get("width"), "height": v.get("height"),
                  "pix_fmt": v.get("pix_fmt"), "fps": round(fr, 3) if fr else None, "frames": int(v.get("nb_frames", 0) or 0),
                  "duration": float(v.get("duration", 0) or 0)} if v else None,
        "audio": {"codec": a.get("codec_name"), "sample_rate": int(a.get("sample_rate", 0) or 0), "channels": a.get("channels"),
                  "duration": float(a.get("duration", 0) or 0), "bit_rate": int(a.get("bit_rate", 0) or 0)} if a else None,
    }


def extract_frame(video: Path, t: float, out_png: Path, width: int | None = None) -> Path:
    args = [ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{max(0.0, t):.3f}", "-i", str(video), "-frames:v", "1"]
    if width:
        args += ["-vf", f"scale={width}:-2"]
    args += [str(out_png)]
    run(args, timeout=120)
    return out_png


def detect(video: Path, kind: str) -> list[dict]:
    """Run blackdetect / freezedetect / silencedetect and parse intervals."""
    if kind == "black":
        flt = ["-vf", "blackdetect=d=0.5:pix_th=0.06", "-an"]
        key = "black_"
    elif kind == "freeze":
        flt = ["-vf", "freezedetect=n=0.0008:d=3.2", "-an"]
        key = "freeze_"
    elif kind == "silence":
        flt = ["-af", "silencedetect=n=-50dB:d=1.5", "-vn"]
        key = "silence_"
    else:
        raise ValueError(kind)
    proc = run([ffmpeg(), "-hide_banner", "-nostats", "-i", str(video), *flt, "-f", "null", "-"], timeout=3600, check=False)
    text = proc.stderr.decode("utf-8", "replace")
    # blackdetect: "black_start:0 black_end:2.5 black_duration:2.5"
    # freezedetect: "lavfi.freezedetect.freeze_start: 3.2" ... "freeze_end: 7.2" (separate lines)
    # silencedetect: "silence_start: 1.2" then "silence_end: 5.6 | silence_duration: 4.4"
    events: list[dict] = []
    cur: dict | None = None
    for m in re.finditer(rf"{key}(start|end|duration)\s*:\s*(-?[0-9.]+)", text):
        k, val = m.group(1), float(m.group(2))
        if k == "start":
            if cur is not None:
                events.append(cur)
            cur = {"start": val}
        elif cur is not None:
            cur[k] = val
            if k == "end" and kind == "silence":
                pass
    if cur is not None:
        if "end" not in cur:
            cur["end"] = None  # runs to the end of the file
        events.append(cur)
    return events