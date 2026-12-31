"""What a script or an agent may ask of an MWidget, in the shape of the desk's ops (D89): a dict
with ``op``, the ``mwidget`` it is asked of, and ``by``.

**A card** takes what its description says it ``takes``: ``show`` (``to`` a level of showing,
``for_a_moment`` when it is to go back by itself), ``place`` (``to`` a corner), ``zoom`` (``to`` a
number). ``read_ask`` reads one; ``reach`` says which level the card comes to.

**What floats over the work** (kind "floating panel": the scriptpath in the main window) takes
``show``, ``place`` (``to`` two shares of the room), ``zoom`` and ``show through`` (``to`` a
number): ``read_float``.

**A bar or a menu** takes ops on its items (``ITEM_OPS``), each a change to a layout layer
(``change``): the person's own when the person asks, else a layer between the shared rules and the
person's own (``Defaults.shown``), kept in memory only. So the person's own changes stand; an op on
a part of the layout they have changed is refused (``item_refusal``).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from graphkit_core import floating as F
from graphkit_core.components import words as W
from graphkit_core.components.describe import Description
from graphkit_core.components.door import Ask
from graphkit_core.components.engine import Said, Verb
from graphkit_core.components.levels import UNFOLDING, WORDS
from graphkit_core.components.values import refusal
from graphkit_core.mwidget import unfolding as U
from graphkit_core.mwidget.desk import LayoutError
from graphkit_core.mwidget.layout import HOME, Layout, Placed, move_item
from graphkit_core.mwidget.set_by import layout as layers

CARD_OPS = (W.SHOW, W.PLACE, W.ZOOM_TO)
# what a component that floats over the work takes (kind "floating panel"): the four mouse moves
# of ``graphkit_core.floating`` are these asks by the hand, and a script asks in the same way
FLOAT_OPS = (W.SHOW, W.PLACE, W.ZOOM_TO, W.SHOW_THROUGH)
# an op on an item -> what it is called with beside ``item``, and the part of the layout it sets
ITEM_OPS = {
    "move": ("places", "order"),
    "hide": ("", "hidden"),
    "unhide": ("", "hidden"),
    "rename": ("label", "labels"),
    "send": ("to", "away"),
}
RESET = "reset"  # the layer of whoever asks is dropped


def who(op: Mapping[str, Any]) -> str:
    by = op.get("by", W.HAND)
    if by not in W.SET_BY:
        raise LayoutError(f"by is one of {', '.join(W.SET_BY)}")
    return by


def _only(op: Mapping[str, Any], *words: str) -> None:
    more = sorted(set(op) - {"op", "mwidget", "by", *words})
    if more:
        raise LayoutError(f"{op.get('op')}: does not take {', '.join(more)}")


# ---- cards
def read_ask(card: str, d: Description, op: Mapping[str, Any]) -> tuple[Ask, bool]:
    """The ask in an op on a card, and whether it is for a moment."""
    name, by, to = op.get("op"), who(op), op.get("to")
    if name not in d.takes or name not in CARD_OPS:
        can = ", ".join(v for v in CARD_OPS if v in d.takes) or "nothing"
        raise LayoutError(f"{card} does not take {name!r} (it takes {can})")
    if name == W.SHOW:
        _only(op, "to", "for_a_moment")
        to = W.OPEN if to is None else to
        if to not in W.LEVELS:
            raise LayoutError(f"show: to is one of {', '.join(W.LEVELS)}")
        return Ask(name, card, to, by), bool(op.get("for_a_moment", False))
    _only(op, "to")
    if name == W.PLACE:
        if to not in U.CORNERS:
            raise LayoutError(f"place: to is one of {', '.join(U.CORNERS)}")
        return Ask(name, card, to, by), False
    if isinstance(to, bool) or not isinstance(to, int | float) or not math.isfinite(to):
        raise LayoutError("zoom: to is a number")
    return Ask(name, card, max(U.ZOOM_MIN, min(U.ZOOM_MAX, float(to))), by), False


def read_float(name: str, d: Description, op: Mapping[str, Any]) -> Ask:
    """The ask in an op on a component that floats over the work. ``show``: ``to`` a level it has
    (left out: open). ``place``: ``to`` where it is in the room that is left over, as two shares
    from 0 to 1, from the left and from the top. ``zoom``: ``to`` a number. ``show through``:
    ``to`` how much of what lies behind it shows, from 0 to nearly all. ``reset`` is no ask: it
    lets go of all three (``RESET``)."""
    verb, by, to = op.get("op"), who(op), op.get("to")
    if verb not in d.takes or verb not in FLOAT_OPS:
        can = ", ".join(v for v in FLOAT_OPS if v in d.takes) or "nothing"
        raise LayoutError(f"{name} does not take {verb!r} (it takes {can})")
    _only(op, "to")
    if verb == W.SHOW:
        to = W.OPEN if to is None else to
        if to not in d.shows:
            raise LayoutError(f"show: to is one of {', '.join(d.shows)}")
        return Ask(verb, name, to, by)
    if verb == W.PLACE:
        if not isinstance(to, list | tuple) or len(to) != 2 or not all(_number(v) for v in to):
            raise LayoutError("place: to is two shares, from the left and from the top")
        return Ask(verb, name, tuple(min(max(float(v), 0.0), 1.0) for v in to), by)
    if not _number(to):
        raise LayoutError(f"{verb}: to is a number")
    low, high = F.SCALES if verb == W.ZOOM_TO else (0.0, F.CLEAREST)
    return Ask(verb, name, round(min(max(float(to), low), high), 2), by)


def _number(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, int | float) and math.isfinite(value)


def reach(d: Description, level: str, body: Sequence[int] = ()) -> str:
    """The level a card comes to when ``level`` is asked: one it can take, and of the open ones one
    that its body has (``body``: its lowest and highest numbered level; none: it is just open)."""
    level = d.nearest(level)
    if not W.above(level, W.STRIP):
        return level
    if not body:
        return W.OPEN
    said = {n: s.level for n, s in WORDS[UNFOLDING].items()}
    want = next(n for n, word in said.items() if word == level)
    return said[max(body[0], min(body[1], want))]


def number(level: str) -> int:
    """The numbered level of an unfolding body that says ``level``."""
    return next(n for n, s in WORDS[UNFOLDING].items() if s.level == level)


# ---- the items of a bar or a menu
def item_refusal(mwidget: str, own: Layout, op: Mapping[str, Any]) -> Said | None:
    """Why an op on an item may not be made: the person's own layer sets that part already."""
    if op["op"] == RESET:
        return None
    _, part = ITEM_OPS[op["op"]]
    name = part if part in ("order", "hidden") else f"{part}.{op['item']}"
    why = refusal(layers(Layout(), own).get(name), who(op))
    return Said(W.REFUSED, mwidget, why, Verb(op["op"], mwidget, op["item"])) if why else None


def read_item(mwidget: str, op: Mapping[str, Any], placed: Sequence[Placed]) -> dict[str, Any]:
    """An op on an item, checked against the items there are (an item: its ref in ``mwidget``)."""
    name = op.get("op")
    who(op)
    if name == RESET:
        _only(op)
        return dict(op)
    if name not in ITEM_OPS:
        raise LayoutError(
            f"{mwidget} does not take {name!r} (ops: {', '.join((*ITEM_OPS, RESET))})"
        )
    word, _ = ITEM_OPS[name]
    _only(op, "item", *([word] if word else []))
    if op.get("item") not in [p.ref for p in placed]:
        raise LayoutError(f"{mwidget} has no item {op.get('item')!r}")
    if word == "places" and (isinstance(op.get(word), bool) or not isinstance(op.get(word), int)):
        raise LayoutError("move: places is a whole number, less than none for earlier")
    if word in ("label", "to") and not isinstance(op.get(word), str):
        raise LayoutError(f"{name}: {word} is a text")
    return dict(op)


def change(layer: Layout, op: Mapping[str, Any], placed: Sequence[Placed]) -> None:
    """Make the change an item's op asks for in ``layer``; ``placed``: the items as they stand.
    ``send`` is for the layer of the MWidget the item comes from, by its key there."""
    name, ref = op["op"], op["item"]
    at = next(p for p in placed if p.ref == ref)
    if name == "move":
        move_item(layer, [p.ref for p in placed], ref, op["places"])
    elif name in ("hide", "unhide"):
        now = {p.ref for p in placed if p.hidden}
        layer.hidden = sorted(now | {ref} if name == "hide" else now - {ref})
    elif name == "rename":
        if op["label"] and op["label"] != at.item.label:
            layer.labels[ref] = op["label"]
        else:
            layer.labels.pop(ref, None)
    else:
        layer.away[at.item.key] = HOME if op["to"] == at.home else op["to"]
