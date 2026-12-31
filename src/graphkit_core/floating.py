"""One set of mouse moves for the windows and panels that float (no Qt; unit 4 of the live reviews,
the scriptpath; qt-graphkit D106).

============================  =====================================================
Drag with the left button     moves it, from free ground or its title
Ctrl + wheel                  scales it, by itself
Ctrl + right-click            opens its options
Alt + wheel                   how much shows through it
============================  =====================================================

They are the same everywhere, so that they are learned once. A left click with Ctrl is not among
them: in graphs and lists it picks one more. A host asks ``press`` and ``wheel`` what an event
means, and keeps a ``Floating`` for each window.

**One that folds** (D107) is only a narrow bar until it is wanted (``Folds``). The mouse *resting*
on the bar opens it, so that one that only passes by changes nothing; but not resting on a button
of the bar, which would then go from under the hand. It folds a moment after the mouse has left. A
click on free ground pins it open, and a click on its icon folds it again. ``folded_in`` says where
the bar is, so that the open one always lies around the mouse that opened it.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, replace

from graphkit_core.components import words as W
from graphkit_core.see_through import LEAVES, RESTS, STILL
from graphkit_core.space import Rect

MOVE, SCALE, OPTIONS, CLEARER = "move", "scale", "options", "clearer"
LEFT, RIGHT = "left", "right"
SCALES = (0.6, 2.0)
SCALE_STEP = 0.1
CLEAREST = 0.9  # so much shows through at the most: one still finds it
CLEAR_STEP = 0.05
DRAGS = 4  # px: less is a click
# what each of the four moves asks, by the hand, through the door of what floats
# (``mwidget.asks.read_float``): its place, its zoom, how much shows through, and its options shown
ASKS = {MOVE: W.PLACE, SCALE: W.ZOOM_TO, CLEARER: W.SHOW_THROUGH, OPTIONS: W.SHOW}


def press(button: str, ctrl: bool = False, alt: bool = False, shift: bool = False) -> str:
    """What a button pressed on it means ("": nothing here)."""
    if alt or shift:
        return ""
    if button == LEFT and not ctrl:
        return MOVE
    return OPTIONS if button == RIGHT and ctrl else ""


def wheel(ctrl: bool = False, alt: bool = False, shift: bool = False) -> str:
    if shift or ctrl == alt:
        return ""
    return SCALE if ctrl else CLEARER


@dataclass(frozen=True)
class Floating:
    """``share``: where it is in the room that is left over, from the left and from the top, 0 to
    1; so it keeps its edge when the window gets another size. None: where it begins. ``clear``:
    how much shows through it, by what the host calls its states."""

    share: tuple[float, float] | None = None
    scale: float = 1.0
    clear: tuple[tuple[str, float], ...] = ()
    pinned: bool = False  # one that folds: the person wants it open

    def at(self, room: Rect, size: tuple[int, int], begins: tuple[float, float]) -> Rect:
        """Where it is, whole in the room."""
        x, y = self.share or begins
        w, h = min(size[0], room.width), min(size[1], room.height)
        return Rect(
            room.x + round(x * (room.width - w)), room.y + round(y * (room.height - h)), w, h
        )

    def moved(self, room: Rect, to: Rect) -> Floating:
        def share(at: int, begins: int, left: int) -> float:
            return min(max((at - begins) / left, 0.0), 1.0) if left > 0 else 0.0

        return replace(
            self,
            share=(
                share(to.x, room.x, room.width - to.width),
                share(to.y, room.y, room.height - to.height),
            ),
        )

    def scaled(self, steps: int) -> Floating:
        much = min(max(self.scale + steps * SCALE_STEP, SCALES[0]), SCALES[1])
        return replace(self, scale=round(much, 2))

    def clear_in(self, state: str, begins: float) -> float:
        return dict(self.clear).get(state, begins)

    def clearer(self, state: str, begins: float, steps: int) -> Floating:
        """The wheel turned away from the person makes it firmer, as it makes other things larger:
        ``steps`` is above 0 then."""
        much = min(max(self.clear_in(state, begins) - steps * CLEAR_STEP, 0.0), CLEAREST)
        return replace(self, clear=tuple({**dict(self.clear), state: round(much, 2)}.items()))

    # ---- what a host keeps ---------------------------------------------------------------------
    def to_json(self) -> dict[str, object]:
        share = list(self.share) if self.share is not None else None
        some = {"share": share, "scale": self.scale, "clear": dict(self.clear)}
        return {**some, "pinned": self.pinned}

    @classmethod
    def from_json(cls, kept: object) -> Floating:
        """What cannot be read is as at the beginning."""
        kept = kept if isinstance(kept, Mapping) else {}

        def number(v: object, low: float, high: float) -> bool:
            return isinstance(v, int | float) and not isinstance(v, bool) and low <= v <= high

        share, scale, clear = (kept.get(k) for k in ("share", "scale", "clear"))
        here = isinstance(share, list) and len(share) == 2 and all(number(v, 0, 1) for v in share)
        clear = clear if isinstance(clear, Mapping) else {}
        return cls(
            (float(share[0]), float(share[1])) if here else None,
            float(scale) if number(scale, *SCALES) else 1.0,
            tuple((str(k), float(v)) for k, v in clear.items() if number(v, 0, CLEAREST)),
            kept.get("pinned") is True,
        )


__all__ = [
    "ASKS",
    "CLEARER",
    "DRAGS",
    "LEFT",
    "MOVE",
    "OPTIONS",
    "RIGHT",
    "SCALE",
    "Floating",
    "press",
    "wheel",
]


def folded_in(opened: Rect, size: tuple[int, int], share: tuple[float, float], room: Rect) -> Rect:
    """Where the bar of ``size`` is, for one that is ``opened`` there at this ``share`` of the room:
    at the same edges."""
    w, h = min(size[0], room.width), min(size[1], room.height)
    x = opened.x + round(share[0] * (opened.width - w))
    y = opened.y + round(share[1] * (opened.height - h))
    right, bottom = room.x + room.width - w, room.y + room.height - h
    return Rect(min(max(x, room.x), right), min(max(y, room.y), bottom), w, h)


class Folds:
    """Whether one that folds is open. ``follow`` is told how it is now, many times a second.
    ``rests``, ``leaves``: the seconds the mouse has to rest on it before it opens, and after
    which it folds once the mouse has left (a component's description says them)."""

    def __init__(self, rests: float = RESTS, leaves: float = LEAVES) -> None:
        self.rests, self.leaves = rests, leaves
        self.open = False
        self._rest: tuple[tuple[int, int], float] | None = None  # where the mouse rests, since when
        self._left: float | None = None
        self._leaves = False  # the person folded it: first the mouse has to leave

    def follow(
        self, mouse: tuple[int, int] | None, now: float, pinned: bool = False, held: bool = False
    ) -> bool:
        """``mouse``: where it is on what is seen of it (None: not on it, or on one of the bar's
        buttons while it is folded); ``held``: it is in use, and does not fold now."""
        if mouse is None:
            self._rest, self._leaves = None, False
            self._left = now if self._left is None else self._left
            if self.open and now - self._left >= self.leaves:
                self.open = False
        else:
            self._left = None
            if self._rest is None or math.dist(mouse, self._rest[0]) > STILL:
                self._rest = mouse, now
            elif now - self._rest[1] >= self.rests and not self._leaves:
                self.open = True
        if pinned or (held and self.open):
            self.open, self._left = True, None
        return self.open

    def fold(self) -> None:
        """At once. The mouse that did it has to leave before it can open it again."""
        self.open, self._rest, self._left, self._leaves = False, None, None, True
