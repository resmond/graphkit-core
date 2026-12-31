"""What a step refers to beside its target (no Qt; unit 7, qt-graphkit D104 to D108): secondary
targets and their three kinds, where their labels stand, and what is dimmed.

**Secondary targets.** Each has a label close against the box (``snuggle``), where its own line
begins. It may have a check box (``Also.ticks``); a tick means "got it". ``Around.also`` says what
there is. A label is of one of three kinds (``KINDS``): it adds to the main target, it stands
instead of one, or it has nothing to do with the step and stays until it is ticked.

**The labels have their places before anything else that is at the box,** each on the side of its
own target; no line crosses another or runs over a label, where that can be helped.

**What is not referred to is dimmed** by ``Around.dim`` (``DIM`` where the script says nothing).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from graphkit_core.screen_map import ScreenMap, holds, passes, shared
from graphkit_core.space import Rect
from graphkit_core.speaking_box.lines import BEST, Point, cross, line, things
from graphkit_core.speaking_box.stand import AT_ALL, OFF, covering, crossing, too_near

DIM = 0.3  # of the window's ground, over what is not referred to
DIMMEST = 0.6
MOST_ALSO = 3  # secondary targets
TOO_CLOSE = 4.0  # inches: what it costs a label to stand closer to its target than it should
GAP = 4  # px between the box and a label, and between two labels
APART = 28  # px: a label that has nothing to do with the step stands so far from the box
# a label's kind: it goes with the main target; it is one of several equal ones, with no main
# target; or it is there whatever the step is about, until the person ticks it
TOGETHER, INSTEAD, STANDING = KINDS = ("together", "instead", "standing")
MOST_STANDING = 2
LABEL_OFF = 0.3  # of both distances: a label keeps so far from its target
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
    before anything else that is at the box (D108): see ``options.fold``."""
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
            total = math.dist(a, b) / screen.inch + covering(at, screen)
            total += crossing(a, b, screen, target)
            if any(shared(at, r) for r in (box, *taken, *out)) or not holds(screen.room, at):
                total += 1000.0
            if shared(at, target):  # which the map may not have: a standing one's is not in scope
                total += 100.0
            elif too_near(at, target, near, screen.inch):
                total += TOO_CLOSE
            if start and shared(Rect(start[0] - GAP, start[1] - GAP, 2 * GAP, 2 * GAP), at):
                total += AT_ALL
            if any(passes(a, b, r) for r in (box, *taken, *out)):
                total += AT_ALL
            if any(passes(*way, at) or cross(a, b, *way) for way in ways):
                total += AT_ALL
            return total

        out.append(min(spots, key=lambda at: (cost(at), at.x, at.y)))
        ways.append(line(out[-1], target, how, over))
    return out


__all__ = [
    "ALONE",
    "APART",
    "DIM",
    "DIMMEST",
    "GAP",
    "INSTEAD",
    "KINDS",
    "MOST_ALSO",
    "MOST_STANDING",
    "SECOND",
    "STANDING",
    "TOGETHER",
    "Also",
    "Around",
    "snuggle",
]
