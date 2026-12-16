"""MWidgets: malleable widgets, as data (no Qt; qt-graphkit D63).

An **MWidget** is a set of items (sliders, choices, toggles, actions, status texts) described by a
**spec**, with values and a layout that last from one run to the next. It is drawn by a host in one
of two shapes: a **card** (standing in a corner of a view) or a **bar** (a row in a slot of the
window: the bottom bar, a strip). A card shows itself in one of four **states**: label (shrunk to
its title and a few words), peek (grown while pointed at, not yet taking input), open (taking
input), expanded (big, in the middle, its layout editable). A bar is open; it is expanded to edit.

Three layers decide its layout, each over the one below (the owner's design, 2026-12-15):

1. **code**: the spec's own items, in their order;
2. **presentation rules**: the shared defaults, kept in a file beside the code (``Defaults``);
3. **in-presentation layer**: one person's own changes, made while using it (``Store``).

A person with publishing authority may **publish** their changes into the presentation rules.
Items can be moved from one MWidget to another (a bar's action into another bar).
"""

from graphkit_core.mwidget.authority import Roles, allows, load_roles, roles_path
from graphkit_core.mwidget.layout import Layout, arranged, effective, move_item
from graphkit_core.mwidget.spec import (
    DIRECTIONS,
    HOLDS,
    KINDS,
    SHAPES,
    Item,
    Spec,
    SpecError,
    load_spec,
    load_specs,
)
from graphkit_core.mwidget.state import KEPT_STATES, STATES, Defaults, State, Store

__all__ = [
    "KEPT_STATES",
    "DIRECTIONS",
    "HOLDS",
    "KINDS",
    "SHAPES",
    "STATES",
    "Defaults",
    "Item",
    "Layout",
    "Roles",
    "Spec",
    "SpecError",
    "State",
    "Store",
    "allows",
    "arranged",
    "effective",
    "load_roles",
    "load_spec",
    "load_specs",
    "move_item",
    "roles_path",
]
