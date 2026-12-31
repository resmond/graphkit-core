"""Where the speaking box stands (no Qt; unit 6, qt-graphkit D103, D107): the weights, the corners
and distances, and staying where it is.

It asks the map of the window (``screen_map``) and measures nothing itself:

- **At one of the four corners around what it speaks of,** so far to the side and so far above or
  below it: two distances (``OFF`` is what they begin with), and not one along the slanted line.
  Straight beside or above it stands only where no corner has room.
- **At the corner that faces away from the window's edges:** for a button at the bottom right the
  box stands up and to the left of it. Near the middle no side is asked for: the free room decides.
- **It covers nothing in scope** (``covering``). Where it is crowded the line gets longer
  (``crossing`` says what a line runs over).
- **A large target is framed.** The box then stands in the best quiet zone.
- **It stays where it is** while that is nearly as good as the best place; with another size its
  line goes on from the same place (``kept_at``).
- **Dragged by the person, it stays where it was put until the next step** (``Put``): a value set
  by hand, held until the work moves on.

Everything is weighed in inches, so that one number means the same on every screen. The line that
is weighed is the one that is drawn (``lines.line``).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from graphkit_core.components import words as W
from graphkit_core.components.values import Value, left_by
from graphkit_core.options.fold import fold
from graphkit_core.screen_map import (
    BUTTON,
    FOCUS,
    IN_USE,
    KEPT,
    NODE,
    PANEL,
    REST,
    SCOPE,
    WORDS,
    ScreenMap,
    holds,
    shared,
)
from graphkit_core.space import Rect
from graphkit_core.speaking_box.lines import Point, line, things

FARTHER = (1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0)  # times each distance: what is tried
NO_CORNER = 1.5  # inches: what it costs to stand straight beside or above the target
TOO_NEAR = 0.8  # of both distances: the line would have no room
# what an inch² of something covered costs, against an inch of line; and covering it at all
COVERS = {BUTTON: 3.0, WORDS: 2.0, NODE: 1.5, PANEL: 0.15, IN_USE: 200.0, KEPT: 20.0}
IN_SCOPE, AT_ALL = 200.0, 20.0
GROUND = 1.0  # an inch² of a large target itself
WRONG_SIDE = 3.0  # it stands toward an edge the target is near to
MIDDLE = 1 / 6  # of the window, to each side of its middle: no edge is near
# an inch of the line over words, over the panel that the target is in, or over what is in scope
CROSSES, CROSSES_PANEL, CROSSES_SCOPE = 1.0, 1.5, 3.0
CLEAR = 0.1  # inch: it keeps so far from what is in scope
MOVES = 0.04  # an inch from where it was
ZONE = 4.0  # the best quiet zone against none, for a large target
STAYS = 1.0  # so much better another place must be
STEADY = 10.0  # the same while the person reads: it goes only if it stands on something in scope
OFF = (1.5, 0.75)  # inches: what the two begin with


@dataclass(frozen=True)
class Stand:
    """``at``: the box. ``start`` to ``tip``: the line, whose arrow is at the tip (None: the target
    is framed, or there is none)."""

    at: Rect
    start: Point | None = None
    tip: Point | None = None


def edges_near(room: Rect, target: Rect) -> tuple[float, float]:
    """How near the target is to an edge, across and down: -1 at the left or top one, 1 at the right
    or bottom one, 0 in the middle part."""

    def near(at: float, begins: int, long: int) -> float:
        off = min(max((at - begins) / max(long, 1), 0.0), 1.0) - 0.5
        much = max(abs(off) - MIDDLE, 0.0) / (0.5 - MIDDLE)
        return math.copysign(much, off)

    x, y = target.x + target.width / 2, target.y + target.height / 2
    return near(x, room.x, room.width), near(y, room.y, room.height)


def _nearest(size: tuple[int, int], zone: Rect, to: Rect) -> Rect:
    """The box in the zone, as near to ``to`` as it goes."""
    (w, h), x, y = size, to.x + to.width // 2, to.y + to.height // 2
    return Rect(
        min(max(x - w // 2, zone.x), zone.x + zone.width - w),
        min(max(y - h // 2, zone.y), zone.y + zone.height - h),
        w,
        h,
    )


def covering(at: Rect, screen: ScreenMap) -> float:
    inch2, total = screen.inch**2, 0.0
    for p in screen.parts:
        framed = p.role == FOCUS and screen.large
        firm = p.role != REST and (not framed or screen.around)
        over = shared(_wider(at, round(CLEAR * screen.inch)) if firm else at, p.at)
        if not over:
            continue
        if p.role == FOCUS and screen.large:
            total += GROUND * over / inch2
        elif p.role != REST or p.kind == IN_USE:
            total += AT_ALL + IN_SCOPE * over / inch2
        elif p.kind == KEPT:
            total += AT_ALL / 2 + COVERS[KEPT] * over / inch2
        else:
            total += COVERS[p.kind] * over / inch2
    return total


def _wider(r: Rect, by: int) -> Rect:
    return Rect(r.x - by, r.y - by, r.width + 2 * by, r.height + 2 * by)


def crossing(start: Point, tip: Point, screen: ScreenMap, focus: Rect) -> float:
    """What the line runs over. It comes to a row of a card by the shortest way over the card."""
    long, step = math.dist(start, tip), screen.inch / 8
    n, total = max(int(long / step), 1), 0.0
    panels, others = [], []
    for p in screen.parts:
        if p.role == FOCUS:
            continue
        if holds(p.at, focus):
            if p.kind == PANEL and p.role == SCOPE:
                panels.append((p.at, CROSSES_PANEL))
        elif p.kind != PANEL or p.role == SCOPE:
            others.append((p.at, CROSSES_SCOPE if p.role == SCOPE else CROSSES))
    others.sort(key=lambda t: -t[1])  # where some lie on each other the costliest counts
    for i in range(1, n):
        x = start[0] + (tip[0] - start[0]) * i / n
        y = start[1] + (tip[1] - start[1]) * i / n
        for some in (panels, others):
            for r, much in some:
                if r.x <= x <= r.x + r.width and r.y <= y <= r.y + r.height:
                    total += much
                    break
    return total / 8


def gaps(at: Rect, target: Rect) -> tuple[int, int]:
    """How far apart the two are, to the side and up or down (0: they are level there)."""
    return (
        max(target.x - at.x - at.width, at.x - target.x - target.width, 0),
        max(target.y - at.y - at.height, at.y - target.y - target.height, 0),
    )


def too_near(at: Rect, target: Rect, off: tuple[float, float], inch: float) -> bool:
    x, y = gaps(at, target)
    return x < TOO_NEAR * off[0] * inch and y < TOO_NEAR * off[1] * inch


def _pointing(at: Rect, screen: ScreenMap, focus: Rect, off: tuple[float, float]) -> float:
    """What it costs to point from here. ``off``: how far it should be, to the side and up or down,
    in inches."""
    x, y = (gap / screen.inch for gap in gaps(at, focus))
    cost = AT_ALL if too_near(at, focus, off, screen.inch) else 0.0
    cost += abs(x - off[0]) if x else NO_CORNER
    cost += abs(y - off[1]) if y else NO_CORNER
    across, down = edges_near(screen.room, focus)
    off_x = at.x + at.width / 2 - focus.x - focus.width / 2
    off_y = at.y + at.height / 2 - focus.y - focus.height / 2
    cost += WRONG_SIDE * (max(across * math.copysign(1, off_x), 0.0))
    cost += WRONG_SIDE * (max(down * math.copysign(1, off_y), 0.0))
    return cost


def _around(
    size: tuple[int, int], screen: ScreenMap, focus: Rect, off: tuple[float, float]
) -> list[Rect]:
    """The box at each corner of the target, at each distance to the side and up or down; and
    straight beside and above it, level with one of its edges or its middle."""
    (w, h), right, bottom = size, focus.x + focus.width, focus.y + focus.height

    def places(begins: int, ends: int, long: int, off: float) -> tuple[list[int], list[int]]:
        far = [round(much * off * screen.inch) for much in FARTHER]
        level = [begins, (begins + ends - long) // 2, ends - long]
        return [p for n in far for p in (begins - n - long, ends + n)], level

    xs, level_x = places(focus.x, right, w, off[0])
    ys, level_y = places(focus.y, bottom, h, off[1])
    some = [(x, y) for x in xs for y in (*ys, *level_y)] + [(x, y) for x in level_x for y in ys]
    return [Rect(x, y, w, h) for x, y in some]


def stand(
    screen: ScreenMap,
    size: tuple[int, int],
    last: Rect | None = None,
    reads: bool = False,
    off: tuple[float, float] = OFF,
) -> Stand:
    """Where the box of ``size`` stands for the map's focus. ``last``: where it is now; ``reads``:
    the person is reading in it; ``off``: how far from the target, to the side and up or down, in
    inches."""
    stays = STEADY if reads else STAYS
    room, focus, over = screen.room, screen.focus, things(screen)
    size = min(size[0], room.width), min(size[1], room.height)
    pointed = focus if focus is not None and not screen.large else None
    zones = screen.quiet(size, last)
    middle = Rect(room.x + room.width // 2, room.y + room.height // 2, 0, 0)
    aim = pointed or screen.toward  # near several equal ones as near one, but with no line
    to = aim or last or middle
    tries = [(_nearest(size, z.at, to), z.worth) for z in zones]
    for x in (room.x, room.x + room.width - size[0]):  # its corners, if nothing is free
        for y in (room.y, room.y + room.height - size[1]):
            tries.append((Rect(x, y, *size), 0.0))
    if aim is not None:
        tries += [(at, 0.0) for at in _around(size, screen, aim, off)]
    now = None
    if last is not None:
        now = Rect(last.x, last.y, *size)
        worth = max((z.worth for z in zones if holds(z.at, now)), default=0.0)
        tries.append((now, worth))

    def plain(at: Rect, worth: float) -> float:
        """What is known without a look at the parts: it costs at least this."""
        total = _pointing(at, screen, aim, off) if aim is not None else ZONE * (1.0 - worth)
        if now is not None:
            total += MOVES * math.dist((at.x, at.y), (now.x, now.y)) / screen.inch
        return total - (stays if at == now else 0.0)

    fits = {(at, worth) for at, worth in tries if holds(room, at)}
    order = sorted((plain(*t), t[0].x, t[0].y) for t in fits)
    best, least = Rect(room.x, room.y, *size), math.inf
    for cost, x, y in order:
        if cost >= least:
            break
        at = Rect(x, y, *size)
        cost += covering(at, screen)
        if cost < least and pointed is not None:
            cost += crossing(*line(at, pointed, over), screen, pointed)
        if cost < least:
            best, least = at, cost
    if pointed is None:
        return Stand(best)
    return Stand(best, *line(best, pointed, over))


def kept_at(box: Rect, size: tuple[int, int], start: Point | None) -> Rect:
    """The box with another size, whose line goes on from the same place: a corner, or the middle
    of a side (None: its top left)."""

    def kept(at: int, long: int, new: int, begins: int | None) -> int:
        if begins is None or begins == at:
            return at
        return at + long - new if begins == at + long else at + (long - new) // 2

    w, h = size
    x = kept(box.x, box.width, w, start[0] if start else None)
    y = kept(box.y, box.height, h, start[1] if start else None)
    return Rect(x, y, w, h)


def beside(
    box: Rect,
    size: tuple[int, int],
    screen: ScreenMap,
    start: Point | None,
    taken: Sequence[Rect] = (),
    lines: Sequence[tuple[Point, Point]] = (),
) -> Rect:
    """Where the options of this size fold out of the box (``options.fold``): at the side where
    they cover the least, off the box's own line to its target (``start``: where that begins;
    None: it has none), and off the labels and their ``lines``: the labels are ``taken`` and have
    their places first (D108)."""
    ways = list(lines)
    if start and screen.focus is not None:
        ways.append(line(box, screen.focus, things(screen)))
    return fold(box, size, screen.room, lambda at: covering(at, screen), taken, ways)


class Put:
    """Where the person put the box by dragging it (D107; carried over as built, not yet reviewed).
    It is a value set by hand that is held until the work moves on (``components.values``): the
    box stays there until the next step. It lets go sooner only if something is put on the box
    that did not lie under it when the person let go of it."""

    def __init__(self) -> None:
        self.value = Value(None)  # where it was put, and by whom
        self._under: tuple[Rect, ...] = ()  # what it was put on, though that is in use

    @property
    def held(self) -> bool:
        """The person put it where it is, and that still holds."""
        return self.value.held

    def by_hand(self, at: Rect) -> None:
        """They drag it: it is here now."""
        self.value = left_by(at, W.HAND, W.WORK_MOVES_ON)

    def let_go(self, under: Sequence[Rect]) -> None:
        """They let go of it; ``under``: what is in use and lies under it."""
        self._under = tuple(under)

    def stays(self, under: Sequence[Rect]) -> bool:
        """Whether it stays where it was put; ``under``: what is in use and lies under it now.
        What was put on it since lets it go."""
        if self.held and all(r in self._under for r in under):
            return True
        self.release()
        return False

    def release(self) -> None:
        """The work moves on (the next step), or the person asked for another place: it stands
        by the rules again."""
        self.value = self.value.released()


__all__ = [
    "AT_ALL",
    "OFF",
    "Put",
    "Stand",
    "beside",
    "covering",
    "crossing",
    "edges_near",
    "gaps",
    "kept_at",
    "stand",
    "too_near",
]
