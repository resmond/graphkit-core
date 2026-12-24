"""Expand-on-demand: grow the displayed graph from a source, a bounded batch at a time.

An ``Explorer`` holds a source and the ``Graph`` the view shows. ``expand(node)`` asks the source
for the node's neighbours that are not on screen yet (``GraphQuery.shown``), at most ``limit`` of
them, and merges them - with their edges to what is already shown - in one change event.
Expanding the same node again brings the next batch, until the source has no more
(``exhausted``). No Qt here: the widget layer calls this from the view's double-click or
selection; ``GraphWidget`` runs the source call on a worker thread (see the halves below).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from graphkit_core.model import Direction, Graph, GraphChange, Node, Subgraph
from graphkit_core.sources.protocol import DEFAULT_LIMIT, GraphEdit, GraphQuery, GraphSource


@dataclass(frozen=True)
class Expansion:
    node_id: str
    added: tuple[str, ...]  # node ids that appeared
    truncated: bool  # more neighbours are waiting: expand again for the next batch
    total: int | None  # neighbours not shown before this call, when the source knows
    exhausted: bool  # nothing more to bring for this node, direction and edge types

    @property
    def remaining(self) -> int | None:
        return None if self.total is None else max(self.total - len(self.added), 0)


class Explorer:
    def __init__(
        self, source: GraphSource, graph: Graph | None = None, limit: int = DEFAULT_LIMIT
    ) -> None:
        self.source = source
        self.graph = graph if graph is not None else Graph()
        self.limit = limit
        self._exhausted: set[tuple[str, Direction, frozenset[str] | None]] = set()

    def known(self, ids: Iterable[str]) -> list[str]:
        """Those of ``ids`` the source can show again (all of them when it cannot say)."""
        ids = list(ids)
        ask = getattr(self.source, "known", None)
        return list(ask(ids)) if callable(ask) else ids

    # Each action is two halves: build the query from what is shown (GUI thread), run it
    # (``source.query``: anywhere, e.g. a worker thread), then merge the result (GUI thread).
    # ``load``/``expand`` do all three in one call; the widget runs the middle part off-thread.

    def load_query(
        self,
        seeds: Iterable[str] = (),
        *,
        named: str | None = None,
        params: Mapping[str, Any] | None = None,
        depth: int = 1,
        direction: Direction = "both",
        edge_types: Iterable[str] | None = None,
        node_types: Iterable[str] | None = None,
        limit: int | None = None,
        replace: bool = True,
        walk: Mapping[str, Any] | None = None,
    ) -> GraphQuery:
        return GraphQuery(
            seeds=tuple(seeds),
            depth=depth,
            direction=direction,
            edge_types=frozenset(edge_types) if edge_types is not None else None,
            node_types=frozenset(node_types) if node_types is not None else None,
            named=named,
            params=params or {},
            limit=limit or self.limit,
            shown=frozenset() if replace else frozenset(self.graph.nodes),
            walk=walk,
        )

    def apply_load(self, sub: Subgraph, replace: bool = True) -> Subgraph:
        with self.graph.batch():
            if replace:
                # keep what the result shows too, so its nodes stay where they are drawn and
                # glide to their new places (a focus moving into a pose, D30)
                keep = {n.id for n in sub.nodes}
                # (a node kept keeps the facts the new result does not give: ``Graph.merge``)
                links = {e.id for e in sub.edges}
                for e in list(self.graph.edges.values()):
                    if e.id not in links:
                        self.graph.remove_edge(e.id)
                for node_id in list(self.graph.nodes):
                    if node_id not in keep:
                        self.graph.remove_node(node_id)
                self._exhausted.clear()
                self.graph.forget_left_out()
            self.graph.merge(sub)
        return sub

    def load(self, seeds: Iterable[str] = (), *, replace: bool = True, **kwargs) -> Subgraph:
        """Show a query's result: replacing what is shown, or adding to it (keyword arguments
        as ``load_query``)."""
        q = self.load_query(seeds, replace=replace, **kwargs)
        return self.apply_load(self.source.query(q), replace)

    def expand_query(
        self,
        node_id: str,
        direction: Direction = "both",
        edge_types: Iterable[str] | None = None,
        limit: int | None = None,
    ) -> GraphQuery | None:
        """The query for ``node_id``'s next batch, or None when it has nothing more to show."""
        types = frozenset(edge_types) if edge_types is not None else None
        if (node_id, direction, types) in self._exhausted:
            return None
        return GraphQuery(
            seeds=(node_id,),
            depth=1,
            direction=direction,
            edge_types=types,
            limit=limit or self.limit,
            shown=frozenset(self.graph.nodes),
        )

    def apply_expand(self, q: GraphQuery, sub: Subgraph) -> Expansion:
        """Merge the result of an ``expand_query``."""
        node_id = q.seeds[0]
        before = set(self.graph.nodes)
        self.graph.merge(sub)
        added = tuple(n.id for n in sub.nodes if n.id not in before)
        exhausted = not sub.truncated
        if exhausted:
            self._exhausted.add((node_id, q.direction, q.edge_types))
        total = None if sub.total is None else sub.total - (0 if node_id in q.shown else 1)
        found = Expansion(node_id, added, sub.truncated, total, exhausted)
        left = 0 if exhausted else found.remaining
        if left is not None and node_id in self.graph:
            self.graph.note_left_out(node_id, left, q.direction, q.edge_types)
        return found

    def expand(
        self,
        node_id: str,
        direction: Direction = "both",
        edge_types: Iterable[str] | None = None,
        limit: int | None = None,
    ) -> Expansion:
        """Show the next batch of ``node_id``'s neighbours (at most ``limit`` new nodes)."""
        q = self.expand_query(node_id, direction, edge_types, limit)
        if q is None:
            return Expansion(node_id, (), False, 0, True)
        return self.apply_expand(q, self.source.query(q))

    def apply(self, edit: GraphEdit) -> Node | None:
        """Write an edit to the source (raises if it refuses), then show it."""
        self.source.apply(edit)
        return self.apply_edit(edit)

    def apply_edit(self, edit: GraphEdit) -> Node | None:
        """Show an edit the source has accepted (the view's copy of the node)."""
        if edit.node_id not in self.graph:
            return None
        return self.graph.update_node(edit.node_id, **edit.properties)

    def follow(self, change: GraphChange, show_new: bool = True) -> None:
        """Apply a change the source reported (``subscribe``) to what is shown: shown nodes are
        updated or removed, edges between shown nodes follow, and new nodes appear
        (``show_new``). Nodes that are not shown stay unshown."""
        g = self.graph
        g.forget_left_out()
        with g.batch():
            for edge_id in change.removed_edges:
                if edge_id in g.edges:
                    g.remove_edge(edge_id)
            for node_id in change.removed_nodes:
                if node_id in g:
                    g.remove_node(node_id)
            for node in change.updated_nodes:
                if node.id in g and g.node(node.id) != node:
                    g.add_node(node)
            if show_new:
                for node in change.added_nodes:
                    if node.id not in g:
                        g.add_node(node)
            for edge in change.added_edges:
                if edge.source in g and edge.target in g and g.edges.get(edge.id) != edge:
                    g.add_edge(edge)
        if change.removed_nodes or change.added_nodes:
            self._exhausted.clear()

    def hide(self, node_ids: Iterable[str]) -> None:
        """Remove nodes from the view (not from the source). Hidden nodes can come back, so
        every node may have more to show again."""
        with self.graph.batch():
            for node_id in node_ids:
                if node_id in self.graph:
                    self.graph.remove_node(node_id)
        self._exhausted.clear()
