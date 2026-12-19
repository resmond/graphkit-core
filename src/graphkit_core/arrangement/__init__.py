"""Arrangements: one layered graph shown flat, as a meld of two layers, or as a stack of planes in
space, all from one set of places (no Qt; qt-graphkit D70, provisional).

From the 3D drafts (stack-and-meld, layers-in-space, focus-stage, layer-walk), promoted for what
they show in 2D as much as in 3D: look at something this way, then that way, change how it is
aligned, look again.

- ``layered``: the graph: elements on layers, links from what is derived to its source.
- ``places``: one set of places for every arrangement; melds (stacked, woven); moves carried back.
- ``focus``: a node's own lines through every layer; what is not shown, counted.
- ``steps``: the kind of step decides the move (slide or turn); the way back.
- ``arrange``: the arrangements, which may be offered (``stack`` can be switched off), the state
  and its log.
- ``camera``: a stack's camera and picking, for any painter.
- ``painter``: the painter contract.
- ``tools``: the arrangement tools for models.
"""

from graphkit_core.arrangement.arrange import (
    ARRANGEMENTS,
    FLAT,
    MELD,
    MODEL,
    PERSON,
    STACK,
    Arranger,
    Asked,
    Shown,
    available,
    why_not_stack,
)
from graphkit_core.arrangement.camera import StackCamera
from graphkit_core.arrangement.focus import Capped, OwnLines, capped, own_lines
from graphkit_core.arrangement.layered import Element, Layered, LayeredError, Link
from graphkit_core.arrangement.painter import Painter, PlaneLine
from graphkit_core.arrangement.places import STACKED, STYLES, WOVEN, Places, Sizes
from graphkit_core.arrangement.steps import SLIDE, TURN, Step, WayBack, step_kind

__all__ = [
    "ARRANGEMENTS",
    "FLAT",
    "MELD",
    "MODEL",
    "PERSON",
    "SLIDE",
    "STACK",
    "STACKED",
    "STYLES",
    "TURN",
    "WOVEN",
    "Arranger",
    "Asked",
    "Capped",
    "Element",
    "Layered",
    "LayeredError",
    "Link",
    "OwnLines",
    "Painter",
    "Places",
    "PlaneLine",
    "Shown",
    "Sizes",
    "StackCamera",
    "Step",
    "WayBack",
    "available",
    "capped",
    "own_lines",
    "step_kind",
    "why_not_stack",
]
