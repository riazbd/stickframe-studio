"""Snapshot of a style stored with each project (style id, version, configuration)."""
from __future__ import annotations

from pydantic import BaseModel


class StyleSnapshot(BaseModel):
    style_id: str
    style_version: str
    config: dict
    characters: list[str]
    typography: dict
    colors: dict
    quality_requirements: list[str]


def snapshot(style) -> StyleSnapshot:
    cfg = style.config()
    return StyleSnapshot(style_id=cfg["id"], style_version=cfg["version"], config=cfg, characters=list(style.characters()),
                         typography=cfg.get("typography", {}), colors=cfg.get("palette", {}),
                         quality_requirements=cfg.get("quality", []))
