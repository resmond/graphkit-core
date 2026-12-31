"""When a panel that is only there for a while lets what lies under it show through (no Qt;
unit 4 of the live reviews, the scriptpath; qt-graphkit D105).

It is see-through while it is in the way, that is while it covers something one may want to see. The
person moves the mouse onto it to have it back: once the mouse has rested there a moment
(``RESTS``), so that a mouse that only passes by changes nothing. It goes back a moment after the
mouse has left (``LEAVES``). This is only for such panels: any other opens when it is asked to.

``DEPTH`` has the other ways (D106): it stays in front of everything, or lies behind the boxes of
the graph, which are drawn over it, until the mouse rests on it. Which of them is a person's
setting, reached from the options of the panel itself; a step of a script does not offer it.
"""

from __future__ import annotations

import math

from graphkit_core.options.rounds import Spread
from graphkit_core.screen_map import BUTTON, FOCUS, NODE, WORDS, ScreenMap, area, shared
from graphkit_core.space import Rect

RESTS, LEAVES = 0.35, 0.8  # s
STILL = 6  # px: a hand that rests moves so much
LEAST = 0.01  # of the panel: what it covers of a thing and may be left unsaid
FRONT, GIVES, BEHIND = "front", "gives", "behind"
DEPTH = Spread(
    "depth",
    "In front or behind",
    (
        (FRONT, "Always in front"),
        (GIVES, "See-through when in the way"),
        (BEHIND, "Behind the boxes of the graph"),
    ),
    GIVES,
    asked=False,
)
THROUGH = {FRONT: 0.0, GIVES: 0.55, BEHIND: 0.0}  # how much shows through, to begin with
# what a floating component declares that it does in the way (``components.words.IN_THE_WAY``),
# as the option of ``DEPTH`` that it then begins with
IN_THE_WAY = {
    "stays in front": FRONT,
    "lets what is behind show through": GIVES,
    "lies behind the boxes": BEHIND,
}
# settled in the live reviews and fixed (2026-12-30): this was a pick, and is a constant now
BLUR = "blurred"  # what lies behind a see-through panel, so that its own buttons can be read


def in_the_way(at: Rect, screen: ScreenMap) -> bool:
    """Whether a panel here covers something: a node, words, a button, or what is spoken of."""
    kinds = (NODE, WORDS, BUTTON)
    return any(
        shared(at, p.at) > LEAST * area(at) or (p.kind == NODE and shared(at, p.at) > 0)
        for p in screen.parts
        if p.kind in kinds or p.role == FOCUS
    )


class SeeThrough:
    """One panel's state. ``follow`` is told how it is now, many times a second. ``rests``,
    ``leaves``: the seconds the mouse has to rest on it before it is back, and after which it
    shows through again once the mouse has left."""

    def __init__(self, rests: float = RESTS, leaves: float = LEAVES) -> None:
        self.rests, self.leaves = rests, leaves
        self.on = False
        self._back = False  # the person has it back
        self._rest: tuple[tuple[int, int], float] | None = None  # where the mouse rests, since when
        self._left: float | None = None

    def follow(self, covers: bool, mouse: tuple[int, int] | None, now: float) -> bool:
        """``covers``: it is in the way; ``mouse``: where that is on the panel (None: not on it).
        Whether it is see-through."""
        if mouse is None:
            self._rest = None
            self._left = now if self._left is None else self._left
            if self._back and now - self._left >= self.leaves:
                self._back = False
        else:
            self._left = None
            if self._rest is None or math.dist(mouse, self._rest[0]) > STILL:
                self._rest = mouse, now
            elif now - self._rest[1] >= self.rests:
                self._back = True
        if not self.on and mouse is not None:  # it does not go from under a hand that works in it
            self._back = True
        self.on = covers and not self._back
        return self.on


__all__ = [
    "BEHIND",
    "BLUR",
    "DEPTH",
    "FRONT",
    "GIVES",
    "IN_THE_WAY",
    "THROUGH",
    "SeeThrough",
    "in_the_way",
]
