"""The lines of the speaking box and of its labels (no Qt; unit 6, qt-graphkit D106 to D108): where
a line leaves, where it meets its target, how it ends, and what it may not run over.

- **It is the cleanest one there is** (``line``). It leaves the box at a corner or at the middle
  of a side (``starts``): the middle where the target lies straight out from that side, a corner
  where it lies aslant. A label is low, so its line leaves at the middle of an end. It meets the
  target at the middle of an edge (``tips``), a side sooner than the top or bottom, runs along
  neither the edge it leaves nor the one it meets, and goes around a box that lies in its way if
  it can (``things``).
- **Where it ends** is what the person picked, or follows from what is there (``end_for`` with
  ``FITS``): an arrow at one thing, a ball on the edge of a frame, a bracket at a row.
- **A bracket** lies along the whole edge that the line meets (``bracket``); of a row, or of
  something very wide, only along a part of it, where the line comes to it.

One line rule for all that is drawn and weighed: where the box stands, where a label stands and
where the options fold out all ask ``line``, so the line that is weighed is the one that is seen.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from graphkit_core.screen_map import BUTTON, NODE, WORDS, ScreenMap, passes, shared
from graphkit_core.space import Rect

Point = tuple[int, int]

INSET = 40  # px along a wide target's edge: where the arrow meets it
ARROW, BALL, BRACKET = ENDS = ("arrow", "ball", "bracket")  # where a line ends (D106)
FITS = "fits"
LOW, FLAT = 90, 5  # px: a row is no higher, and so many times as wide
LONG = 480  # px: of an edge that is longer, a bracket above or below has only a part
# where the line leaves the box (D108): at one of eight places, or only at some of them
BEST, CORNERS, MIDDLES = "best", "corners", "middles"
WHOLE, HALF = "whole", "half"
UPRIGHT = 1.15  # times as long: what a line to the top or bottom edge counts, against one to a side
SLANTS = 1.0  # times what a line runs along the side it leaves or meets, beyond what it goes away
SHORT = 64  # px: something lower or narrower has its lines at the middles of its sides only
OVER = 2.5  # times as long: what a line counts that runs over a box, a button or words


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


def runs_over(a: Point, b: Point, r: Rect) -> bool:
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
        if any(runs_over(*pair, r) for r in near):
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


def cross(a: Point, b: Point, c: Point, d: Point) -> bool:
    """Whether the line from ``a`` to ``b`` crosses the one from ``c`` to ``d``."""

    def side(p: Point, q: Point, r: Point) -> int:
        turn = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return (turn > 0) - (turn < 0)

    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


__all__ = [
    "ARROW",
    "BALL",
    "BEST",
    "BRACKET",
    "CORNERS",
    "ENDS",
    "FITS",
    "HALF",
    "INSET",
    "MIDDLES",
    "WHOLE",
    "Point",
    "bracket",
    "corners",
    "cross",
    "end_for",
    "line",
    "middles",
    "passes",
    "runs_over",
    "starts",
    "things",
    "tips",
]
