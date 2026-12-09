"""The palette (D33): named colours with aliases, used by colour channels."""

import pytest

from graphkit_core.model import Graph, Node
from graphkit_core.perspective import parse, resolve
from graphkit_core.perspective.palette import (
    DEFAULT,
    Palette,
    PaletteError,
    Swatch,
    load_palette,
    palette,
    parse_palette,
    use_palette,
)


def test_names_and_aliases_resolve_ignoring_case_and_spaces():
    assert DEFAULT.hex_of("Azure") == "#3d6c9e"
    assert DEFAULT.hex_of("2nd  Level - KEY") == "#3d6c9e"
    assert DEFAULT.hex_of("#abc") == "#abc" and DEFAULT.hex_of("rouge") is None
    assert ("1st level - key", DEFAULT.swatch("orange")) in DEFAULT.roles


def test_a_name_or_alias_is_unique_and_hex_is_checked():
    with pytest.raises(PaletteError, match="already"):
        Palette([Swatch("a", "#111"), Swatch("b", "#222", ("A",))])
    with pytest.raises(PaletteError, match="hex"):
        Palette([Swatch("a", "blue")])


def test_rules_name_palette_colours_and_a_palette_change_follows(tmp_path):
    g = Graph()
    g.add_node(Node("n", "T", "n"))
    p = parse(
        {
            "name": "x",
            "rules": [
                {
                    "match": {},
                    "color": "2nd level - key",
                    "border_color": "signal",
                    "emphasis": "halo",
                }
            ],
        }
    )
    look = resolve(p, g).nodes["n"]
    assert (look.color, look.border_color, look.emphasis) == ("#3d6c9e", "#ffb000", "halo")
    path = tmp_path / "palette.toml"
    path.write_text(
        '[[colors]]\nname = "sea"\nhex = "#106070"\naliases = ["2nd level - key"]\n'
        '[[colors]]\nname = "signal"\nhex = "#ff0000"\n'
    )
    use_palette(load_palette(path))
    try:
        look = resolve(p, g).nodes["n"]
        assert (look.color, look.border_color) == ("#106070", "#ff0000")  # the role moved
    finally:
        use_palette(None)
    assert palette() is DEFAULT
    assert parse_palette(DEFAULT.to_dict()).swatches == DEFAULT.swatches
