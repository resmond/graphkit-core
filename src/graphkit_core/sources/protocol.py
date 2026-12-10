"""The ``GraphSource`` protocol every data source implements (design doc: Graph sources).

Four operations:
  describe()   what the source holds: node/edge types, named queries, capabilities
  query(q)     a BOUNDED subgraph (every query carries a limit; results say if truncated)
  subscribe(f) change events, for live sources (FreeCAD, LinuxCNC); others say they can't
  apply(edit)  write-back, where the source allows it; others say they can't

Sources without live changes or write-back report it in ``capabilities`` and raise
``NotSupported`` if asked anyway, so the view can disable those features up front.
Threading is not this module's concern: a source is called synchronously here; ``GraphWidget``
runs it off the GUI thread.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import Flag, auto
from types import MappingProxyType
from typing import Any, Protocol, runtime_checkable

from graphkit_core.model import Direction, GraphChange, Node, Subgraph, TypeRegistry

# Nodes per query. Set by the Phase 1b size test (2026-11-30, real window, NodeGraphQt 0.6.44):
# building scene nodes costs ~4 ms each, so 300 nodes appear in ~1.5 s and 1,000 in ~5 s;
# repaints stay ~11 ms at 100% zoom, but zoomed out to fit all, 5,000 nodes take 0.8 s per
# repaint. Keep queries at 300 by default and ~1,000 at most until the view has level of detail.
DEFAULT_LIMIT = 300
ANY = "*"  # in SourceDescription.editable: any node type, or any property


class Capability(Flag):
    QUERY = auto()
    SUBSCRIBE = auto()
    APPLY = auto()


class NotSupported(RuntimeError):
    """The source cannot do this (no live changes, no write-back, unknown named query)."""


@dataclass(frozen=True)
class QuerySpec:
    """A named query a source offers, e.g. codegraph's "callers" with parameter "symbol"."""

    name: str
    title: str = ""
    params: tuple[str, ...] = ()
    doc: str = ""


@dataclass(frozen=True)
class SourceDescription:
    name: str
    types: TypeRegistry
    capabilities: Capability = Capability.QUERY
    queries: tuple[QuerySpec, ...] = ()
    # Node type -> properties ``apply`` accepts (ANY for either); empty without APPLY.
    editable: Mapping[str, frozenset[str]] = field(default_factory=dict)
    # Optional per-node refinement (e.g. FreeCAD: read-only modes, expression-bound values).
    node_editable: Callable[[Node, str], bool] | None = None
    # True: call this source only on the GUI thread (in-process hosts such as FreeCAD, whose
    # documents are not thread-safe); the widget then runs its calls inline.
    gui_thread: bool = False

    def __post_init__(self) -> None:
        editable = {k: frozenset(v) for k, v in dict(self.editable).items()}
        object.__setattr__(self, "editable", MappingProxyType(editable))

    def can_edit(self, node_type: str, prop: str) -> bool:
        if Capability.APPLY not in self.capabilities:
            return False
        props = self.editable.get(node_type, frozenset()) | self.editable.get(ANY, frozenset())
        return ANY in props or prop in props

    def can_edit_node(self, node: Node, prop: str) -> bool:
        if not self.can_edit(node.type, prop):
            return False
        return self.node_editable is None or self.node_editable(node, prop)

    def query_spec(self, name: str) -> QuerySpec:
        for q in self.queries:
            if q.name == name:
                return q
        raise NotSupported(f"source {self.name!r} has no named query {name!r}")


@dataclass(frozen=True)
class GraphQuery:
    """What to fetch: a neighbourhood (seeds + depth), a named query with params, or a walk
    (qt-graphkit D35: a focus, then steps; the result's ``rings`` say how far out each node is).

    ``limit`` bounds the number of nodes returned; a source that stops at the limit sets
    ``Subgraph.truncated``.

    ``shown`` names nodes the view already displays (expand-on-demand): the source does not
    return them again or count them against the limit, but does return edges between them and
    the nodes it returns, so a new neighbour connects to what is on screen. Expanding the same
    node again with the grown ``shown`` set therefore returns the next batch.
    """

    seeds: tuple[str, ...] = ()
    depth: int = 1
    direction: Direction = "both"
    edge_types: frozenset[str] | None = None
    node_types: frozenset[str] | None = None
    named: str | None = None
    params: Mapping[str, Any] = field(default_factory=dict)
    limit: int = DEFAULT_LIMIT
    shown: frozenset[str] = frozenset()
    walk: Mapping[str, Any] | None = None  # a walk's dict form (graphkit_core.schema.walk)

    def __post_init__(self) -> None:
        object.__setattr__(self, "params", MappingProxyType(dict(self.params)))
        object.__setattr__(self, "shown", frozenset(self.shown))
        if self.limit < 1:
            raise ValueError("limit must be at least 1")
        if self.depth < 0:
            raise ValueError("depth must be 0 or more")
        if self.named is None and not self.seeds and self.walk is None:
            raise ValueError("a query needs seeds, a named query or a walk")


@dataclass(frozen=True)
class GraphEdit:
    """A change to write back: set properties on a node (more kinds when a source needs them)."""

    node_id: str
    properties: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "properties", MappingProxyType(dict(self.properties)))


Unsubscribe = Callable[[], None]


@runtime_checkable
class GraphSource(Protocol):
    def describe(self) -> SourceDescription: ...

    def query(self, q: GraphQuery) -> Subgraph: ...

    def subscribe(self, listener: Callable[[GraphChange], None]) -> Unsubscribe: ...

    def apply(self, edit: GraphEdit) -> None: ...
