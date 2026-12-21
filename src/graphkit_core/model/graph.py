"""The graph held by a view: nodes, edges, and change events for incremental view updates.

A ``Graph`` is what a view shows - a bounded part of some source, never the whole source
(see ``sources.GraphQuery``). Every mutation emits a ``GraphChange``; inside ``batch()`` the
changes are merged into one event, so the view applies a query result in one pass.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any, Literal

Direction = Literal["out", "in", "both"]


def _read_only(properties: Mapping[str, Any]) -> Mapping[str, Any]:
    """``properties`` as a read-only mapping of its own; one that is read-only already is
    taken as it is, so facts are not copied on their way from the source to the view."""
    if isinstance(properties, MappingProxyType):
        return properties
    return MappingProxyType(dict(properties))


@dataclass(frozen=True)
class Node:
    """What a source said about one node (its facts), whole or with its gaps named (D56)."""

    id: str
    type: str
    label: str = ""
    properties: Mapping[str, Any] = field(default_factory=dict)
    labels: tuple[str, ...] = ()  # every label the source gives it; ``type`` comes from one
    # names of the properties the source has and did not give; None: some, not known which
    missing: frozenset[str] | None = frozenset()
    computed: bool = False  # made by a query (a count, a grouping), not stored in the source

    def __post_init__(self) -> None:
        object.__setattr__(self, "properties", _read_only(self.properties))
        if not self.label:
            object.__setattr__(self, "label", self.id)

    @property
    def complete(self) -> bool:
        """Whether every property the source has is here."""
        return self.missing is not None and not self.missing

    def joined(self, before: Node) -> Node:
        """This node, with what ``before`` knew and this one does not say. A complete node
        from the source is taken as it is: what it does not have is gone there too."""
        if self.complete and not self.computed:
            return self
        properties = {**before.properties, **self.properties}
        gaps = [m for m in (self.missing, before.missing) if m is not None]
        missing = frozenset.intersection(*gaps) - properties.keys() if gaps else None
        return replace(
            self,
            properties=properties,
            labels=self.labels or before.labels,
            missing=missing,
            computed=self.computed and before.computed,
        )


@dataclass(frozen=True)
class Edge:
    """A relationship: a fact from a source, or derived by a rule from other edges."""

    id: str
    type: str
    source: str  # node id
    target: str  # node id
    properties: Mapping[str, Any] = field(default_factory=dict)
    source_port: str | None = None  # None = the node type's default output port
    target_port: str | None = None  # None = the node type's default input port
    # derived: the rule that made it ("" for a fact), and the ids of the edges it rests on
    rule: str = ""
    rests_on: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "properties", _read_only(self.properties))
        object.__setattr__(self, "rests_on", tuple(self.rests_on))
        if self.rests_on and not self.rule:
            raise ValueError(f"edge {self.id!r}: rests on edges but names no rule")

    @property
    def derived(self) -> bool:
        """Worked out by a rule, not said by the source: it can go without touching a fact."""
        return bool(self.rule)


@dataclass(frozen=True)
class Subgraph:
    """A query result: what to show, and whether the source held back more."""

    nodes: tuple[Node, ...] = ()
    edges: tuple[Edge, ...] = ()
    truncated: bool = False  # the query's limit cut the result short
    note: str = ""  # e.g. "limit 300 reached; 1,204 callers in total"
    total: int | None = None  # candidates the query matched, when the source knows it
    rings: Mapping[str, int] = field(default_factory=dict)  # node id -> ring, from a walk


@dataclass
class GraphChange:
    added_nodes: list[Node] = field(default_factory=list)
    updated_nodes: list[Node] = field(default_factory=list)
    removed_nodes: list[str] = field(default_factory=list)
    added_edges: list[Edge] = field(default_factory=list)
    removed_edges: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return any(
            (
                self.added_nodes,
                self.updated_nodes,
                self.removed_nodes,
                self.added_edges,
                self.removed_edges,
            )
        )

    def merge(self, other: GraphChange) -> None:
        self.added_nodes += other.added_nodes
        self.updated_nodes += other.updated_nodes
        self.removed_nodes += other.removed_nodes
        self.added_edges += other.added_edges
        self.removed_edges += other.removed_edges


Listener = Callable[[GraphChange], None]
Scope = tuple[Direction, frozenset[str] | None]  # which neighbours: direction, edge types


class Graph:
    def __init__(self) -> None:
        self._nodes: dict[str, Node] = {}
        self._edges: dict[str, Edge] = {}
        self._out: dict[str, set[str]] = {}  # node id -> outgoing edge ids
        self._in: dict[str, set[str]] = {}  # node id -> incoming edge ids
        # node id -> (direction, edge types) -> its neighbours in the source, shown or not
        self._totals: dict[str, dict[Scope, int]] = {}
        self._listeners: list[Listener] = []
        self._pending: GraphChange | None = None

    # ---- reading ---------------------------------------------------------------------
    def __len__(self) -> int:
        return len(self._nodes)

    def __contains__(self, node_id: object) -> bool:
        return node_id in self._nodes

    @property
    def nodes(self) -> Mapping[str, Node]:
        return MappingProxyType(self._nodes)

    @property
    def edges(self) -> Mapping[str, Edge]:
        return MappingProxyType(self._edges)

    def node(self, node_id: str) -> Node:
        return self._nodes[node_id]

    def edges_of(
        self, node_id: str, direction: Direction = "both", types: Iterable[str] | None = None
    ) -> list[Edge]:
        ids: set[str] = set()
        if direction in ("out", "both"):
            ids |= self._out.get(node_id, set())
        if direction in ("in", "both"):
            ids |= self._in.get(node_id, set())
        wanted = set(types) if types is not None else None
        edges = (self._edges[i] for i in sorted(ids))
        return [e for e in edges if wanted is None or e.type in wanted]

    def neighbors(
        self, node_id: str, direction: Direction = "both", types: Iterable[str] | None = None
    ) -> list[str]:
        """Ids of nodes one edge away, in a stable order."""
        out: dict[str, None] = {}
        for e in self.edges_of(node_id, direction, types):
            out[e.target if e.source == node_id else e.source] = None
        return list(out)

    # ---- what is not here ------------------------------------------------------------
    def left_out(
        self, node_id: str, direction: Direction = "both", types: Iterable[str] | None = None
    ) -> int | None:
        """How many neighbours of a node the source has and the graph does not hold; None: not
        known, since nothing has asked the source about these."""
        scope = (direction, frozenset(types) if types is not None else None)
        total = self._totals.get(node_id, {}).get(scope)
        if total is None:
            return None
        return max(total - len(self.neighbors(node_id, *scope)), 0)

    def note_left_out(
        self,
        node_id: str,
        count: int,
        direction: Direction = "both",
        types: Iterable[str] | None = None,
    ) -> None:
        """The source has ``count`` more neighbours than the graph holds now. What is kept is
        the total, so the answer stays right as neighbours come and go."""
        scope = (direction, frozenset(types) if types is not None else None)
        total = count + len(self.neighbors(node_id, *scope))
        self._totals.setdefault(node_id, {})[scope] = total

    def forget_left_out(self) -> None:
        """The source may have changed: nothing is known about what it holds besides."""
        self._totals.clear()

    # ---- changing --------------------------------------------------------------------
    def subscribe(self, listener: Listener) -> Callable[[], None]:
        """Call ``listener`` with every change; returns a function that unsubscribes."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener) if listener in self._listeners else None

    @contextmanager
    def batch(self) -> Iterator[None]:
        """Merge every change made inside into one event (nested batches join the outer)."""
        if self._pending is not None:
            yield
            return
        self._pending = GraphChange()
        try:
            yield
        finally:
            change, self._pending = self._pending, None
            # what came and went inside the batch was never there for a listener
            change.added_nodes = [n for n in change.added_nodes if n.id in self._nodes]
            change.updated_nodes = [n for n in change.updated_nodes if n.id in self._nodes]
            change.added_edges = [e for e in change.added_edges if e.id in self._edges]
            if change:
                self._emit(change)

    def _record(self, change: GraphChange) -> None:
        if self._pending is not None:
            self._pending.merge(change)
        else:
            self._emit(change)

    def _emit(self, change: GraphChange) -> None:
        for listener in list(self._listeners):
            listener(change)

    def add_node(self, node: Node) -> None:
        """Add a node, or replace one with the same id (reported as an update)."""
        existed = node.id in self._nodes
        self._nodes[node.id] = node
        self._out.setdefault(node.id, set())
        self._in.setdefault(node.id, set())
        self._record(
            GraphChange(updated_nodes=[node]) if existed else GraphChange(added_nodes=[node])
        )

    def update_node(self, node_id: str, **properties: Any) -> Node:
        node = self._nodes[node_id]
        missing = node.missing - properties.keys() if node.missing is not None else None
        new = replace(node, properties={**node.properties, **properties}, missing=missing)
        self._nodes[node_id] = new
        self._record(GraphChange(updated_nodes=[new]))
        return new

    def add_edge(self, edge: Edge) -> None:
        for end in (edge.source, edge.target):
            if end not in self._nodes:
                raise KeyError(f"edge {edge.id!r}: node {end!r} is not in the graph")
        if edge.id in self._edges:
            self._unlink(self._edges[edge.id])
        self._edges[edge.id] = edge
        self._out[edge.source].add(edge.id)
        self._in[edge.target].add(edge.id)
        self._record(GraphChange(added_edges=[edge]))

    def remove_edge(self, edge_id: str) -> None:
        edge = self._edges.pop(edge_id)
        self._unlink(edge)
        self._record(GraphChange(removed_edges=[edge_id]))

    def remove_node(self, node_id: str) -> None:
        """Remove a node and every edge touching it."""
        with self.batch():
            for e in self.edges_of(node_id):
                self.remove_edge(e.id)
            del self._nodes[node_id]
            self._out.pop(node_id, None)
            self._in.pop(node_id, None)
            self._totals.pop(node_id, None)
            self._record(GraphChange(removed_nodes=[node_id]))

    def merge(self, sub: Subgraph) -> None:
        """Add a query result, skipping edges whose ends are not present. One change event. A
        node already here keeps the facts an incomplete or computed one does not give."""
        with self.batch():
            for n in sub.nodes:
                before = self._nodes.get(n.id)
                if before is not None:
                    n = n.joined(before)
                if before != n:
                    self.add_node(n)
            for e in sub.edges:
                if (
                    e.source in self._nodes
                    and e.target in self._nodes
                    and self._edges.get(e.id) != e
                ):
                    self.add_edge(e)

    def discard_derived(self, rule: str | None = None) -> int:
        """Remove the edges a rule derived (every rule's, when None); facts stay. How many."""
        gone = [e.id for e in self._edges.values() if e.derived and rule in (None, e.rule)]
        with self.batch():
            for edge_id in gone:
                self.remove_edge(edge_id)
        return len(gone)

    def clear(self) -> None:
        with self.batch():
            for node_id in list(self._nodes):
                self.remove_node(node_id)

    def _unlink(self, edge: Edge) -> None:
        self._out.get(edge.source, set()).discard(edge.id)
        self._in.get(edge.target, set()).discard(edge.id)
