"""The kinds of component a window is built from, each described once (qt-graphkit D88, D89).

A kind says what is so of every component of its sort, in a description's words
(``components.describe``). **Built on another, it says "as X, but":** its ``of`` names the kind it
is like and ``but`` holds only what differs, so a change to the resting card reaches the talk panel
too. A component's own spec then says only where it differs from its kind (``spec.load_spec``; the
block ``describes`` may name one: ``{as: asked card}``).

``traits`` gives the description of a card in the words ``presence`` runs on: what wakes it, after
how long it goes back, and whether the pointer on it holds it open.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace
from typing import Any

from graphkit_core import presence
from graphkit_core.components import words as W
from graphkit_core.components.describe import Description
from graphkit_core.see_through import LEAVES, RESTS

# what wakes a panel (``presence``), in the description's words for what it opens on
OPENS_ON = {
    presence.POINTER: W.ON_POINTER,
    presence.KEY: W.ON_KEY,
    presence.CLICK: W.ON_PRESS,
    presence.GUIDE: W.ON_SCRIPT,
}
_TOOL = presence.TYPES["tool"]  # a card is used for a moment, beside the work
# the verbs every panel takes: the desk's ops are the same for all (show and hide; dock, float,
# shrink and grow; move; size and split; raise; attention)
PANEL_TAKES = (W.SHOW, W.ATTEND, W.RAISE, W.PLACE, W.STAND, W.SIZE_TO)


@dataclass(frozen=True)
class Kind:
    name: str
    says: str  # what sort of thing it is, in a few words
    but: Mapping[str, Any] = field(default_factory=dict, hash=False)  # what differs from ``of``
    of: str = ""  # the kind it is built on; "": on what holds without a description

    def __post_init__(self) -> None:
        unknown = sorted(set(self.but) - {f.name for f in fields(Description)})
        if unknown:
            raise ValueError(f"{self.name}: {unknown} is not in a description")


COMPONENT_KINDS: dict[str, Kind] = {
    k.name: k
    for k in (
        # ---- the three shapes of a spec
        Kind(
            "card",
            "over the window; it rests as its label, and opens for a moment or until let go",
            {
                "shows": (W.HIDDEN, W.STRIP, W.OPEN, W.FULL),  # no card, its label, open, editor
                "starts": W.STRIP,
                "stands": (W.FLOATING,),
                "opens_on": tuple(
                    w for w in W.OPENS_ON if w in {OPENS_ON[x] for x in _TOOL.wakes_by}
                ),
                "goes_back_after": _TOOL.recedes_after,
                "takes": (W.SHOW,),
            },
        ),
        Kind(
            "bar",
            "a row or a column of items along an edge",
            {"role": "toolbar", "starts": W.OPEN, "stands": (W.DOCKED,)},
        ),
        Kind("menu", "a window's menu bar", {"role": "menubar"}, of="bar"),
        # ---- a panel: a component that stands on the desk (``mwidget.desk``)
        Kind(
            "panel",
            "on the desk, docked at its side or floating over it; it stays as it is until closed",
            {
                "shows": (W.HIDDEN, W.SMALL, W.OPEN),  # not shown, shrunk, shown
                "starts": W.OPEN,
                "stands": (W.DOCKED, W.FLOATING),  # the way it stands at the start comes first
                "takes": PANEL_TAKES,
            },
        ),
        # ---- cards
        Kind(
            "asked card",
            "a card that opens only when asked: a passing pointer must not open it (D72)",
            {"opens_on": (W.ON_KEY, W.ON_PRESS, W.ON_SCRIPT)},
            of="card",
        ),
        Kind(
            "talk card",
            "the talk panel: its label says what is on",
            {
                "at": "bottom-right",  # it is home there: it takes no other place
                "shows": (W.HIDDEN, W.STRIP, W.SMALL, W.OPEN, W.FULL),
                "takes": (W.SHOW, W.ZOOM_TO),
            },
            of="asked card",
        ),
        Kind(
            "unfolding card",
            "a card whose open body has levels, pulled larger and smaller by its title (D68)",
            {
                "shows": (W.HIDDEN, W.STRIP, W.SMALL, W.OPEN, W.FULL),
                "least": (22, 2),
                "takes": (W.SHOW, W.PLACE, W.ZOOM_TO),
            },
            of="card",
        ),
        Kind(
            "cursor card",
            "an unfolding card with one row unfolded at a time, a little wider",
            {"least": (30, 2)},
            of="unfolding card",
        ),
        # ---- what floats over the work, and what folds out of another component (D105 to D107)
        Kind(
            "floating panel",
            "over the work for a while: it floats, folds to a strip, opens when the pointer rests "
            "on it, and is moved, scaled and made clearer by the mouse",
            {
                "shows": (W.HIDDEN, W.STRIP, W.OPEN),  # not there, folded to a bar, open
                "starts": W.STRIP,
                "stands": (W.FLOATING,),
                "in_the_way": W.SHOWS_BEHIND,
                "opens_on": (W.ON_POINTER, W.ON_PRESS, W.ON_SCRIPT),
                "opens_after_resting": RESTS,  # a pointer that only passes by opens nothing
                "not_resting_on": ("buttons",),  # a button would go from under the hand
                "goes_back_after": LEAVES,
                # the four mouse moves of what floats, and what a script may ask
                "takes": (W.SHOW, W.PLACE, W.ZOOM_TO, W.SHOW_THROUGH),
                "tells": (W.ASKED, W.OPENED, W.CLOSED),
            },
            of="panel",
        ),
        Kind(
            "fold-out",
            "belongs to another component and stands beside it: it folds out of that one's edge, "
            "goes along with it, and stays until it is folded away",
            {
                "shows": (W.HIDDEN, W.OPEN),  # it has no label of its own to rest as
                "starts": W.HIDDEN,
                "at": "beside",  # what it belongs to, where it covers the least
                "opens_on": (W.ON_PRESS, W.ON_SCRIPT),
                "goes_back_after": None,
                "tells": (W.OPENED, W.CLOSED),
            },
            of="card",
        ),
        # ---- what is built around them
        Kind(
            "layout editor",
            "where a bar's or a card's items are moved, renamed and hidden",
            {"role": "dialog", "holds_work": True, "stands": (W.OWN_WINDOW,)},
        ),
        Kind("buttons", "a few buttons in a bar or a card", {"role": "group"}),
        Kind(
            "path line",
            "the stages there are, and the graph's tools beside them",
            {"at": "top"},
            of="bar",
        ),
        Kind(
            "folding list",
            "a list that folds to one title line when something is picked in it",
            {"role": "listbox", "shows": (W.STRIP, W.OPEN), "stands": (W.DOCKED,)},
        ),
    )
}


def described(name: str, **but: Any) -> Description:
    """The description of a kind, with what differs for one component."""
    kind = COMPONENT_KINDS[name]
    base = described(kind.of) if kind.of else Description()
    return replace(base, **{**kind.but, **but})


def line(name: str) -> tuple[str, ...]:
    """What a kind is built on, itself first: ``("talk card", "asked card", "card")``."""
    kind = COMPONENT_KINDS[name]
    return (name, *(line(kind.of) if kind.of else ()))


def opening_as(d: Description, name: str) -> Description:
    """A card's description, but it opens and goes back as the kind ``name`` does: a host that
    puts a card where a passing pointer must not open it says so by the kind."""
    kind = described(name)
    return replace(d, opens_on=kind.opens_on, goes_back_after=kind.goes_back_after)


def traits(d: Description) -> presence.Traits:
    """How a card opens and goes back, in ``presence``'s words. The pointer on an open card holds
    it; for one the pointer opens, that is said by its opening."""
    wakes = frozenset(k for k, word in OPENS_ON.items() if word in d.opens_on)
    held = _TOOL.held_by if W.ON_POINTER in d.opens_on else _TOOL.held_by | {presence.POINTER}
    return presence.Traits(wakes, _TOOL.opens, d.goes_back_after, held)
