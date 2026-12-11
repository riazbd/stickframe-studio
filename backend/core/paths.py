"""Filesystem layout and safe path handling.

Every file the API reads or writes must resolve inside one of the allowed roots.
"""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

# ROOT holds code, bundled assets, prompts and the built frontend.
ROOT = Path(os.environ.get("STICKFRAME_ROOT", Path(__file__).resolve().parents[2])).resolve()
# WORK holds everything the app writes (database, projects, renders...). Tests point it at a temp dir.
WORK = Path(os.environ.get("STICKFRAME_WORKDIR", ROOT)).resolve()

DATA_DIR = WORK / "data"
LOG_DIR = WORK / "logs"
PROJECTS_DIR = WORK / "projects"
RENDERS_DIR = WORK / "renders"
EXPORTS_DIR = WORK / "exports"
BACKUPS_DIR = WORK / "backups"
ASSETS_DIR = ROOT / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"
SFX_DIR = ASSETS_DIR / "sfx"
MUSIC_DIR = ASSETS_DIR / "music"
PROMPTS_DIR = ROOT / "prompts"
FRONTEND_DIST = ROOT / "frontend" / "dist"
CACHE_DIR = DATA_DIR / "cache"
TMP_DIR = DATA_DIR / "tmp"
IMPORTS_DIR = DATA_DIR / "imports"

ALLOWED_ROOTS = [PROJECTS_DIR, RENDERS_DIR, EXPORTS_DIR, BACKUPS_DIR, ASSETS_DIR, CACHE_DIR, TMP_DIR, IMPORTS_DIR]

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._ -]+")


class PathSecurityError(ValueError):
    """Raised when a path escapes the allowed directories."""


def ensure_dirs() -> None:
    for d in [DATA_DIR, LOG_DIR, PROJECTS_DIR, RENDERS_DIR, EXPORTS_DIR, BACKUPS_DIR,
              SFX_DIR, MUSIC_DIR, CACHE_DIR, TMP_DIR, IMPORTS_DIR]:
        d.mkdir(parents=True, exist_ok=True)


def safe_filename(name: str, default: str = "file") -> str:
    """Strip anything that could form a path or a reserved name."""
    name = os.path.basename(name or "").strip()
    name = _SAFE_NAME.sub("_", name).strip(" .")
    if not name or name.upper() in {"CON", "PRN", "AUX", "NUL", "COM1", "LPT1"}:
        name = default
    return name[:120]


def resolve_inside(base: Path, *parts: str) -> Path:
    """Join parts onto base and guarantee the result stays inside base."""
    base = base.resolve()
    candidate = base.joinpath(*parts).resolve()
    if candidate != base and base not in candidate.parents:
        raise PathSecurityError(f"Path escapes {base.name}: {'/'.join(parts)}")
    return candidate


def assert_allowed(path: Path | str) -> Path:
    """Verify an absolute path lies inside one of the allowed roots."""
    p = Path(path).resolve()
    for root in ALLOWED_ROOTS:
        r = root.resolve()
        if p == r or r in p.parents:
            return p
    raise PathSecurityError("Access outside StickFrame project directories is not allowed")


def project_dir(project_id: str) -> Path:
    if not re.fullmatch(r"[a-z0-9_-]{6,64}", project_id or ""):
        raise PathSecurityError("Invalid project id")
    d = resolve_inside(PROJECTS_DIR, project_id)
    for sub in ("audio", "audio/narration", "audio/imported", "assets", "captions", "storyboard", "thumbnails", "review"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    return d


def render_dir(project_id: str, job_id: str) -> Path:
    d = resolve_inside(RENDERS_DIR, project_id, job_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def rel_to_root(path: Path | str) -> str:
    """Portable stored form: relative to the work dir, or '@root/...' for bundled files."""
    p = Path(path).resolve()
    try:
        return p.relative_to(WORK).as_posix()
    except ValueError:
        pass
    try:
        return "@root/" + p.relative_to(ROOT).as_posix()
    except ValueError:
        return p.as_posix()


def from_root(rel: str) -> Path:
    """Resolve a stored path (see rel_to_root), enforcing the allowed roots."""
    if rel.startswith("@root/"):
        return assert_allowed(resolve_inside(ROOT, rel[6:]))
    return assert_allowed(resolve_inside(WORK, rel))


def disk_free_bytes(path: Path | None = None) -> int:
    return shutil.disk_usage(path or ROOT).free


def dir_size_bytes(path: Path) -> int:
    total = 0
    if not path.exists():
        return 0
    for p in path.rglob("*"):
        try:
            if p.is_file():
                total += p.stat().st_size
        except OSError:
            pass
    return total
