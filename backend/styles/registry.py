"""Style registry. Styles are selected explicitly per project and never mixed in an episode."""
from __future__ import annotations

from .base_style import StyleDefinition
from .b1.style import B1Style
from .b4.style import B4Style
from .b9.style import B9Style

_STYLES: dict[str, StyleDefinition] = {"B1": B1Style(), "B4": B4Style(), "B9": B9Style()}


def get_style(style_id: str, variant: str | None = None) -> StyleDefinition:
    try:
        st = _STYLES[style_id]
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
