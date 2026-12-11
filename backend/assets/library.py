"""Asset library: built-in characters/poses per style, bundled fonts with license records,
and user imports (images/audio) that must carry a license declaration before use."""
from __future__ import annotations

import time
from pathlib import Path

from sqlalchemy import select

from ..core.ids import iso, new_id, sha256_file
from ..core.paths import FONTS_DIR, IMPORTS_DIR, rel_to_root, resolve_inside, safe_filename
from ..database.db import session_scope
from ..database.models import Asset, AssetLicense, Character, Pose
from ..rendering.text import FONT_FILES
from ..styles.registry import all_styles

IMPORT_KINDS = {"image": {".png", ".jpg", ".jpeg", ".webp"}, "music": {".wav", ".mp3", ".ogg", ".flac", ".m4a"},
                "sfx": {".wav", ".mp3", ".ogg", ".flac"}}
LICENSES = ["own-work", "CC0", "CC-BY-4.0", "royalty-free-licensed", "public-domain", "other-verified"]
MAX_IMPORT = 60 * 1024 * 1024


def seed_library() -> None:
    with session_scope() as s:
        have_c = {c.id for c in s.execute(select(Character)).scalars()}
        have_p = {p.id for p in s.execute(select(Pose)).scalars()}
        for st in all_styles().values():
            for cid, bible in st.characters().items():
                if cid not in have_c:
                    s.add(Character(id=cid, style_id=st.info.id, name=bible.get("name", cid), version=bible.get("version", 1),
                                    bible=bible, approved=True, builtin=True))
            for pname, pose in st.poses().items():
                pid = f"{st.info.id}:{pname}"
                if pid not in have_p:
                    s.add(Pose(id=pid, style_id=st.info.id, name=pname, data=dict(pose), builtin=True))
        have_a = {a.path for a in s.execute(select(Asset).where(Asset.kind == "font")).scalars()}
        for key, fname in FONT_FILES.items():
            f = FONTS_DIR / fname
            if not f.exists() or rel_to_root(f) in have_a:
                continue
            aid = new_id("ast")
            s.add(Asset(id=aid, project_id=None, kind="font", name=f"{key} ({fname})", path=rel_to_root(f), sha256=sha256_file(f),
                        origin="bundled", meta={"license_file": f"OFL-{Path(fname).stem}.txt"}))
            s.flush()
            s.add(AssetLicense(asset_id=aid, license="SIL OFL 1.1", source="Google Fonts (license text bundled in assets/fonts)",
                               attribution=None, verified=True, notes="License text shipped next to the font file."))


def asset_dict(a: Asset, lic: AssetLicense | None) -> dict:
    return {"id": a.id, "project_id": a.project_id, "kind": a.kind, "name": a.name, "path": a.path, "sha256": a.sha256,
            "origin": a.origin, "meta": a.meta or {}, "created_at": iso(a.created_at),
            "license": {"license": lic.license, "source": lic.source, "attribution": lic.attribution, "verified": lic.verified,
                        "notes": lic.notes} if lic else None}


def list_assets(kind: str | None = None, project_id: str | None = None) -> list[dict]:
    with session_scope() as s:
        stmt = select(Asset).order_by(Asset.created_at.desc())
        if kind:
            stmt = stmt.where(Asset.kind == kind)
        if project_id:
            stmt = stmt.where((Asset.project_id == project_id) | (Asset.project_id.is_(None)))
        out = []
        for a in s.execute(stmt).scalars():
            lic = s.execute(select(AssetLicense).where(AssetLicense.asset_id == a.id).order_by(AssetLicense.id.desc())).scalars().first()
            out.append(asset_dict(a, lic))
        return out


def import_asset(kind: str, filename: str, data: bytes, license_: str, source: str, attribution: str | None,
                 confirm_rights: bool, project_id: str | None = None) -> dict:
    if kind not in IMPORT_KINDS:
        raise ValueError(f"kind must be one of {sorted(IMPORT_KINDS)}")
    ext = Path(filename).suffix.lower()
    if ext not in IMPORT_KINDS[kind]:
        raise ValueError(f"{kind} files must be one of {sorted(IMPORT_KINDS[kind])}")
    if len(data) > MAX_IMPORT:
        raise ValueError("File is larger than 60 MB")
    if license_ not in LICENSES:
        raise ValueError(f"license must be one of {LICENSES}")
    if not confirm_rights:
        raise ValueError("Confirm that you have the rights to use this file in published videos.")
    if license_ in ("CC-BY-4.0",) and not (attribution or "").strip():
        raise ValueError("CC-BY requires an attribution line")
    d = IMPORTS_DIR / kind
    d.mkdir(parents=True, exist_ok=True)
    dst = resolve_inside(d, f"{time.strftime('%Y%m%d-%H%M%S')}_{safe_filename(filename)}")
    dst.write_bytes(data)
    if kind == "image":
        from PIL import Image
        try:
            with Image.open(dst) as im:
                im.verify()
        except Exception as e:  # noqa: BLE001
            dst.unlink(missing_ok=True)
            raise ValueError(f"Not a valid image: {e}") from e
    else:
        from ..audio.audio_io import load_any
        try:
            load_any(dst)[:10]
        except Exception as e:  # noqa: BLE001
            dst.unlink(missing_ok=True)
            raise ValueError(f"Could not decode audio: {e}") from e
    with session_scope() as s:
        a = Asset(id=new_id("ast"), project_id=project_id, kind=kind, name=safe_filename(filename), path=rel_to_root(dst),
                  sha256=sha256_file(dst), origin="imported", meta={"bytes": len(data)})
        s.add(a)
        s.flush()
        lic = AssetLicense(asset_id=a.id, license=license_, source=(source or "")[:1000], attribution=(attribution or None),
                           verified=True, notes="Declared by the user at import (rights confirmed).")
        s.add(lic)
        s.flush()
        return asset_dict(a, lic)
