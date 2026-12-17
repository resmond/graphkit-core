"""What an edge's label says and when it shows (qt-graphkit D37). No UI toolkit.

Labels are off by default: a view shows one when the pipe is hovered or selected, or when it
is zoomed in to ``SHOW_AT_SCALE`` or more. Some are always shown, because the label is the
point:

- a pipe that carries several edges (between the same two ports): their count, ``×3``, and
  their type when they share one;
- an edge with a ``label`` property (a walk step's relationship and class, a branch's
  condition), which says it outright;
- an edge whose type's style says ``label = "always"``.

An edge whose type's style says ``label = "never"`` has none (a chain whose direction says
it all). Otherwise the label is the edge type's title.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from graphkit_core.model.graph import Edge
from graphkit_core.model.types import TypeRegistry

SHOW_AT_SCALE = 0.9  # a view this close (1 = the scene's own size) shows every label
# D65: zoomed out further than this, the words on lines go (even those always shown), unless
# the line is hovered or selected; zoomed in this far, a node's note shows (a selected one's
# always does)
WORDS_FROM_SCALE = 0.6
NOTE_AT_SCALE = 1.5


@dataclass(frozen=True)
class EdgeLabel:
    text: str
    always: bool = False  # shown whatever the zoom, hover or selection


def edge_label(edges: Sequence[Edge], types: TypeRegistry | None = None) -> EdgeLabel:
    """The label of a pipe drawing ``edges`` (one or more, the same two ports)."""
    types = types or TypeRegistry()
    if not edges:
        return EdgeLabel("")
    kinds = sorted({e.type for e in edges})
    if len(edges) > 1:
        title = types.edge_type(kinds[0]).title if len(kinds) == 1 else ""
        return EdgeLabel(f"×{len(edges)} {title}".rstrip(), always=True)
    e = edges[0]
    said = e.properties.get("label")
    if said:
        return EdgeLabel(str(said), always=True)
    t = types.edge_type(e.type)
    when = t.style.get("label")
    if when == "never":
        return EdgeLabel("")
    return EdgeLabel(t.title, always=when == "always")
