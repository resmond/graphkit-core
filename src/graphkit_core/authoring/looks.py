"""How offered and chosen nodes look by their label (qt-graphkit D67): Mermaid-like outlines.

A phantom is drawn in its label's outline (the D65 outline channel), so its shape says what kind
of thing it would bring in: a pill runs (functions), a cylinder is kept somewhere (files), a
hexagon comes from outside, a slanted box holds a value (fields), a box with a header band is a
kind of thing (classes). Data, open to change (the surveyor's B6).
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

FAMILIES: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "box": ("Class", "PyClass", "Type", "Enum", "Namespace"),
        "pill": ("Function", "PyFunc"),
        "cylinder": ("File", "Module", "PyModule"),
        "hexagon": ("External", "PyExternal"),
        "slanted": ("Field", "Variable", "PyField"),
    }
)
HEADER_BAND = ("box",)  # outlines drawn with a header band, as a class box in a diagram


def outline_of(label: str, families: Mapping[str, tuple[str, ...]] = FAMILIES) -> str:
    """The outline for ``label`` (a rounded box when no family has it)."""
    for outline, labels in families.items():
        if label in labels:
            return outline
    return "box"
