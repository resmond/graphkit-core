"""The kind of step decides the move, and the way back stays in view (no Qt; qt-graphkit D70, the
vocabulary of the focus-stage draft).

When the focus moves to another node, a step to a node of the **same kind** (or layer) *slides*:
what stands around stays, the content moves along. A step to **another kind** *turns*: the
arrangement swings, so the person sees that the ground changed. ``WayBack`` keeps the nodes
stepped through, so the one before stays marked and a step back is always one press.

Which "kind" is meant is the host's: the layer in an arrangement, the node type in a graph view.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

SLIDE, TURN = "slide", "turn"

#: The phases of a move and their share of its time: what leaves fades, then everything moves,
#: then what comes fades in (the draft's 1.1 s, as shares of the host's pace).
PHASES: tuple[tuple[str, float], ...] = (("fade out", 0.3), ("move", 0.45), ("fade in", 0.25))


def step_kind(kind_before: str, kind_after: str) -> str:
    """``"slide"`` within one kind, ``"turn"`` to another."""
    return SLIDE if kind_before == kind_after else TURN


@dataclass(frozen=True)
class Step:
    before: str
    after: str
    move: str  # SLIDE or TURN


@dataclass
class WayBack:
    """The focus and the way it came: ``go`` adds a step, ``back`` takes one back."""

    kind_of: Callable[[str], str]
    path: list[str] = field(default_factory=list)

    @property
    def focus(self) -> str | None:
        return self.path[-1] if self.path else None

    @property
    def previous(self) -> str | None:
        """The node a step back would return to: the one kept marked in view."""
        return self.path[-2] if len(self.path) > 1 else None

    def go(self, node: str) -> Step | None:
        """Move the focus to ``node``; None when it is the focus already, or the first."""
        before = self.focus
        if before == node:
            return None
        if node in self.path:  # back to where one has been: the way is cut there
            del self.path[self.path.index(node) + 1 :]
        else:
            self.path.append(node)
        if before is None:
            return None
        return Step(before, node, step_kind(self.kind_of(before), self.kind_of(node)))

    def back(self) -> Step | None:
        if len(self.path) < 2:
            return None
        before = self.path.pop()
        node = self.path[-1]
        return Step(before, node, step_kind(self.kind_of(before), self.kind_of(node)))
