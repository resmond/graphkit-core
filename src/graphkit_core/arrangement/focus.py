"""A node's own lines, and what is not shown (no Qt; qt-graphkit D70).

A click on a node leaves only its own lines, through every layer: the links down to everything
it is derived from, and up to everything derived from it. The rest fade. Where a layer holds more
than fits, the first are shown and the rest are counted ("+14 more"), so nothing is hidden
without saying so. The same rules serve flat views, melds and stacks.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from graphkit_core.arrangement.layered import Layered, Link


@dataclass(frozen=True)
class OwnLines:
    """What stays lit when ``node`` is chosen: the elements on its lines, and the links."""

    node: str
    elements: frozenset[str]
    links: tuple[Link, ...]

    def lit(self, link: Link) -> bool:
        return link in self.links


def own_lines(layered: Layered, node: str) -> OwnLines:
    """The node's own lines through every layer: down what it is derived from, up what is
    derived from it (each followed on, not just the next step)."""
    down = set(layered.walk(node))
    up, todo = {node}, [node]
    while todo:
        a = todo.pop()
        for b in layered.derived_into(a):
            if b not in up:
                up.add(b)
                todo.append(b)
    links = tuple(
        k
        for k in layered.links
        if (k.derived in down and k.source in down) or (k.derived in up and k.source in up)
    )
    return OwnLines(node, frozenset(down | up), links)


@dataclass(frozen=True)
class Capped:
    """The first ``shown`` of a layer, and how many more there were."""

    shown: tuple[str, ...]
    more: int

    @property
    def says(self) -> str:
        """``"+14 more"``, or "" when everything is shown."""
        return f"+{self.more} more" if self.more else ""


def capped(ids: Sequence[str], most: int, first: Iterable[str] = ()) -> Capped:
    """At most ``most`` of ``ids``: those in ``first`` before the others, each kept in order."""
    if most < 0:
        raise ValueError("most is 0 or more")
    early = set(first)
    order = [i for i in ids if i in early] + [i for i in ids if i not in early]
    return Capped(tuple(order[:most]), max(0, len(order) - most))
