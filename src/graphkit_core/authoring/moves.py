"""Trying a move and going back (qt-graphkit D68, no Qt): the unfolding draft's moves on a graph,
for Tuning's "◀ Back" and "Try a move ▶".

A **move** takes the focus to another node, played as the Node Transition Behaviors say
(``focus_change``). ``move`` says who **stays** (and travels), who **leaves** and who **comes**;
the new focus keeps its place and the rest is laid out round it, so the view has somewhere to
glide. A ``Trail`` is the foci visited, back and forward like a browser; ``next_stop`` is where
"Try a move" goes next: the first neighbour not visited yet. In the authoring view the foci are
the query's variables and a move moves its cursor.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from graphkit_core.authoring.query import Query

Pos = tuple[float, float]


@dataclass(frozen=True)
class Move:
    """From one picture to the next: who stays (and travels), who leaves, who comes."""

    stay: tuple[str, ...]
    leave: tuple[str, ...]
    come: tuple[str, ...]
    before: Mapping[str, Pos]
    after: Mapping[str, Pos]


def move(before: Mapping[str, Pos], after: Mapping[str, Pos], focus: str) -> Move:
    """``before``: where the nodes stand now; ``after``: the new layout, anywhere. The new focus
    keeps the place it has now (if it is shown) and the new layout is shifted round it."""
    fx, fy = before.get(focus, after.get(focus, (0.0, 0.0)))
    ax, ay = after.get(focus, (0.0, 0.0))
    placed = {k: (x - ax + fx, y - ay + fy) for k, (x, y) in after.items()}
    return Move(
        stay=tuple(k for k in after if k in before),
        leave=tuple(k for k in before if k not in after),
        come=tuple(k for k in after if k not in before),
        before=dict(before),
        after=placed,
    )


@dataclass
class Trail:
    """The foci visited, with a place in them: back and forward like a browser."""

    stops: list[str] = field(default_factory=list)
    at: int = 0

    def go(self, focus: str) -> None:
        if self.stops and self.stops[self.at] == focus:
            return
        self.stops = self.stops[: self.at + 1] + [focus]
        self.at = len(self.stops) - 1

    def back(self) -> str | None:
        if self.at == 0:
            return None
        self.at -= 1
        return self.stops[self.at]

    def forward(self) -> str | None:
        if self.at >= len(self.stops) - 1:
            return None
        self.at += 1
        return self.stops[self.at]

    def here(self) -> str:
        return self.stops[self.at] if self.stops else ""

    @property
    def can_go_back(self) -> bool:
        return self.at > 0


def next_stop(neighbours: Sequence[str], tried: Sequence[str]) -> str | None:
    """For "Try a move": the first neighbour not visited yet."""
    return next((n for n in neighbours if n not in tried), None)


def neighbours(q: Query, name: str) -> list[str]:
    """A query variable's neighbours, as "Try a move" visits them: the variables reached from
    it, then the one it was reached from."""
    parent = q.var(name).parent
    return [*q.children(name), *([parent] if parent else [])]


def try_move(q: Query, trail: Trail) -> str | None:
    """Where "Try a move" goes from the query's cursor: forward on the trail if it can, else the
    first neighbour not visited yet, else any variable not visited yet (None: all were)."""
    if not trail.stops or trail.here() != q.cursor:
        trail.go(q.cursor)
    ahead = trail.forward()
    if ahead is not None:
        return ahead
    to = next_stop(neighbours(q, q.cursor), trail.stops) or next_stop(
        [v.name for v in q.vars], trail.stops
    )
    if to is not None:
        trail.go(to)
    return to
