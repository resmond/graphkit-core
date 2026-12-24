"""MWidgets: malleable widgets, as data (no Qt; qt-graphkit D63).

An **MWidget** is a set of items (sliders, choices, toggles, actions, status texts) described by a
**spec**, with values and a layout that last from one run to the next. It is drawn by a host in one
of three shapes: a **card** (standing over the window, as the talk panel does), a **bar** (a row
or a column in a slot of the window: the bottom bar, a strip) or a **menu** (the window's menu
bar). A card shows itself in one of four **states** (``card``): label (rests as one line that says
what matters), peek (opened by itself for a while: the pointer came near, a key, a guide), open
(held open by the person: pinned), expanded (its editor is open). When it opens and recedes is
``graphkit_core.presence`` (D48). A bar is open; it is expanded to edit.

Three layers decide its layout, each over the one below (the owner's design, 2026-12-15):

1. **code**: the spec's own items, in their order;
2. **presentation rules**: the shared defaults, kept in a file beside the code (``Defaults``);
3. **in-presentation layer**: one person's own changes, made while using it (``Store``).

A person with publishing authority may **publish** their changes into the presentation rules.
Items can be moved from one MWidget to another (a bar's action into another bar).

**MPanels** (D69): MWidgets shown as panels on a **desk**, each with a **placement** beside its
state (docked in an area, floating, shrunk), sections that fold, tear out and travel, attention,
tones, and the desk view (zoom and pan): ``mwidget.desk``; their design values and style sheets:
``mwidget.design``.

The controls that stand over the window rest along its **bottom** and open upwards, in an order
that is data (D72): ``mwidget.bottom``.
"""

from graphkit_core.mwidget.authority import Roles, allows, load_roles, roles_path
from graphkit_core.mwidget.card import (
    ASKED,
    CARD,
    EXPANDED,
    LABEL,
    OPEN,
    PEEK,
    card_state,
    kept_state,
    pinned_by,
)
from graphkit_core.mwidget.desk import OPS, Desk, LayoutError, Rect, Section, Surface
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
from graphkit_core.mwidget.state import (
    KEPT_STATES,
    PLACEMENTS,
    STATES,
    Defaults,
    State,
    Store,
)

__all__ = [
    "ASKED",
    "CARD",
    "EXPANDED",
    "LABEL",
    "OPEN",
    "PEEK",
    "card_state",
    "kept_state",
    "pinned_by",
    "KEPT_STATES",
    "OPS",
    "PLACEMENTS",
    "Desk",
    "LayoutError",
    "Rect",
    "Section",
    "Surface",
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
