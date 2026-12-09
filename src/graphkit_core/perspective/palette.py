"""The palette: a finite list of named colours, each with aliases for the roles it plays.

A perspective's colour channels take a ``#rgb`` / ``#rrggbb`` colour, a swatch's name
(``"azure"``) or one of its aliases (``"2nd level - key"``). Names and aliases are resolved to a
colour when a perspective is resolved, so changing a swatch (or moving an alias to another
swatch) changes every rule that names it: a first, small step towards themes. Matching ignores
case and repeated spaces.

The default palette suits a dark canvas with light text. A host may use another one
(``use_palette``), for example from a TOML file:

    [[colors]]
    name = "azure"
    hex = "#3d6c9e"
    aliases = ["2nd level - key"]

The aliases are roles that will be filled in as they are found; a role is meant to sit on one
swatch at a time.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HEX = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


class PaletteError(ValueError):
    pass


@dataclass(frozen=True)
class Swatch:
    name: str
    hex: str
    aliases: tuple[str, ...] = ()
    neutral: bool = False  # drawn in the middle of a colour wheel, not around it


def _key(text: str) -> str:
    return " ".join(text.lower().split())


class Palette:
    def __init__(self, swatches: Iterable[Swatch]) -> None:
        self.swatches: tuple[Swatch, ...] = tuple(swatches)
        self._by: dict[str, Swatch] = {}
        for s in self.swatches:
            if not HEX.match(s.hex):
                raise PaletteError(f"{s.name}: hex '#rgb' or '#rrggbb', not {s.hex!r}")
            for word in (s.name, *s.aliases):
                k = _key(word)
                if k in self._by:
                    raise PaletteError(f"{word!r}: names {self._by[k].name} already")
                self._by[k] = s

    def swatch(self, value: str) -> Swatch | None:
        """The swatch a name or alias names, or None."""
        return self._by.get(_key(value)) if isinstance(value, str) else None

    def hex_of(self, value: str | None) -> str | None:
        """A colour for a channel's value: a ``#hex`` as it is, a name or alias as its swatch's
        colour; None for None or an unknown name."""
        if value is None:
            return None
        if HEX.match(value):
            return value
        s = self.swatch(value)
        return s.hex if s is not None else None

    def accepts(self, value: Any) -> bool:
        return isinstance(value, str) and (bool(HEX.match(value)) or self.swatch(value) is not None)

    @property
    def roles(self) -> list[tuple[str, Swatch]]:
        """Every alias with its swatch, in palette order."""
        return [(a, s) for s in self.swatches for a in s.aliases]

    def to_dict(self) -> dict[str, Any]:
        return {
            "colors": [
                {"name": s.name, "hex": s.hex}
                | ({"aliases": list(s.aliases)} if s.aliases else {})
                | ({"neutral": True} if s.neutral else {})
                for s in self.swatches
            ]
        }


def parse_palette(data: Mapping[str, Any]) -> Palette:
    colors = data.get("colors") if isinstance(data, Mapping) else None
    if not isinstance(colors, list) or not colors:
        raise PaletteError("a palette: [[colors]] tables with name, hex and aliases")
    out = []
    for i, c in enumerate(colors):
        if not isinstance(c, Mapping) or not isinstance(c.get("name"), str):
            raise PaletteError(f"colors[{i}]: a table with name, hex, aliases")
        aliases = c.get("aliases", [])
        if not isinstance(aliases, list) or not all(isinstance(a, str) for a in aliases):
            raise PaletteError(f"colors[{i}].aliases: a list of strings")
        out.append(Swatch(c["name"], str(c.get("hex", "")), tuple(aliases), bool(c.get("neutral"))))
    return Palette(out)


def load_palette(path: str | Path) -> Palette:
    try:
        return parse_palette(tomllib.loads(Path(path).read_text(encoding="utf-8")))
    except tomllib.TOMLDecodeError as exc:
        raise PaletteError(f"{Path(path).name}: not valid TOML: {exc}") from None


# around the wheel in hue order, then the neutrals for its middle
DEFAULT = Palette(
    [
        Swatch("red", "#b8433a"),
        Swatch("vermilion", "#c45a2e"),
        Swatch("orange", "#c47a2c", ("1st level - key",)),
        Swatch("amber", "#c9962a"),
        Swatch("gold", "#b5a22e"),
        Swatch("olive", "#8a9a32"),
        Swatch("lime", "#5f9a3a"),
        Swatch("green", "#3f7f5f", ("3rd level - key",)),
        Swatch("teal", "#2f8a80"),
        Swatch("cyan", "#2f8aa6"),
        Swatch("azure", "#3d6c9e", ("2nd level - key",)),
        Swatch("blue", "#3f55a8"),
        Swatch("indigo", "#5a4aa8"),
        Swatch("violet", "#7a4aa0"),
        Swatch("purple", "#964a8e"),
        Swatch("magenta", "#a8467a"),
        Swatch("signal", "#ffb000", ("highlight",), neutral=True),
        Swatch("ivory", "#d8d2c4", neutral=True),
        Swatch("slate", "#4a5868", ("context",), neutral=True),
        Swatch("grey", "#5c5c5c", ("background",), neutral=True),
        Swatch("charcoal", "#33363b", neutral=True),
    ]
)
_current = DEFAULT


def palette() -> Palette:
    """The palette in use."""
    return _current


def use_palette(p: Palette | None) -> None:
    """Use ``p`` from now on (None: the default)."""
    global _current
    _current = p if p is not None else DEFAULT
