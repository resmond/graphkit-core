"""Where a fold-out stands at what it belongs to (no Qt; unit 8, qt-graphkit D105 to D108, D120):
the options of the speaking box.

It knows nothing of what it folds out of: the caller says what covering a place costs
(``covering``), which lines it should keep off (``lines``) and what else stands there (``taken``).

**Below first** (the owner, in the live review of 2026-12-31: above the box "does not seem
correct"). It stands under the box, at its left end or at its right end. Beside the box where
below is outside the window, on a label, on a line, or over more than a little of what is there
(``BESIDE``), and there it does not reach above the box's top edge if it can help it
(``HIGHER``). Above only at the last (``ABOVE``): where below and beside would lie on a line, or
over something that is meant or in use, which costs a caller's ``covering`` more than that.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from graphkit_core.screen_map import holds, passes, shared
from graphkit_core.space import Rect

Point = tuple[int, int]

GAP = 4  # px between the fold-out and what it belongs to, or what else stands there
SLIDES = 12  # places along each side that it tries
NOT_LEVEL = 4.0  # what it costs to stand elsewhere than in line with one of the edges
ON_A_LINE = 20.0  # for each line that it would lie on
BESIDE = 6.0  # to stand beside it and not below
HIGHER = 4.0  # and there, to reach above its top edge
ABOVE = 19.0  # to stand above it: less than lying on a line, or on anything that is meant


def fold(
    box: Rect,
    size: tuple[int, int],
    room: Rect,
    covering: Callable[[Rect], float],
    taken: Sequence[Rect] = (),
    lines: Sequence[tuple[Point, Point]] = (),
) -> Rect:
    """Where a fold-out of this size stands at ``box``, whole in ``room``: below it, else beside
    it, above it only at the last; there where it covers the least (``covering``: what a place
    costs), in line with one of the box's edges, off the ``lines`` and off what is ``taken``,
    which had its places first (D108). Where none of these is free it slides along the box, or
    stands beyond one of ``taken``."""
    (w, h), right, bottom = size, box.x + box.width, box.y + box.height
    spots = [Rect(x, bottom + GAP, w, h) for x in (box.x, right - w)]  # below: left end, right end
    spots += [Rect(x, y, w, h) for y in (bottom - h, box.y) for x in (right + GAP, box.x - GAP - w)]
    spots += [Rect(x, box.y - GAP - h, w, h) for x in (box.x, right - w)]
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

    def side(at: Rect) -> float:
        if at.y >= bottom:
            return 0.0
        if at.y + at.height <= box.y:
            return ABOVE
        return BESIDE + (HIGHER if at.y < box.y else 0.0)

    def cost(at: Rect) -> float:
        out = 0.0 if holds(room, at) else 1000.0
        out += 1000.0 if any(shared(at, r) for r in (box, *taken)) else 0.0
        out += 0.0 if at in level else NOT_LEVEL
        out += ON_A_LINE * sum(passes(*some, at) for some in lines)
        return out + side(at) + covering(at)

    return min(spots, key=cost)  # of equal ones the first: below, at its left end


__all__ = ["fold"]
