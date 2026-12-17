"""``LiveGraph``: live nodes and edges kept in step with a ``Graph``, and the rules run on them.

A live node refers to its edges and they to their ends, so a rule goes from node to node without
looking anything up. Facts are the graph's own ``Node`` and ``Edge``, not copies; a reload
replaces them and the conclusions stay until a rule gives another.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any

from graphkit_core.live.rules import (
    FIRST_RULES,
    NO_TYPES,
    AnyRule,
    EdgeRule,
    RuleError,
    Situation,
    chain,
)
from graphkit_core.model import Edge, Graph, GraphChange, Node, TypeRegistry
from graphkit_core.perspective import (
    EdgeLook,
    Interest,
    Looks,
    NodeLook,
    Perspective,
    arranged_looks,
    focus_of,
)
from graphkit_core.perspective.palette import palette


class LiveNode:
    """One node: its facts, its live edges, and the conclusions the rules gave it (attributes
    named by ``AnyRule.gives``; the first ones have a place of their own, any other may come)."""

    __slots__ = ("fact", "out", "into", "distance", "tier", "look", "opacity", "__dict__")

    def __init__(self, fact: Node) -> None:
        self.fact = fact
        self.out: set[LiveEdge] = set()
        self.into: set[LiveEdge] = set()
        self.distance: int | None = None
        self.tier: str | None = None
        self.look: NodeLook | None = None
        self.opacity: float | None = None

    @property
    def id(self) -> str:
        return self.fact.id

    def __repr__(self) -> str:
        return f"<LiveNode {self.id!r} distance={self.distance} tier={self.tier}>"


class LiveEdge:
    """One edge, with its ends as live nodes."""

    __slots__ = ("fact", "source", "target", "look", "__dict__")

    def __init__(self, fact: Edge, source: LiveNode, target: LiveNode) -> None:
        self.fact, self.source, self.target = fact, source, target
        self.look: EdgeLook | None = None

    @property
    def id(self) -> str:
        return self.fact.id

    @property
    def type(self) -> str:
        return self.fact.type

    def __repr__(self) -> str:
        return f"<LiveEdge {self.source.id!r} -{self.type}-> {self.target.id!r}>"


@dataclass(frozen=True)
class LiveChange:
    """What one change came to. ``nodes`` and ``edges``: what is different about each one it
    reached (``fact``, another of ``rules.GIVEN``, or a conclusion's name); a new one counts as
    changed."""

    nodes: Mapping[LiveNode, frozenset[str]] = field(default_factory=dict)
    added: frozenset[LiveNode] = frozenset()
    removed: frozenset[LiveNode] = frozenset()
    edges: Mapping[LiveEdge, frozenset[str]] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return bool(self.nodes or self.removed or self.edges)

    def of(self, *names: str) -> set[LiveNode]:
        """The nodes on which one of these is different."""
        return {n for n, what in self.nodes.items() if not what.isdisjoint(names)}

    def edges_of(self, *names: str) -> set[LiveEdge]:
        """The edges on which one of these is different."""
        return {e for e, what in self.edges.items() if not what.isdisjoint(names)}


LiveListener = Callable[[LiveChange], None]


class LiveGraph:
    """Use it on one thread, the one that changes the graph."""

    def __init__(self, graph: Graph, rules: Iterable[AnyRule | EdgeRule] = FIRST_RULES) -> None:
        rules = tuple(rules)
        self.graph = graph
        self.rules = chain(r for r in rules if not isinstance(r, EdgeRule))
        self.edge_rules = tuple(r for r in rules if isinstance(r, EdgeRule))
        for r in self.edge_rules:
            if unknown := set(r.ends) - {x.gives for x in self.rules}:
                raise RuleError(f"an edge's {r.gives}: no rule gives {sorted(unknown)}")
        self.situation = Situation()
        self._selected: tuple[str, ...] = ()  # in the order given
        self._nodes: dict[str, LiveNode] = {}
        self._edges: dict[str, LiveEdge] = {}
        self._listeners: list[LiveListener] = []
        self._depth = 0  # of open batches
        self._news: dict[str, set[LiveNode]] = {}  # fact, edges, focus -> where it changed
        self._new_edges: set[LiveEdge] = set()
        self._added: set[LiveNode] = set()
        self._removed: set[LiveNode] = set()
        self._ran_for = self.situation  # the situation the conclusions hold for
        self._unfinished = False  # a rule failed halfway: ask every node again
        self._graph_changed(
            GraphChange(
                added_nodes=list(graph.nodes.values()), added_edges=list(graph.edges.values())
            )
        )
        self._stop = graph.subscribe(self._graph_changed)

    @property
    def nodes(self) -> Mapping[str, LiveNode]:
        return MappingProxyType(self._nodes)

    @property
    def edges(self) -> Mapping[str, LiveEdge]:
        return MappingProxyType(self._edges)

    def close(self) -> None:
        """Stop following the graph."""
        self._stop()

    def subscribe(self, listener: LiveListener) -> Callable[[], None]:
        """Call ``listener`` once per change that reached anything; returns the way to stop."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener) if listener in self._listeners else None

    @contextmanager
    def batch(self) -> Iterator[None]:
        """Run the rules once, after everything changed inside."""
        self._depth += 1
        try:
            yield
        finally:
            self._depth -= 1
            if not self._depth:
                self._run()

    def look_from(
        self,
        perspective: Perspective | None,
        selected: Iterable[str] = (),
        *,
        types: TypeRegistry | None = None,
        overlay: Mapping[str, Mapping[str, Any]] | None = None,
        lenses: Mapping[str, Iterable[str]] | None = None,
        highlight: Iterable[str] = (),
    ) -> None:
        """Look at the graph so: the arguments of ``perspective.resolve``, all of them anew."""
        with self.batch():
            self._selected = tuple(selected)
            self._see(
                Situation(
                    perspective,
                    types or NO_TYPES,
                    palette(),
                    frozenset(focus_of(_interest(perspective), self._selected, self._nodes)),
                    frozenset(self._selected),
                    frozenset(highlight),
                    {k: dict(v) for k, v in (overlay or {}).items()},
                    {k: frozenset(v) for k, v in (lenses or {}).items()},
                    perspective.chosen if perspective is not None else None,
                    self.situation.follow,
                    self.situation.camera_taken,
                )
            )

    def set_follow(self, on: bool) -> None:
        """ "Follow changes" (D65): off, the layout no longer reflows and the camera no longer
        follows; the view's places stay as they are until it is on again."""
        if on != self.situation.follow:
            self._see(replace(self.situation, follow=on))

    def take_camera(self, taken: bool = True) -> None:
        """The person zoomed or panned by hand (True), or asked for a fit (False): follow
        framing waits while the person has the camera (D65)."""
        if taken != self.situation.camera_taken:
            self._see(replace(self.situation, camera_taken=taken))

    @property
    def focus(self) -> tuple[str, ...]:
        """The focus nodes, in the order they were selected or listed."""
        return focus_of(self.situation.interest, self._selected, self._nodes)

    def looks(self, size: Callable[[str], tuple[float, float] | None] | None = None) -> Looks:
        """Everything as ``perspective.resolve`` gives it, with the nodes' places. ``size``: a
        node's drawn width and height, for a pose."""
        nodes = {}
        for i in self.graph.nodes:
            node = self._nodes[i]
            far = node.distance is not None
            nodes[i] = replace(node.look, distance=node.distance) if far else node.look
        edges = {i: self._edges[i].look for i in self.graph.edges}
        perspective = self.situation.perspective
        arrangement = perspective.arrangement if perspective is not None else None
        if arrangement is not None and arrangement.reflows and not self.situation.follow:
            perspective = replace(perspective, arrangement=replace(arrangement, room=False))
        return arranged_looks(perspective, self.graph, nodes, edges, self.focus, size)

    # ---- following the graph ---------------------------------------------------------
    def _graph_changed(self, change: GraphChange) -> None:
        """Each node and edge the change names is made as the graph has it now. Its lists do
        not say in which order things happened, so they are not replayed."""
        with self.batch():
            named = [n.id for n in (*change.added_nodes, *change.updated_nodes)]
            edge_ids = (*change.removed_edges, *(e.id for e in change.added_edges))
            for edge_id in dict.fromkeys(edge_ids):
                now = self.graph.edges.get(edge_id)
                live = self._edges.get(edge_id)
                if live is not None and live.fact is not now:
                    self._drop_edge(live)
            for node_id in dict.fromkeys((*change.removed_nodes, *named)):
                now = self.graph.nodes.get(node_id)
                live = self._nodes.get(node_id)
                if now is None:
                    if live is not None:
                        self._drop_node(live)
                elif live is None:
                    live = self._nodes[node_id] = LiveNode(now)
                    self._added.add(live)
                elif live.fact is not now:
                    live.fact = now
                    self._note("fact", live)
            for edge in change.added_edges:
                now = self.graph.edges.get(edge.id)
                if now is not None and edge.id not in self._edges:
                    self._add_edge(now)
            self._refocus()

    def _add_edge(self, fact: Edge) -> None:
        a, b = self._nodes[fact.source], self._nodes[fact.target]
        live = self._edges[fact.id] = LiveEdge(fact, a, b)
        a.out.add(live)
        b.into.add(live)
        self._new_edges.add(live)
        self._note("edges", a, b)

    def _drop_edge(self, live: LiveEdge) -> None:
        del self._edges[live.id]
        live.source.out.discard(live)
        live.target.into.discard(live)
        self._new_edges.discard(live)
        self._note("edges", live.source, live.target)

    def _drop_node(self, live: LiveNode) -> None:
        for e in (*live.out, *live.into):
            if e.id in self._edges:
                self._drop_edge(e)
        del self._nodes[live.id]
        if live in self._added:
            self._added.discard(live)
        else:
            self._removed.add(live)

    def _refocus(self) -> None:
        """A focus node may have come or gone."""
        focus = frozenset(self.focus)
        if focus != self.situation.focus:
            self._see(replace(self.situation, focus=focus))

    def _see(self, now: Situation) -> None:
        """Note the nodes of which the situation says something else than before."""
        was, self.situation = self.situation, now
        news = {
            "focus": was.focus ^ now.focus,
            "selected": was.selected ^ now.selected,
            "marked": was.marked ^ now.marked,
            "overlay": {
                i
                for i in was.overlay.keys() | now.overlay.keys()
                if was.overlay.get(i) != now.overlay.get(i)
            },
            "lenses": frozenset().union(
                *(
                    was.lenses.get(n, frozenset()) ^ now.lenses.get(n, frozenset())
                    for n in was.lenses.keys() | now.lenses.keys()
                )
            ),
        }
        for what, ids in news.items():
            here = [self._nodes[i] for i in ids if i in self._nodes]
            if here:
                self._note(what, *here)

    def _note(self, what: str, *nodes: LiveNode) -> None:
        self._news.setdefault(what, set()).update(nodes)

    # ---- running the rules -----------------------------------------------------------
    def _run(self) -> None:
        news, self._news = self._news, {}
        new_edges, self._new_edges = self._new_edges, set()
        added, self._added = self._added, set()
        removed, self._removed = self._removed, set()
        was, self._ran_for = self._ran_for, self.situation
        for name, nodes in news.items():  # not those that are gone
            news[name] = {n for n in nodes if self._nodes.get(n.id) is n}
        ask_all, self._unfinished = self._unfinished, True
        for step in self.rules:
            if ask_all or self._differs(was, step.uses):
                ask: set[LiveNode] = set(self._nodes.values())
            else:
                ask = set(added).union(*(news.get(n, ()) for n in step.needs))
            if ask and (changed := step.run(ask, self.situation, self._nodes.values())):
                news[step.gives] = changed
        lines: dict[LiveEdge, set[str]] = {e: {"fact"} for e in new_edges}
        for step in self.edge_rules:
            if ask_all or self._differs(was, step.uses):
                edges = set(self._edges.values())
            else:
                ends = set(added).union(*(news.get(n, ()) for n in step.ends)) if step.ends else ()
                edges = new_edges.union(*(n.out for n in ends), *(n.into for n in ends))
            for edge in step.run(edges, self.situation):
                lines.setdefault(edge, set()).add(step.gives)
        self._unfinished = False
        what: dict[LiveNode, set[str]] = {n: {"fact"} for n in added}
        for name, nodes in news.items():
            for node in nodes:
                what.setdefault(node, set()).add(name)
        change = LiveChange(
            MappingProxyType({n: frozenset(names) for n, names in what.items()}),
            frozenset(added),
            frozenset(removed),
            MappingProxyType({e: frozenset(names) for e, names in lines.items()}),
        )
        if change:
            for listener in list(self._listeners):
                listener(change)

    def _differs(self, was: Situation, uses: Iterable[str]) -> bool:
        return any(getattr(was, u) != getattr(self.situation, u) for u in uses)


def _interest(perspective: Perspective | None) -> Interest | None:
    return perspective.interest if perspective is not None else None
