"""Style registry. There is one engine (owner, 2026-12-12: "We should not have any built style"): the cartoon engine,
whose look follows each story (rendering/mood.py). The retired labels B1, B4 and B9 still resolve to it, so older
projects, storyboards and paintings keep working."""
from __future__ import annotations

from .base_style import StyleDefinition
from .cartoon.style import CartoonStyle

ENGINE = "CARTOON"
_STYLES: dict[str, StyleDefinition] = {ENGINE: CartoonStyle()}
ALIASES = {"B1": ENGINE, "B4": ENGINE, "B9": ENGINE}


def canonical(style_id: str | None) -> str:
    sid = str(style_id or ENGINE)
    return ALIASES.get(sid, sid)


def known(style_id: str | None) -> bool:
    return canonical(style_id) in _STYLES


def get_style(style_id: str | None, variant: str | None = None) -> StyleDefinition:
    try:
        st = _STYLES[canonical(style_id)]
    except KeyError as exc:
        raise ValueError(f"Unknown style '{style_id}'. Available: {', '.join(_STYLES)}") from exc
    return st.with_variant(variant) if variant is not None else st


def style_for(project: dict) -> StyleDefinition:
    """The project's style, set to the project's variant (settings.style_variant)."""
    return get_style(project["style_id"], (project.get("settings") or {}).get("style_variant") or "")


def style_ids() -> list[str]:
    return list(_STYLES)


def all_styles() -> dict[str, StyleDefinition]:
    return dict(_STYLES)
