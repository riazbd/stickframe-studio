"""Phase 0b: the platform knows styles only through the registry and StyleTraits, so a new style needs no edits
outside its own package (plus one registry line)."""
import dataclasses
import re
from pathlib import Path

import pytest

from backend.styles import registry
from backend.styles.base_style import StyleTraits

ROOT = Path(__file__).resolve().parents[1]
STYLE_ID = re.compile(r"""["'][AB][1-9]["']""")


def test_no_hard_coded_style_ids_outside_style_packages():
    hits = []
    for f in (ROOT / "backend").rglob("*.py"):
        rel = f.relative_to(ROOT).as_posix()
        if rel.startswith("backend/styles/"):
            continue
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), start=1):
            if STYLE_ID.search(line) and not line.lstrip().startswith("#"):
                hits.append(f"{rel}:{n}: {line.strip()}")
    for f in (ROOT / "frontend" / "src").rglob("*.ts*"):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), start=1):
            if STYLE_ID.search(line):
                hits.append(f"{f.relative_to(ROOT).as_posix()}:{n}: {line.strip()}")
    assert not hits, "style ids hard-coded outside backend/styles:\n" + "\n".join(hits)


def test_variants_resolve_to_a_known_one():
    b1 = registry.get_style("B1")
    assert b1.with_variant("anything").variant == ""          # a style without variants ignores the setting
    twin = dataclasses.replace(StyleTraits(), variants=(("light", "Light"), ("dark", "Dark")))
    st = registry.get_style("B1").with_variant(None)
    st = type(st)()
    st.traits = twin
    assert st.with_variant("dark").variant == "dark"
    assert st.with_variant("neon").variant == "light"          # unknown -> the first (default) variant
    assert st.with_variant("dark") is not st and st.variant == ""


def test_storyboard_accepts_only_registered_styles():
    from backend.storyboard.schema import Storyboard
    ok = Storyboard.model_validate({"style": "B1", "format": "short", "scenes": []})
    assert ok.style == "B1"
    with pytest.raises(Exception):
        Storyboard.model_validate({"style": "B7", "format": "short", "scenes": []})   # not built yet
    with pytest.raises(Exception):
        Storyboard.model_validate({"style": "../x", "format": "short", "scenes": []})


def test_style_cards_describe_the_platform_traits():
    for sid in registry.style_ids():
        card = registry.get_style(sid).to_card()
        assert card["engine"] in ("code", "model")
        assert {"paper", "ink", "accent"} <= set(card["look"])
        assert card["default_time_of_day"] in ("day", "dusk", "night")
