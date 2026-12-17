"""Rules: each gives one conclusion about a node, from its facts, its neighbours, the
conclusions of earlier rules and the situation.

A rule says what it ``needs`` of the node (its ``fact`` or ``edges``; what the situation says of
this one node: whether it is in the ``focus``, ``selected`` or ``marked``, its ``overlay`` values,
the ``lenses`` it is in; or another rule's conclusion) and what it ``uses`` of the situation as a
whole. That is all ``LiveGraph`` goes by: a node is asked again when something the rule needs
changed on it, every node when something it uses changed, and a conclusion that comes out the
same stops there. An edge's rule (``EdgeRule``) goes by the edge's own facts and the conclusions
about its ends.
"""

from __future__ import annotations

import heapq
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

from graphkit_core.model import TypeRegistry
from graphkit_core.perspective import (
    EdgeLook,
    Interest,
    NodeLook,
    Perspective,
    edge_look,
    node_look,
    tier_of,
)
from graphkit_core.perspective.palette import Palette, palette

if TYPE_CHECKING:
    from graphkit_core.live.graph import LiveEdge, LiveNode

# of a node, besides conclusions
GIVEN = frozenset({"fact", "edges", "focus", "selected", "marked", "overlay", "lenses"})
NO_TYPES = TypeRegistry()


class RuleError(ValueError):
    """Rules that cannot form a chain."""


@dataclass(frozen=True)
class Situation:
    """What holds for the whole view rather than for one node."""

    perspective: Perspective | None = None
    types: TypeRegistry = NO_TYPES
    palette: Palette = field(default_factory=palette)
    focus: frozenset[str] = frozenset()  # the focus nodes that are here
    selected: frozenset[str] = frozenset()
    marked: frozenset[str] = frozenset()  # drawn with the highlight border
    overlay: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)  # node id -> values
    lenses: Mapping[str, frozenset[str]] = field(default_factory=dict)  # name -> member ids
    # the rule set the person chose: the view's intent (D65); a perspective's rule may match it
    intent: str | None = None
    # automatic behaviour (D65): "Follow changes", the person's switch for reflow and follow
    # framing; and whether the person has taken the camera (zoomed or panned by hand since the
    # last automatic framing; any explicit fit gives it back)
    follow: bool = True
    camera_taken: bool = False

    @property
    def follows(self) -> bool:
        """Follow framing (D65): after a reflow the camera fits again, until the person takes
        it, and only while "Follow changes" is on."""
        return self.follow and not self.camera_taken

    @property
    def interest(self) -> Interest | None:
        return self.perspective.interest if self.perspective is not None else None

    @property
    def rules(self) -> tuple:
        """The perspective's rules in force (how things look: its own and the chosen rule
        set's), not the ones of this module."""
        return self.perspective.in_force if self.perspective is not None else ()

    @property
    def has_focus(self) -> bool:
        return bool(self.focus)

    @property
    def walked(self) -> tuple | None:
        """Along which edges distance is measured, and which way."""
        i = self.interest
        return None if i is None else (i.direction, None if i.follow is None else set(i.follow))


class AnyRule(Protocol):
    """A link of the chain: ``Rule``, or one that works on many nodes together."""

    gives: str
    needs: tuple[str, ...]
    uses: tuple[str, ...]

    def run(
        self, nodes: Iterable[LiveNode], situation: Situation, every: Collection[LiveNode]
    ) -> set[LiveNode]:
        """Work out ``gives`` for these nodes, and for any others that follow from them
        (``every``: all there are); returns those whose conclusion is another than before."""
        ...


@dataclass(frozen=True)
class Rule:
    """A rule about one node at a time: ``work(node, situation)`` is its conclusion."""

    gives: str
    work: Callable[[LiveNode, Situation], Any]
    needs: tuple[str, ...] = ("fact",)
    uses: tuple[str, ...] = ()

    def run(
        self, nodes: Iterable[LiveNode], situation: Situation, every: Collection[LiveNode] = ()
    ) -> set[LiveNode]:
        changed = set()
        for node in nodes:
            value = self.work(node, situation)
            if value != getattr(node, self.gives, None):
                setattr(node, self.gives, value)
                changed.add(node)
        return changed


def rule(
    gives: str, needs: Sequence[str] = ("fact",), uses: Sequence[str] = ()
) -> Callable[[Callable[[LiveNode, Situation], Any]], Rule]:
    """Make a function of a node and the situation the rule for ``gives``."""
    return lambda work: Rule(gives, work, tuple(needs), tuple(uses))


@dataclass(frozen=True)
class EdgeRule:
    """A rule about one edge: ``work(edge, situation)``, asked again when the edge's facts or
    one of the conclusions ``ends`` names changed on either end."""

    gives: str
    work: Callable[[LiveEdge, Situation], Any]
    ends: tuple[str, ...] = ()
    uses: tuple[str, ...] = ()

    def run(self, edges: Iterable[LiveEdge], situation: Situation) -> set[LiveEdge]:
        changed = set()
        for edge in edges:
            value = self.work(edge, situation)
            if value != getattr(edge, self.gives, None):
                setattr(edge, self.gives, value)
                changed.add(edge)
        return changed


class Distance:
    """Steps from the focus to each node, along the interest's edges; None: not reached.

    Another focus moves most distances, so then they are worked out afresh. After a change of
    edges only what it reaches is (``_mend``). A distance depends on the neighbours' distances,
    and in a circle two nodes could keep each other's value alive, so that goes in two passes.
    First, nearest first, every node that no longer has a neighbour one step nearer loses its
    distance, and the ones that leaned on it are looked at next. Then the shortest way to each
    of those, and to any node a new edge brought nearer, is found from what is left; there a
    distance can only get shorter, so it ends."""

    gives = "distance"
    needs = ("edges", "focus")
    uses = ("walked",)

    def run(
        self, nodes: Iterable[LiveNode], situation: Situation, every: Collection[LiveNode]
    ) -> set[LiveNode]:
        focus = situation.focus if situation.interest is not None else frozenset()
        nodes = set(nodes)
        if len(nodes) == len(every) or any((n.id in focus) != (n.distance == 0) for n in nodes):
            return self._afresh(situation, focus, every)
        return self._mend(nodes, situation)  # the focus, at 0, is as it was

    @staticmethod
    def _afresh(
        situation: Situation, focus: frozenset[str], every: Collection[LiveNode]
    ) -> set[LiveNode]:
        found: dict[LiveNode, int] = {n: 0 for n in every if n.id in focus}
        frontier, d = list(found), 0
        while frontier:
            d += 1
            further = []
            for node in frontier:
                for other in _steps(node, situation, forward=True):
                    if other not in found:
                        found[other] = d
                        further.append(other)
            frontier = further
        changed = set()
        for node in every:
            if node.distance != (now := found.get(node)):
                node.distance = now
                changed.add(node)
        return changed

    @staticmethod
    def _mend(open_: set[LiveNode], situation: Situation) -> set[LiveNode]:
        before: dict[LiveNode, int | None] = {}

        # 1. what no longer holds, nearest first (an edge leads exactly one step further)
        levels: dict[int, set[LiveNode]] = {}
        for node in open_:
            if node.distance is not None:
                levels.setdefault(node.distance, set()).add(node)
        while levels:
            d = min(levels)
            for node in levels.pop(d):
                if node.distance != d or _holds(node, d, situation):
                    continue
                before.setdefault(node, d)
                node.distance = None
                open_.add(node)
                for other in _steps(node, situation, forward=True):
                    if other.distance == d + 1:
                        levels.setdefault(d + 1, set()).add(other)

        # 2. the shortest way from what is left
        heap: list[tuple[int, int, LiveNode]] = []
        tie = 0  # nodes are not compared

        def offer(node: LiveNode, d: int) -> None:
            nonlocal tie
            if node.distance is None or d < node.distance:
                tie += 1
                heapq.heappush(heap, (d, tie, node))

        for node in open_:
            near = [n.distance for n in _steps(node, situation, forward=False)]
            near = [d for d in near if d is not None]
            if near:
                offer(node, min(near) + 1)
        while heap:
            d, _, node = heapq.heappop(heap)
            if node.distance is not None and node.distance <= d:
                continue
            before.setdefault(node, node.distance)
            node.distance = d
            for other in _steps(node, situation, forward=True):
                offer(other, d + 1)
        return {n for n, was in before.items() if n.distance != was}


def _holds(node: LiveNode, d: int, situation: Situation) -> bool:
    """Whether a neighbour one step nearer still gives the node its distance."""
    return d == 0 or any(n.distance == d - 1 for n in _steps(node, situation, forward=False))


def _steps(node: LiveNode, situation: Situation, forward: bool) -> Iterator[LiveNode]:
    """The nodes one step further from the focus (``forward``) or nearer to it."""
    interest = situation.interest
    if interest is None:
        return
    follow = interest.follow
    if interest.direction in ("out", "both"):
        for e in node.out if forward else node.into:
            if follow is None or e.type in follow:
                yield e.target if forward else e.source
    if interest.direction in ("in", "both"):
        for e in node.into if forward else node.out:
            if follow is None or e.type in follow:
                yield e.source if forward else e.target


distance = Distance()


@rule(gives="tier", needs=("distance",), uses=("interest", "has_focus"))
def tier(node: LiveNode, situation: Situation) -> str | None:
    """focus, context or background, as the interest groups the distances."""
    if situation.interest is None:
        return None
    return tier_of(situation.interest, situation.has_focus, node.distance)


def _look(node: LiveNode, situation: Situation) -> NodeLook:
    """How the node is drawn. Without its place (``perspective.arranged_looks``), and without
    its distance, which no rule of a perspective can ask for: ``LiveGraph.looks`` adds it."""
    i = node.id
    return node_look(
        situation.rules,
        node.fact,
        situation.types.node_type(node.fact.type),
        selected=i in situation.selected,
        tier=node.tier,
        extra=situation.overlay.get(i),
        lenses=situation.lenses,
        marked=i in situation.marked,
        intent=situation.intent,
        types=situation.types,
    )


def _line(edge: LiveEdge, situation: Situation) -> EdgeLook:
    ends = (edge.source.opacity, edge.target.opacity)
    return edge_look(situation.rules, edge.fact, situation.types.edge_type(edge.type), ends)


SHOWN_BY = ("rules", "types", "palette", "intent")  # what every look uses of the situation
look = Rule(
    "look",
    _look,
    needs=("fact", "tier", "selected", "marked", "overlay", "lenses"),
    uses=SHOWN_BY,
)
# all that a line takes from its ends, so that another colour of a node stops here
opacity = Rule("opacity", lambda node, situation: node.look.opacity, needs=("look",))
line = EdgeRule("look", _line, ends=("opacity",), uses=SHOWN_BY)

FIRST_RULES: tuple[AnyRule | EdgeRule, ...] = (distance, tier, look, opacity, line)


def chain(steps: Iterable[AnyRule]) -> tuple[AnyRule, ...]:
    """The nodes' rules in an order in which each comes after those whose conclusions it
    needs."""
    waiting = list(steps)
    gives = [s.gives for s in waiting]
    twice = {g for g in gives if gives.count(g) > 1}
    if twice:
        raise RuleError(f"more than one rule gives {sorted(twice)}")
    if taken := set(gives) & (GIVEN | {"id", "out", "into"}):
        raise RuleError(f"a rule cannot give {sorted(taken)}: no conclusion")
    for s in waiting:
        if unknown := set(s.needs) - GIVEN - set(gives):
            raise RuleError(f"{s.gives}: no rule gives {sorted(unknown)}")
    done, out = set(GIVEN), []
    while waiting:
        ready = [s for s in waiting if set(s.needs) <= done]
        if not ready:
            raise RuleError(f"these rules need each other: {sorted(s.gives for s in waiting)}")
        out += ready
        done |= {s.gives for s in ready}
        waiting = [s for s in waiting if s not in ready]
    return tuple(out)
