"""``LiveGraph``: live nodes and edges kept in step with a ``Graph``, and the rules run on them.

A live node refers to its edges and they to their ends, so a rule goes from node to node without
looking anything up. Facts are the graph's own ``Node`` and ``Edge``, not copies; a reload
replaces them and the conclusions stay until a rule gives another.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from types import MappingProxyType

from graphkit_core.live.rules import FIRST_RULES, AnyRule, Situation, chain
from graphkit_core.model import Edge, Graph, GraphChange, Node
from graphkit_core.perspective import Interest


class LiveNode:
    """One node: its facts, its live edges, and the conclusions the rules gave it (attributes
    named by ``AnyRule.gives``; the first ones have a place of their own, any other may come)."""

    __slots__ = ("fact", "out", "into", "distance", "tier", "__dict__")

    def __init__(self, fact: Node) -> None:
        self.fact = fact
        self.out: set[LiveEdge] = set()
        self.into: set[LiveEdge] = set()
        self.distance: int | None = None
        self.tier: str | None = None

    @property
    def id(self) -> str:
        return self.fact.id

    def __repr__(self) -> str:
        return f"<LiveNode {self.id!r} distance={self.distance} tier={self.tier}>"


class LiveEdge:
    """One edge, with its ends as live nodes."""

    __slots__ = ("fact", "source", "target", "__dict__")

    def __init__(self, fact: Edge, source: LiveNode, target: LiveNode) -> None:
        self.fact, self.source, self.target = fact, source, target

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
    """What one change came to. ``nodes``: what is different about each node it reached (its
    ``fact``, ``edges`` or ``focus``, or a conclusion's name); a new node counts as changed."""

    nodes: Mapping[LiveNode, frozenset[str]] = field(default_factory=dict)
    added: frozenset[LiveNode] = frozenset()
    removed: frozenset[LiveNode] = frozenset()

    def __bool__(self) -> bool:
        return bool(self.nodes or self.removed)

    def of(self, *names: str) -> set[LiveNode]:
        """The nodes on which one of these is different."""
        return {n for n, what in self.nodes.items() if not what.isdisjoint(names)}


LiveListener = Callable[[LiveChange], None]


class LiveGraph:
    """Use it on one thread, the one that changes the graph."""

    def __init__(self, graph: Graph, rules: Iterable[AnyRule] = FIRST_RULES) -> None:
        self.graph = graph
        self.rules = chain(rules)
        self.situation = Situation()
        self._interest: Interest | None = None
        self._selected: tuple[str, ...] = ()
        self._nodes: dict[str, LiveNode] = {}
        self._edges: dict[str, LiveEdge] = {}
        self._listeners: list[LiveListener] = []
        self._depth = 0  # of open batches
        self._news: dict[str, set[LiveNode]] = {}  # fact, edges, focus -> where it changed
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

    def look_from(self, interest: Interest | None, selected: Iterable[str] = ()) -> None:
        """Look at the graph with this interest and selection (as ``perspective.resolve``)."""
        with self.batch():
            self._interest, self._selected = interest, tuple(selected)
            self._refocus()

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
        self._note("edges", a, b)

    def _drop_edge(self, live: LiveEdge) -> None:
        del self._edges[live.id]
        live.source.out.discard(live)
        live.target.into.discard(live)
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
        i = self._interest
        wanted: Iterable[str] = ()
        if i is not None:
            wanted = self._selected if i.focus == "selection" else i.focus
        focus = frozenset(f for f in wanted if f in self._nodes)
        for node_id in focus ^ self.situation.focus:
            if node_id in self._nodes:
                self._note("focus", self._nodes[node_id])
        self.situation = Situation(i, focus)

    def _note(self, what: str, *nodes: LiveNode) -> None:
        self._news.setdefault(what, set()).update(nodes)

    # ---- running the rules -----------------------------------------------------------
    def _run(self) -> None:
        news, self._news = self._news, {}
        added, self._added = self._added, set()
        removed, self._removed = self._removed, set()
        was, self._ran_for = self._ran_for, self.situation
        for name, nodes in news.items():  # not those that are gone
            news[name] = {n for n in nodes if self._nodes.get(n.id) is n}
        ask_all, self._unfinished = self._unfinished, True
        for step in self.rules:
            if ask_all or any(getattr(was, u) != getattr(self.situation, u) for u in step.uses):
                ask: set[LiveNode] = set(self._nodes.values())
            else:
                ask = set(added).union(*(news.get(n, ()) for n in step.needs))
            if ask and (changed := step.run(ask, self.situation, self._nodes.values())):
                news[step.gives] = changed
        self._unfinished = False
        what: dict[LiveNode, set[str]] = {n: {"fact"} for n in added}
        for name, nodes in news.items():
            for node in nodes:
                what.setdefault(node, set()).add(name)
        change = LiveChange(
            MappingProxyType({n: frozenset(names) for n, names in what.items()}),
            frozenset(added),
            frozenset(removed),
        )
        if change:
            for listener in list(self._listeners):
                listener(change)
