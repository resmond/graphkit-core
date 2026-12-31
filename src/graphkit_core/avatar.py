"""Where the speaking box stands, how it points, and which form it has (no Qt; qt-graphkit D103).

It asks the map of the window (``screen_map``) and measures nothing itself:

- **At one of the four corners around what it speaks of,** so far to the side and so far above or
  below it: two distances (``ACROSS``, ``DOWN``, D107), and not one along the slanted line. Straight
  beside or above it stands only where no corner has room.
- **Its line is the cleanest one there is** (``line``, D108). It leaves the box at a corner or at
  the middle of a side (``START``): the middle where the target lies straight out from that side, a
  corner where it lies aslant. A label is low, so its line leaves at the middle of an end. It meets
  the target at the middle of an edge, a side sooner than the top or bottom, runs along neither the
  edge it leaves nor the one it meets, and goes around a box that lies in its way if it can.
- **At the corner that faces away from the window's edges:** for a button at the bottom right the
  box stands up and to the left of it. Near the middle no side is asked for: the free room decides.
- **It covers nothing in scope.** Where it is crowded the line gets longer.
- **A large target is framed.** The box then stands in the best quiet zone.
- **It stays where it is** while that is nearly as good as the best place.

Everything is weighed in inches, so that one number means the same on every screen.

Two things about the box vary apart from each other. Its **form** is the person's choice: full, or
shrunk to a few bars that move with the voice. Its **content** follows from the script. It is shrunk
only while a voice reads and there is nothing in it to choose but to go on (``may_shrink``).

**Secondary targets** (D104). Each has a label close against the box (``snuggle``), where its own
line begins. It may have a check box (``Also.ticks``); a tick means "got it". ``Around.also`` says
what there is, and the drawing takes away what was ticked. A label is of one of three kinds (D105):
it adds to the main target, it stands instead of one, or it has nothing to do with the step
(``KINDS``). **What is not referred to is dimmed** by ``Around.dim``.

**Where a line ends** is a bracket, unless the person picks another end (``END``, D107). ``FITS``
follows from what is there (``end_for``): an arrow at one thing, a ball on the edge of a frame, a
bracket at a row. A bracket lies along the whole edge that the line meets (``bracket``, D108); of a
row, or of something very wide, only along a part of it, where the line comes to it.

**The small form** has a size and shows a face, bars that move with the voice, or both (``SIZE``,
``SHOWS``).
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass

from graphkit_core.options import Spread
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

Point = tuple[int, int]

FARTHER = (1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0)  # times each distance: what is tried
NO_CORNER = 1.5  # inches: what it costs to stand straight beside or above the target
TOO_NEAR = 0.8  # of both distances: the line would have no room
INSET = 40  # px along a wide target's edge: where the arrow meets it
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
SLOWEST = 2.5  # times the time of a short way, across the whole window

FULL, SHRUNK = FORMS = ("full", "shrunk")
NEXT = "Next"
BARS, BAR_STEP = 5, 0.14  # how many bars, and the seconds that each stands for
BAR_FALLS = 0.35  # s from the loudest to nothing once the voice has ended


DIM = 0.3  # of the window's ground, over what is not referred to
DIMMEST = 0.6
MOST_ALSO = 3  # secondary targets
TOO_CLOSE = 4.0  # inches: what it costs a label to stand closer to its target than it should
SLIDES = 12  # places along each side of the box that a bubble tries
GAP = 4  # px between the box and a label, and between two labels
APART = 28  # px: a label that has nothing to do with the step stands so far from the box
# a label's kind: it goes with the main target; it is one of several equal ones, with no main
# target; or it is there whatever the step is about, until the person ticks it
TOGETHER, INSTEAD, STANDING = KINDS = ("together", "instead", "standing")
MOST_STANDING = 2
ARROW, BALL, BRACKET = ENDS = ("arrow", "ball", "bracket")  # where a line ends (D106)
FITS = "fits"
END = Spread(
    "end",
    "Where the line ends",
    ((BRACKET, "Bracket"), (ARROW, "Arrow"), (BALL, "Ball"), (FITS, "As it fits")),
    BRACKET,
)
LOW, FLAT = 90, 5  # px: a row is no higher, and so many times as wide
LONG = 480  # px: of an edge that is longer, a bracket above or below has only a part
# where the line leaves the box (D108): at one of eight places, or only at some of them
BEST, CORNERS, MIDDLES = "best", "corners", "middles"
START = Spread(
    "start",
    "Where the line leaves the box",
    (
        (BEST, "Where it is cleanest"),
        (CORNERS, "At a corner only"),
        (MIDDLES, "At the middle of a side only"),
    ),
    BEST,
)
WHOLE, HALF = "whole", "half"
SPAN = Spread(
    "bracket",
    "A bracket above or below",
    ((WHOLE, "The whole width"), (HALF, "Half the width")),
    WHOLE,
)
UPRIGHT = 1.15  # times as long: what a line to the top or bottom edge counts, against one to a side
SLANTS = 1.0  # times what a line runs along the side it leaves or meets, beyond what it goes away
SHORT = 64  # px: something lower or narrower has its lines at the middles of its sides only
OVER = 2.5  # times as long: what a line counts that runs over a box, a button or words


def _inches(name: str, title: str, first: str, some: Sequence[float]) -> Spread:
    return Spread(name, title, tuple((f"{n:g}", f"{n:g} inch") for n in some), first, ladder=True)


ACROSS = _inches("across", "How far to the side", "1.5", (0.5, 0.75, 1, 1.25, 1.5, 1.75, 2, 2.5, 3))
DOWN = _inches("down", "How far above or below", "0.75", (0.25, 0.5, 0.75, 1, 1.25, 1.5, 2, 2.5))
OFF = (1.5, 0.75)  # inches: what the two begin with
LABEL_OFF = 0.3  # of both distances: a label keeps so far from its target
SIZE = Spread(
    "small-size",
    "The small form's size",
    tuple(
        (f"{n:g}", "As it was" if n == 1 else f"{n:g} ×")
        for n in (0.6, 0.7, 0.8, 0.9, 1, 1.15, 1.3, 1.5, 1.75)
    ),
    "1",
    ladder=True,
)
BOTH, ONLY_FACE, ONLY_BARS = "both", "face", "bars"
SHOWS = Spread(
    "small-shows",
    "What the small form shows",
    ((BOTH, "Face and bars"), (ONLY_FACE, "Face only"), (ONLY_BARS, "Bars only")),
    BOTH,
)
SECOND = 0.6  # their lines and rings, against the main one's


@dataclass(frozen=True)
class Also:
    """A secondary target, and what its label says."""

    target: str
    says: str
    kind: str = TOGETHER
    tick: bool | None = None  # as the script says it, else as it fits

    @property
    def ticks(self) -> bool:
        """Whether its label has a check box. One that goes with its step needs none: it is there
        to be read. One that stays beyond it has to be told when it may go."""
        return self.kind == STANDING if self.tick is None else self.tick


@dataclass(frozen=True)
class Around:
    """What a step refers to beside its target. ``scope``: targets that belong to it. ``dim``: how
    much the rest is dimmed (None: as usual). ``options``: what the person may choose here, by the
    names of its spreads (``options``)."""

    scope: tuple[str, ...] = ()
    also: tuple[Also, ...] = ()
    dim: float | None = None
    options: tuple[str, ...] = ()

    @property
    def names(self) -> tuple[str, ...]:
        """What the step is about."""
        return (*self.scope, *(a.target for a in self.also if a.kind != STANDING))


ALONE = Around()


@dataclass(frozen=True)
class Stand:
    """``at``: the box. ``start`` to ``tip``: the line, whose arrow is at the tip (None: the target
    is framed, or there is none)."""

    at: Rect
    start: Point | None = None
    tip: Point | None = None


def end_for(at: Rect, around: bool, wants: str = FITS) -> str:
    """How the line ends at this target: an arrow at one thing; a ball on the edge of what is
    framed (``around``); a bracket at a row or a line of text, which an arrow would run into."""
    if wants != FITS:
        return wants
    if around:
        return BALL
    return BRACKET if at.height <= LOW and at.width >= FLAT * at.height else ARROW


def corners(r: Rect) -> tuple[Point, ...]:
    right, bottom = r.x + r.width, r.y + r.height
    return (r.x, r.y), (right, r.y), (r.x, bottom), (right, bottom)


def middles(r: Rect) -> tuple[Point, ...]:
    """The middle of each side: above, below, left and right."""
    x, y = r.x + r.width // 2, r.y + r.height // 2
    return (x, r.y), (x, r.y + r.height), (r.x, y), (r.x + r.width, y)


def starts(box: Rect, how: str = BEST) -> tuple[Point, ...]:
    """Where a line may leave the box. A label, or the box in its small form, is so low that its
    corners stand back for the middles of its ends, unless only corners are asked for."""
    if how == CORNERS:
        return corners(box)
    if how == MIDDLES or min(box.width, box.height) < SHORT:
        return middles(box)
    return (*corners(box), *middles(box))


def _long(target: Rect) -> bool:
    """A row, or something very wide: a bracket above or below it has only a part of its edge."""
    return target.width > LONG or (target.height <= LOW and target.width >= FLAT * target.height)


def tips(target: Rect, toward: Point | None = None) -> tuple[Point, ...]:
    """Where a line may meet it: the middle of each edge, the left and right one first. A row is met
    above or below where the line from ``toward`` comes to it, a little in from its ends."""
    right, bottom = target.x + target.width, target.y + target.height
    x, y = target.x + target.width // 2, target.y + target.height // 2
    if toward is not None and _long(target):
        inset = min(target.width // 2, INSET)
        x = min(max(toward[0], target.x + inset), right - inset)
    return (target.x, y), (right, y), (x, target.y), (x, bottom)


def _aslant(p: Point, q: Point, r: Rect) -> float:
    """What the line from ``p``, on the edge of ``r``, to ``q`` costs there, in px: how much farther
    it runs along that edge than away from it; from a corner, how far it runs back along ``r``; and
    its whole length if it runs into ``r``."""
    x, y = q[0] - p[0], q[1] - p[1]
    away = []
    if p[0] in (r.x, r.x + r.width):
        away.append((x if p[0] != r.x else -x, abs(y)))
    if p[1] in (r.y, r.y + r.height):
        away.append((y if p[1] != r.y else -y, abs(x)))
    if not away or all(out < 0 for out, _ in away):
        return math.hypot(x, y)
    if len(away) == 2:
        return float(sum(max(-out, 0) for out, _ in away))
    out, along = away[0]
    return max(along - out, 0.0)


def things(screen: ScreenMap) -> tuple[Rect, ...]:
    """What a line should not run over: the boxes of the graph, the buttons and the words."""
    return tuple(p.at for p in screen.parts if p.kind in (NODE, BUTTON, WORDS))


def _runs_over(a: Point, b: Point, r: Rect) -> bool:
    """Whether the line from ``a`` to ``b`` runs over the inside of ``r``."""
    t0, t1 = 0.0, 1.0
    for d, lo, hi in (
        (b[0] - a[0], r.x + 1 - a[0], r.x + r.width - 1 - a[0]),
        (b[1] - a[1], r.y + 1 - a[1], r.y + r.height - 1 - a[1]),
    ):
        if d == 0:
            if lo > 0 or hi < 0:
                return False
            continue
        t0, t1 = max(t0, min(lo / d, hi / d)), min(t1, max(lo / d, hi / d))
        if t0 > t1:
            return False
    return True


def line(
    box: Rect, target: Rect, how: str = BEST, over: Sequence[Rect] = ()
) -> tuple[Point, Point]:
    """The cleanest line from the box to the target, and so one that is drawn the same wherever it
    is asked for: a short one, which leaves the box and meets the target going away from them and
    not along them, meets a side sooner than the top or bottom, and runs over none of ``over``
    (``things``) if another way is not much longer. ``how``: where it may leave the box
    (``START``)."""
    upright = (target.y, target.y + target.height)
    sides = (target.x, target.x + target.width)

    def cost(pair: tuple[Point, Point]) -> float:
        a, b = pair
        long = math.dist(a, b)
        if b[1] in upright and b[0] not in sides:
            long *= UPRIGHT
        return long + SLANTS * (_aslant(a, b, box) + _aslant(b, a, target))

    pairs = sorted((cost((a, t)), (a, t)) for a in starts(box, how) for t in tips(target, a))
    if not over:
        return pairs[0][1]
    left, top = min(box.x, target.x), min(box.y, target.y)
    right = max(box.x + box.width, target.x + target.width)
    bottom = max(box.y + box.height, target.y + target.height)
    between = Rect(left, top, right - left, bottom - top)
    near = [r for r in over if shared(r, between) and not shared(r, target) and not shared(r, box)]
    best, least = pairs[0][1], math.inf
    for much, pair in pairs:
        if much >= least:
            break
        if any(_runs_over(*pair, r) for r in near):
            much *= OVER
        if much < least:
            best, least = pair, much
    return best


def bracket(tip: Point, target: Rect, span: str = WHOLE) -> tuple[Point, Point]:
    """The bracket along the edge of the target that the line meets at ``tip``: the whole of its
    left or right edge; above or below the whole width, or half of it around the middle (``SPAN``);
    of a row or something very wide a part of it, around the line."""
    right, bottom = target.x + target.width, target.y + target.height
    if tip[0] in (target.x, right):
        return (tip[0], target.y), (tip[0], bottom)
    if _long(target):
        return (max(tip[0] - INSET, target.x), tip[1]), (min(tip[0] + INSET, right), tip[1])
    half = target.width // (2 if span == WHOLE else 4)
    middle = target.x + target.width // 2
    return (middle - half, tip[1]), (middle + half, tip[1])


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


def _covering(at: Rect, screen: ScreenMap) -> float:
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


def _crossing(start: Point, tip: Point, screen: ScreenMap, focus: Rect) -> float:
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


def _too_near(at: Rect, target: Rect, off: tuple[float, float], inch: float) -> bool:
    x, y = gaps(at, target)
    return x < TOO_NEAR * off[0] * inch and y < TOO_NEAR * off[1] * inch


def _pointing(at: Rect, screen: ScreenMap, focus: Rect, off: tuple[float, float]) -> float:
    """What it costs to point from here. ``off``: how far it should be, to the side and up or down,
    in inches."""
    x, y = (gap / screen.inch for gap in gaps(at, focus))
    cost = AT_ALL if _too_near(at, focus, off, screen.inch) else 0.0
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
    how: str = BEST,
) -> Stand:
    """Where the box of ``size`` stands for the map's focus. ``last``: where it is now; ``reads``:
    the person is reading in it; ``off``: how far from the target, to the side and up or down, in
    inches; ``how``: where its line may leave it (``START``)."""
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
        cost += _covering(at, screen)
        if cost < least and pointed is not None:
            cost += _crossing(*line(at, pointed, how, over), screen, pointed)
        if cost < least:
            best, least = at, cost
    if pointed is None:
        return Stand(best)
    return Stand(best, *line(best, pointed, how, over))


def snuggle(
    box: Rect,
    labels: Sequence[tuple[tuple[int, int], Rect]],
    screen: ScreenMap,
    start: Point | None,
    gaps: Sequence[int] = (),
    taken: Sequence[Rect] = (),
    off: tuple[float, float] = OFF,
    how: str = BEST,
) -> list[Rect]:
    """Where each label stands, close against the box: ``labels`` are their sizes and targets. On
    the side where its line is short, off the other labels and off the place where the main line
    begins (``start``). ``gaps``: how far each stands off (else ``GAP``); ``taken``: what else is
    at the box; ``off``: how far the box stands from what it points at. A label keeps a share of
    that from its own target. ``how``: where a line may leave its label (``START``). No line
    crosses another or runs over a label, where that can be helped. The labels have their places
    before anything else that is at the box (D108): see ``fold``."""
    near = off[0] * LABEL_OFF, off[1] * LABEL_OFF
    over = things(screen)
    main = line(box, screen.focus, how, over) if start and screen.focus is not None else None
    ways = [main] if main is not None else []  # the lines there are: none crosses another
    out: list[Rect] = []
    for n, ((w, h), target) in enumerate(labels):
        gap = gaps[n] if gaps else GAP
        right, bottom = box.x + box.width, box.y + box.height
        xs = (box.x, box.x + (box.width - w) // 2, right - w)
        ys = (box.y, box.y + (box.height - h) // 2, bottom - h)
        spots = [Rect(x, y, w, h) for x in xs for y in (box.y - gap - h, bottom + gap)]
        spots += [Rect(x, y, w, h) for y in ys for x in (box.x - gap - w, right + gap)]
        for other in (*taken, *out):  # a second row, or further along
            spots += [
                Rect(other.x, other.y - GAP - h, w, h),
                Rect(other.x, other.y + other.height + GAP, w, h),
                Rect(other.x + other.width + GAP, other.y, w, h),
                Rect(other.x - GAP - w, other.y, w, h),
            ]

        def cost(at: Rect, target: Rect = target) -> float:
            a, b = line(at, target, how, over)
            total = math.dist(a, b) / screen.inch + _covering(at, screen)
            total += _crossing(a, b, screen, target)
            if any(shared(at, r) for r in (box, *taken, *out)) or not holds(screen.room, at):
                total += 1000.0
            if shared(at, target):  # which the map may not have: a standing one's is not in scope
                total += 100.0
            elif _too_near(at, target, near, screen.inch):
                total += TOO_CLOSE
            if start and shared(Rect(start[0] - GAP, start[1] - GAP, 2 * GAP, 2 * GAP), at):
                total += AT_ALL
            if any(_passes(a, b, r) for r in (box, *taken, *out)):
                total += AT_ALL
            if any(_passes(*way, at) or _cross(a, b, *way) for way in ways):
                total += AT_ALL
            return total

        out.append(min(spots, key=lambda at: (cost(at), at.x, at.y)))
        ways.append(line(out[-1], target, how, over))
    return out


def _cross(a: Point, b: Point, c: Point, d: Point) -> bool:
    """Whether the line from ``a`` to ``b`` crosses the one from ``c`` to ``d``."""

    def side(p: Point, q: Point, r: Point) -> int:
        turn = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return (turn > 0) - (turn < 0)

    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def fold(
    box: Rect,
    size: tuple[int, int],
    screen: ScreenMap,
    start: Point | None,
    taken: Sequence[Rect] = (),
    how: str = BEST,
    lines: Sequence[tuple[Point, Point]] = (),
) -> Rect:
    """Where a bubble of this size folds out of the box: at the side where it covers the least, in
    line with one of the box's edges, off the line to the target, and off the labels and their
    ``lines``: the labels are ``taken`` and have their places first (D108). Where none of these is
    free it slides along the box, or stands beyond a label."""
    (w, h), right, bottom = size, box.x + box.width, box.y + box.height
    spots = [Rect(x, y, w, h) for y in (box.y, bottom - h) for x in (right + GAP, box.x - GAP - w)]
    spots += [Rect(x, y, w, h) for x in (box.x, right - w) for y in (bottom + GAP, box.y - GAP - h)]
    level = set(spots)
    for i in range(1, SLIDES):
        x = box.x - w + round((box.width + w) * i / SLIDES)
        y = box.y - h + round((box.height + h) * i / SLIDES)
        spots += [Rect(right + GAP, y, w, h), Rect(box.x - GAP - w, y, w, h)]
        spots += [Rect(x, bottom + GAP, w, h), Rect(x, box.y - GAP - h, w, h)]
    for r in taken:  # or beyond a label, in line with one of its ends
        for x in (r.x, r.x + r.width - w):
            spots += [Rect(x, r.y - GAP - h, w, h), Rect(x, r.y + r.height + GAP, w, h)]
        spots += [Rect(r.x + r.width + GAP, r.y, w, h), Rect(r.x - GAP - w, r.y, w, h)]
    ends = None
    if start and screen.focus is not None:
        ends = line(box, screen.focus, how, things(screen))

    def cost(at: Rect) -> float:
        out = 0.0 if holds(screen.room, at) else 1000.0
        out += 1000.0 if any(shared(at, r) for r in (box, *taken)) else 0.0
        out += 0.0 if at in level else TOO_CLOSE
        out += AT_ALL * sum(_passes(*some, at) for some in (*lines, *([ends] if ends else [])))
        return out + _covering(at, screen)

    return min(spots, key=cost)  # of equal ones the first: at its right


def _passes(a: Point, b: Point, r: Rect) -> bool:
    """Whether the line runs over ``r``."""
    return any(
        r.x < a[0] + (b[0] - a[0]) * i / 40 < r.x + r.width
        and r.y < a[1] + (b[1] - a[1]) * i / 40 < r.y + r.height
        for i in range(1, 40)
    )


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


def glide_seconds(way: float, across: float, short: float) -> float:
    """How long it moves: ``short`` seconds for a short way, more for a long one, so that the eye
    can follow. ``across``: from corner to corner of the window."""
    return short * (1 + (SLOWEST - 1) * min(way / max(across, 1.0), 1.0))


def may_shrink(speaks: bool, choices: Sequence[str], reply: bool) -> bool:
    """Whether the box may be shown shrunk. ``speaks``: a voice reads its words."""
    return speaks and not reply and set(choices) <= {NEXT}


class Bars:
    """The last moments of the voice's loudness, the newest at the end. ``follow`` is told the time
    and may be called as often as one likes."""

    def __init__(self) -> None:
        self.levels: deque[float] = deque([0.0] * BARS, BARS)
        self._since: float | None = None

    def follow(self, loud: float | None, now: float) -> bool:
        """The voice is so loud now, 0 to 1 (None: it has ended). False: they are at rest."""
        if self._since is None or now - self._since > BARS * BAR_STEP:
            self._since = now - BAR_STEP
        while now - self._since >= BAR_STEP:
            self._since += BAR_STEP
            level = max(self.levels[-1] - BAR_STEP / BAR_FALLS, 0.0) if loud is None else loud
            self.levels.append(min(max(level, 0.0), 1.0))
        return any(self.levels)


__all__ = [
    "ALONE",
    "ARROW",
    "BALL",
    "BRACKET",
    "END",
    "OFF",
    "ACROSS",
    "DOWN",
    "SIZE",
    "SHOWS",
    "START",
    "SPAN",
    "bracket",
    "starts",
    "things",
    "gaps",
    "end_for",
    "DIM",
    "DIMMEST",
    "MOST_ALSO",
    "INSTEAD",
    "KINDS",
    "SECOND",
    "STANDING",
    "TOGETHER",
    "fold",
    "Also",
    "Around",
    "BARS",
    "FORMS",
    "FULL",
    "SHRUNK",
    "Bars",
    "Stand",
    "glide_seconds",
    "kept_at",
    "line",
    "may_shrink",
    "snuggle",
    "stand",
]
