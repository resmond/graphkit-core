"""Where the backstage graph's cards go, and the boxes that hold some of them (D36).

The chain runs left to right, in the order it acts. Two kinds of part sit in a **box**:

- **Rules**: the Rules card heads its box, and its rules stand under it, top to bottom, in
  the order they apply (each later one overriding the earlier). Chained by NEXT edges.
- **Staging** (title open for discussion): the stages that decide where and how the nodes
  appear (shape, camera, roll-out, change steps), side by side in a titled box.

Everything outside the chain (the Why card) goes under it. Positions are each card's top-left
corner, from the cards' drawn sizes, so a card that grows (its controls open inside it) pushes
the others along and its box grows with it. No UI toolkit: the view asks for this layout.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from graphkit_core.model import Graph
from graphkit_core.perspective.compose import Box

STAGING = ("stage:shape", "stage:camera", "stage:roll_out", "stage:steps")
STAGING_TITLE = "Staging"  # a working name (D36): the owner chooses
GAP = 70.0  # between the parts of the chain
SAID_GAP = 150.0  # before a part whose incoming edge says something (a walk step, D37)
INNER_GAP = 26.0  # between the cards in a box
PAD = 16.0  # inside a box, around its cards
TITLE = 30.0  # a titled box's heading

Size = Callable[[str], tuple[float, float]]


@dataclass(frozen=True)
class Placed:
    positions: Mapping[str, tuple[float, float]] = field(default_factory=dict)
    boxes: tuple[Box, ...] = ()


@dataclass
class _Unit:
    members: list[str]
    head: str | None = None  # a card heading the box (Rules)
    title: str = ""  # a titled box (Staging)
    w: float = 0.0
    h: float = 0.0
    sizes: list[tuple[float, float]] = field(default_factory=list)  # the members'
    head_h: float = 0.0

    @property
    def boxed(self) -> bool:
        return self.head is not None or bool(self.title)


def chain_of(graph: Graph) -> list[str]:
    """The cards joined by THEN edges, first to last."""
    then = {e.source: e.target for e in graph.edges.values() if e.type == "THEN"}
    starts = [n for n in then if n not in set(then.values())]
    order: list[str] = []
    n = starts[0] if starts else next(iter(graph.nodes), None)
    while n is not None and n not in order:
        order.append(n)
        n = then.get(n)
    return order


def backstage_layout(graph: Graph, size: Size) -> Placed:
    """Positions (top-left corners) for every card of ``graph`` and the boxes around the
    Rules and Staging cards, from each card's drawn ``size(id) -> (width, height)``."""
    rules = sorted(
        (n for n in graph.nodes if n.startswith("rule:")), key=lambda n: int(n.split(":")[1])
    )
    units: list[_Unit] = []
    for n in chain_of(graph):
        if n == "stage:rules":
            units.append(_Unit(rules, head=n))
        elif n in STAGING:
            if not units or units[-1].title != STAGING_TITLE:
                units.append(_Unit([], title=STAGING_TITLE))
            units[-1].members.append(n)
        else:
            units.append(_Unit([n]))
    for u in units:
        _measure(u, size)
    positions: dict[str, tuple[float, float]] = {}
    boxes: list[Box] = []
    said = {e.target for e in graph.edges.values() if e.type == "THEN" and "label" in e.properties}
    x = 0.0
    for k, u in enumerate(units):
        if k and (u.head or u.members[0]) in said:
            x += SAID_GAP - GAP
        _place(u, x, 0.0, positions, boxes)
        x += u.w + GAP
    below = max((u.h for u in units), default=0.0) + GAP
    x = 0.0
    for n in graph.nodes:  # the rest (a Why card) under the chain
        if n not in positions:
            positions[n] = (x, below)
            x += size(n)[0] + GAP
    return Placed(positions, tuple(boxes))


def _measure(u: _Unit, size: Size) -> None:
    if not u.boxed:
        u.w, u.h = size(u.members[0])
        return
    u.sizes = sizes = [size(m) for m in u.members]
    if u.head is not None:  # a column under its heading card
        hw, hh = size(u.head)
        u.head_h = hh
        widths = [hw, *(w for w, _ in sizes)]
        u.w = max(widths) + 2 * PAD
        u.h = PAD + hh + sum(INNER_GAP + h for _, h in sizes) + PAD
    else:  # a titled row
        u.w = sum(w for w, _ in sizes) + INNER_GAP * max(len(sizes) - 1, 0) + 2 * PAD
        u.h = TITLE + max((h for _, h in sizes), default=0.0) + 2 * PAD


def _place(
    u: _Unit,
    x: float,
    y: float,
    positions: dict[str, tuple[float, float]],
    boxes: list[Box],
) -> None:
    if not u.boxed:
        positions[u.members[0]] = (x, y)
        return
    boxes.append(Box(x, y, x + u.w, y + u.h, u.title, 0, u.head))
    if u.head is not None:
        positions[u.head] = (x + PAD, y + PAD)
        cy = y + PAD + u.head_h + INNER_GAP
        for m, (_, h) in zip(u.members, u.sizes, strict=True):
            positions[m] = (x + PAD, cy)
            cy += h + INNER_GAP
    else:
        cx = x + PAD
        for m, (w, _) in zip(u.members, u.sizes, strict=True):
            positions[m] = (cx, y + TITLE + PAD)
            cx += w + INNER_GAP
