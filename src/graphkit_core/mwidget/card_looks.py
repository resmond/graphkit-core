"""The authoring cards' looks (D67, D69) as design data, without Qt: one table per contrast.

Tuned by hand for contrast (the owner, 2026-12-15: near-white on darker fills, tabs and phantoms
bright at rest), so not drawn from design's roles one by one; they live here beside ``design`` so
a theme can change them in one place and the view (qt-graphkit ``view.authoring``) only reads
them. ``CARD_LOOKS[contrast][part]``: contrast ``strong`` or ``soft``; part ``chosen`` (a chosen
variable's card), ``step``, ``filter``, ``more`` (the offers, as tabs and phantoms), ``mod`` (a
modifier) and ``rim`` (the rim the tabs sit in).
"""

from __future__ import annotations

from dataclasses import dataclass

from graphkit_core.mwidget import design as D


@dataclass(frozen=True)
class CardLook:
    fill: str
    border: str
    text: str
    dashed: bool
    size: float  # point size
    bold: bool
    rest: float = 1.0  # opacity at rest, for the faintest offer (the busiest is opaque)


STRONG = {
    "chosen": CardLook("#2f5f8f", D.colour("dark", "accent-text"), "#ffffff", False, 11, True),
    "step": CardLook("#1c2127", "#a9b4c0", "#f4f6f8", True, 9.5, False, 0.72),
    "filter": CardLook("#1b2a20", "#93c7a0", "#ecf7ef", True, 9.5, False, 0.72),
    "more": CardLook("#1c2127", "#a9b4c0", "#f4f6f8", True, 9.5, True, 0.72),
    "mod": CardLook("#3a3320", "#c9a14a", "#f0dcae", False, 9, False),
    "rim": CardLook("#202a35", "#5d7fa3", "#ffffff", False, 9, False),
}
SOFT = {
    "chosen": CardLook("#34506b", "#7c98b4", "#dde6ee", False, 11, True),
    "step": CardLook("#22272d", "#7d8792", "#c4cad0", True, 9.5, False, 0.5),
    "filter": CardLook("#212b24", "#76967e", "#c4d2c8", True, 9.5, False, 0.5),
    "more": CardLook("#22272d", "#7d8792", "#c4cad0", True, 9.5, True, 0.5),
    "mod": CardLook("#36311f", "#a08443", "#d8c69c", False, 9, False),
    "rim": CardLook("#222a32", "#4d6680", "#dde6ee", False, 9, False),
}
CARD_LOOKS = {"strong": STRONG, "soft": SOFT}
PARTS = tuple(STRONG)
