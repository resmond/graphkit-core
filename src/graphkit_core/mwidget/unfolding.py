"""Unfolding cards (qt-graphkit D68, no Qt): how an MWidget card unfolds, how its items are
drawn, and how it is grabbed by its title.

The unfolding draft's **ladder** (a panel's levels, from a state on the bar to a full page) is
D63's card states plus one more: at rest a card is its **label** (level 0); it **peeks** (1) and
is **open** (2) as before; an item with ``level`` 3 shows only at its **next level**, rolled out
from a button in the card (Tuning's fine tuning). Each option is an item of the card's spec,
defined once, and kept as the person's MWidget value.

A card with **lines** (items with the ``line`` look: Speak & Listen's Speaking, Listening and
Selecting) has a **low level** (1) below open: each line folded to one line, its name and what it
is doing, the rest left out (``drawn_as``, ``bottom_level``). A spec with ``tears: false`` grows
and shrinks by its grip but never tears free (Speak & Listen: it is home).

- ``widget_for``: how an item is drawn, the same in every host (the owner, 2026-12-18): what can
  be seen draws notice to what a newcomer did not know was there, so a choice of a few is radio
  buttons, not a drop-down;
- ``ordered``: a choice's choices with the default always first;
- ``applies``, ``explain_other``, ``compact``, ``move_cursor``: an item's ``only_when`` (greyed when
  they do not hold), the line for the end of a switch not chosen (the **road not taken**), a
  folded row, and the row cursor;
- ``nudge``: the − and + beside a pace slider (×0.8, ×1.2, to the nearest 5 ms);
- ``pull``, ``landing``: the title is a grip. Pulled into the card's corner it shrinks (to
  ``ZOOM_MIN``, then halts); pulled away it grows (to ``ZOOM_MAX``); pulled ``TEAR`` px further it
  tears free and follows the pointer; let go near a corner it lands there, over the bar it goes
  to rest, anywhere else it springs back;
- ``Unfolded``: a card's own presentation (its zoom, its corner, its level), kept in the
  person's MWidget store beside its values.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from graphkit_core.mwidget.spec import Item, Spec
from graphkit_core.mwidget.state import Store

LOW_LEVEL, OPEN_LEVEL, NEXT_LEVEL = 1, 2, 3
LINE = "line"  # an item's look: a line that folds to its state below its level
RADIO_MAX = 4  # more choices than this: a drop-down
SEGMENTS = ("off", "on", "once")  # D40's rows: three joined buttons
CORNERS = ("top-left", "top-right", "bottom-right", "bottom-left")
ZOOM, ZOOM_MIN, ZOOM_MAX = 1.5, 0.8, 2.25  # 1.5: greedy by default (the owner, 2026-12-18)
PX_PER_ZOOM = 260  # pointer travel for one step of zoom (1.0)
TEAR = 110  # pull beyond the biggest size before it tears free
LANDING = 0.42  # "near a corner": within this share of the room's shorter side
HOME = "home"  # a card let go over the bar goes to rest


def widget_for(item: Item) -> str:
    """ends (a two-ended switch), checkbox (a toggle), segments (off / on / once), radios (a
    choice of at most ``RADIO_MAX``), dropdown (more), slider, button (an action), part."""
    if item.look:
        return item.look
    if item.kind == "toggle":
        return "checkbox"
    if item.kind == "choice":
        if item.choices == SEGMENTS:
            return "segments"
        return "radios" if len(item.choices) <= RADIO_MAX else "dropdown"
    if item.kind == "action":
        return "button"
    if item.kind in ("part", "status"):
        return "part"
    return "slider"


def default_index(item: Item) -> int:
    d = item.default
    if isinstance(d, int) and not isinstance(d, bool) and 0 <= d < len(item.choices):
        return d
    if isinstance(d, str) and d in item.choices:
        return item.choices.index(d)
    return 0


def ordered(item: Item) -> tuple[int, ...]:
    """A choice's choices (as indices) with the default always first (the owner, 2026-12-18),
    the rest as defined."""
    first = default_index(item)
    return (first, *(i for i in range(len(item.choices)) if i != first))


def chosen(item: Item, value: Any) -> str:
    """A choice's value (its index, or None for the default) as the choice's name."""
    if item.kind != "choice":
        return "" if value is None else str(value)
    i = default_index(item) if value is None else value
    if isinstance(i, str):
        return i if i in item.choices else item.choices[default_index(item)]
    i = int(i)
    return item.choices[i] if 0 <= i < len(item.choices) else item.choices[default_index(item)]


def applies(item: Item, name_of: Callable[[str], str]) -> bool:
    """Whether an item applies now (else it is shown greyed): ``name_of(key)`` is another item's
    value by name."""
    return all(name_of(k) == v for k, v in item.only_when)


def explain_other(item: Item, value: Any) -> tuple[str, int] | None:
    """The line for the choice NOT taken of a two-way choice, and its place (where the pointer
    goes): the road not taken."""
    if not item.details or len(item.choices) != 2:
        return None
    now = item.choices.index(chosen(item, value))
    other = 1 - now
    return item.details[other], other


def compact(item: Item, value: Any) -> str:
    """A folded row: "Revelations: enabled"."""
    if item.kind == "choice":
        return f"{item.label}: {chosen(item, value)}"
    if item.kind == "toggle":
        return f"{item.label}: {'on' if value else 'off'}"
    if item.kind == "slider":
        v = item.default if value is None else value
        return f"{item.label}: {float(v):g}{item.unit}"
    return item.label


def move_cursor(rows: Sequence[str], current: str, step: int) -> str:
    """The cursor one row up (-1) or down (+1), stopping at the ends."""
    if not rows:
        return ""
    i = rows.index(current) if current in rows else 0
    return rows[max(0, min(len(rows) - 1, i + step))]


def nudge(ms: float, up: bool, lo: float = 0, hi: float = 2000) -> int:
    """20 % longer or shorter (×1.2, ×0.8), to the nearest 5 ms; from 0, + still moves."""
    v = ms * (1.2 if up else 0.8)
    if v == ms:
        v = ms + (5 if up else -5)
    n = int(round(v / 5) * 5)
    if n == ms:
        n += 5 if up else -5
    return int(max(lo, min(hi, n)))


def sections(items: Sequence[Item]) -> dict[str, list[Item]]:
    """Items by section, in order; "" holds those with none."""
    out: dict[str, list[Item]] = {}
    for i in items:
        out.setdefault(i.section, []).append(i)
    return out


def top_level(spec: Spec) -> int:
    """A card's highest level: its next level if any item waits for it."""
    return NEXT_LEVEL if any(i.level >= NEXT_LEVEL for i in spec.items) else OPEN_LEVEL


def bottom_level(spec: Spec) -> int:
    """A card's lowest open level: the low level if it has lines, else open."""
    return LOW_LEVEL if any(i.look == LINE for i in spec.items) else OPEN_LEVEL


def shown_at(items: Sequence[Item], level: int) -> list[Item]:
    return [i for i in items if i.level <= level]


def drawn_as(item: Item, level: int) -> str:
    """How an item is drawn at a card's level: "open" from its level on, "folded" (one line, its
    state) below it if it is a line, else "" (left out)."""
    if item.level <= level:
        return "open"
    return "folded" if item.look == LINE else ""


def clamp_level(spec: Spec, level: int) -> int:
    """A level the card has: between its lowest open level and its top."""
    return max(bottom_level(spec), min(level, top_level(spec)))


# ---- the title is a grip --------------------------------------------------------------------


def outward(corner: str, dx: float, dy: float) -> float:
    """How far a pull goes away from a corner (positive) or into it (negative), in px."""
    sx = 1 if "right" in corner else -1
    sy = 1 if "bottom" in corner else -1
    ox, oy = -dx * sx, -dy * sy
    return max(ox, oy) if (ox > 0 or oy > 0) else min(ox, oy)


@dataclass(frozen=True)
class Pull:
    zoom: float
    torn: bool


def pull(corner: str, dx: float, dy: float, zoom0: float, can_tear: bool = True) -> Pull:
    a = outward(corner, dx, dy)
    zoom = max(ZOOM_MIN, min(ZOOM_MAX, zoom0 + a / PX_PER_ZOOM))
    torn = can_tear and a > max(0.0, (ZOOM_MAX - zoom0) * PX_PER_ZOOM) + TEAR
    return Pull(round(zoom, 3), torn)


def landing(
    x: float,
    y: float,
    width: float,
    height: float,
    over_bar: bool = False,
    corners: Sequence[str] = CORNERS[:3],
) -> str | None:
    """Where a torn card let go with its centre at (x, y) in the room goes: a corner it is near,
    ``HOME`` over the bar, else None (it springs back)."""
    if over_bar:
        return HOME
    reach = LANDING * min(width, height)
    spots = {
        "top-left": (0, 0),
        "top-right": (width, 0),
        "bottom-right": (width, height),
        "bottom-left": (0, height),
    }
    near = min(corners, key=lambda c: (x - spots[c][0]) ** 2 + (y - spots[c][1]) ** 2)
    cx, cy = spots[near]
    return near if ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5 <= reach else None


# ---- a card's own presentation, kept ---------------------------------------------------------

ZOOM_KEY, CORNER_KEY, LEVEL_KEY = "card.zoom", "card.corner", "card.level"


@dataclass(frozen=True)
class Unfolded:
    zoom: float = ZOOM
    corner: str = ""  # "": its spec's place
    level: int = OPEN_LEVEL  # when open: 2, its next level 3, or the low level 1 (lines)

    @classmethod
    def read(cls, store: Store, mwidget: str, lowest: int = OPEN_LEVEL) -> Unfolded:
        """As kept; ``lowest``: the card's lowest open level (``bottom_level``)."""
        z = store.value(mwidget, ZOOM_KEY)
        c = store.value(mwidget, CORNER_KEY)
        lv = store.value(mwidget, LEVEL_KEY)
        levels = range(lowest, NEXT_LEVEL + 1)
        return cls(
            max(ZOOM_MIN, min(ZOOM_MAX, float(z))) if isinstance(z, int | float) else ZOOM,
            c if c in CORNERS else "",
            lv if isinstance(lv, int) and not isinstance(lv, bool) and lv in levels else OPEN_LEVEL,
        )

    def keep(self, store: Store, mwidget: str) -> None:
        store.set_value(mwidget, ZOOM_KEY, round(self.zoom, 3))
        store.set_value(mwidget, CORNER_KEY, self.corner)
        store.set_value(mwidget, LEVEL_KEY, self.level)
        store.save()


def send_to(
    store: Store, mwidget: str, corner: str, others: dict[str, str], place: str
) -> str | None:
    """Put a card in ``corner``: one card per corner, so a card already there (``others``: card
    -> the corner it stands in) is sent to rest. Returns the card sent to rest, if any."""
    gone = next((k for k, c in others.items() if k != mwidget and c == corner), None)
    u = Unfolded.read(store, mwidget)
    Unfolded(u.zoom, "" if corner == place else corner, u.level).keep(store, mwidget)
    return gone


def nodes_fact(n: int) -> str:
    """The quiet fact after a label about nodes."""
    return "none" if n == 0 else "1 node" if n == 1 else f"{n:,} nodes"
