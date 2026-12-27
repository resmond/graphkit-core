"""How much of itself a panel shows, as data (no Qt; qt-graphkit D48, provisional).

A panel that is needed now and then should not take room all the time. It **rests** as something
small that still says what matters, and opens when it is wanted:

- **hidden**: not in the window at all;
- **resting**: small, with what still matters (a card's label);
- **near**: the person is at it (the pointer comes close, a key, its pin): all of it. A panel
  the pointer does not wake (``POINTER`` not in ``wakes_by``, e.g. the talk panel) opens only
  when asked: a click on its chip (``CLICK``), a key or its pin; a second click rests it. The
  pointer then only keeps an open panel open (``POINTER`` in ``held_by``), never opens one;
- **presented**: a guide points at something in it: all of it, until the guide moves on.

What makes a panel change is its ``Traits``; panels of one kind share them (``TYPES``), and a card's
follow from its description (``mwidget.kinds``). ``Presence``
applies them to one panel. It asks no clock: each call is told what time it is.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

HIDDEN, RESTING, NEAR, PRESENTED = "hidden", "resting", "near", "presented"
STATES = (HIDDEN, RESTING, NEAR, PRESENTED)
POINTER, GUIDE, KEY, CLICK = "pointer", "guide", "key", "click"  # what wakes a panel
BUTTON, MENU, KEYBOARD = "button", "menu", "keyboard"  # what holds it open (and POINTER)
OVER, ROOM = "over", "room"
CLOSE = 40  # px from a panel that count as near


@dataclass(frozen=True)
class Traits:
    wakes_by: frozenset[str] = frozenset()
    opens: str = ROOM  # OVER the others, moving none of them, or the others make ROOM
    recedes_after: float | None = None  # seconds after the person left it; None: it stays
    held_by: frozenset[str] = frozenset({BUTTON, MENU, KEYBOARD})


TYPES = {
    # used for a moment, beside the work: the talk panel
    "tool": Traits(frozenset({POINTER, GUIDE, KEY}), OVER, 1.5),
    # the work itself: a review, code, the graph
    "workspace": Traits(frozenset({GUIDE, KEY})),
    # looked up while working: properties
    "reference": Traits(frozenset({POINTER, GUIDE, KEY}), ROOM, 4.0),
    # says something by itself and is never worked in: a message, a sign
    "signal": Traits(frozenset({GUIDE}), OVER, 0.0, frozenset()),
}


class Presence:
    def __init__(self, traits: Traits) -> None:
        self.traits = traits
        self.shown = False  # the person wants the panel in the window
        self.pinned = False
        self._presented = False
        self._open = False
        self._away = False  # sent to rest: the pointer must leave before it wakes the panel again
        self._left: float | None = None  # when nothing kept it open any more

    @property
    def state(self) -> str:
        if not self.shown:
            return HIDDEN
        if self._presented:
            return PRESENTED
        return NEAR if self.pinned or self._open else RESTING

    @property
    def open(self) -> bool:
        return self.state in (NEAR, PRESENTED)

    def show(self, on: bool) -> str:
        self.shown = on
        if not on:
            self._open, self._left = False, None
        return self.state

    def pin(self, on: bool, now: float) -> str:
        self.pinned = on
        if not on:  # as if the person had just left it
            self._open, self._left = self.shown, now
        return self.state

    def present(self, on: bool, now: float) -> str:
        """A guide points at something in it, or moved on."""
        on = on and GUIDE in self.traits.wakes_by
        if self._presented and not on:
            self._open, self._left = True, now
        self._presented = on
        return self.state

    def key(self) -> str:
        """Its key: open, whatever the pointer does; the keyboard in it holds it."""
        if KEY in self.traits.wakes_by:
            self.shown, self._open, self._left = True, True, None
        return self.state

    def click(self) -> str:
        """A click on its chip: opens it like its key; on an open panel, rests it (a pinned one
        stays open: its pin says so)."""
        if CLICK not in self.traits.wakes_by:
            return self.state
        if self.open:
            self._presented = False
            return self.rest()
        self.shown, self._open, self._left = True, True, None
        return self.state

    def ask(self, opened: bool, kept: bool | None = None) -> str:
        """Open, or at rest, because it was asked for through the door (``components.door``).
        ``kept``: whether it stays so by its pin; None: the pin is left as it is."""
        if kept is not None:
            self.pinned = kept
        if not opened:
            self._presented = False
            return self.rest()
        self.shown, self._open, self._left = True, True, None
        return self.state

    def rest(self) -> str:
        """The person sends it away (Escape)."""
        self._open, self._left, self._away = False, None, True
        return self.state

    def look(self, near: bool, held: Sequence[str], now: float) -> str:
        """The pointer is close to it, or not; ``held``: what keeps it open all the same. The
        pointer wakes a resting panel only with ``POINTER`` in ``wakes_by``; it holds an open
        one with ``POINTER`` in ``held_by``."""
        if not self.shown:
            return self.state
        if not near:
            self._away = False
        wakes = near and not self._away and POINTER in self.traits.wakes_by
        held = (*held, POINTER) if near else tuple(held)
        if wakes or (self._open and any(h in self.traits.held_by for h in held)):
            self._open, self._left = True, None
        elif self._open and self.traits.recedes_after is not None:
            if self._left is None:
                self._left = now
            if now - self._left >= self.traits.recedes_after:
                self._open, self._left = False, None
        return self.state


def is_near(rect: tuple[int, int, int, int], point: tuple[int, int], within: int = CLOSE) -> bool:
    """Whether ``point`` is in ``rect`` (x, y, width, height) or at most ``within`` px from it."""
    x, y, width, height = rect
    off_x = max(x - point[0], 0, point[0] - (x + width))
    off_y = max(y - point[1], 0, point[1] - (y + height))
    return off_x * off_x + off_y * off_y <= within * within
