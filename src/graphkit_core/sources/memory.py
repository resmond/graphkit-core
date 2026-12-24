"""An in-memory ``GraphSource`` over a ``Graph``: for tests, examples and the size test.

Neighbourhood queries walk breadth-first from the seeds, depth by depth, and stop at the
limit (``truncated``). It supports live changes and property write-back, so the view's
subscribe/apply paths can be exercised without a real source.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable

from graphkit_core.model import Graph, GraphChange, Subgraph, TypeRegistry
from graphkit_core.sources.protocol import (
    ANY,
    Capability,
    GraphEdit,
    GraphQuery,
    NotSupported,
    SourceDescription,
    Unsubscribe,
)


class InMemorySource:
    def __init__(self, graph: Graph, types: TypeRegistry | None = None, name: str = "memory"):
        self.graph = graph
        self._description = SourceDescription(
            name=name,
            types=types or TypeRegistry(),
            capabilities=Capability.QUERY | Capability.SUBSCRIBE | Capability.APPLY,
            editable={ANY: {ANY}},
        )

    def describe(self) -> SourceDescription:
        return self._description

    def probe(self):
        """The schema of the graph held (qt-graphkit D35): its types, counted."""
        from graphkit_core.schema import probe_graph

        return probe_graph(self.graph, self._description.name)

    def known(self, ids: Iterable[str]) -> list[str]:
        """Those of ``ids`` the source has, in their order."""
        return [i for i in ids if i in self.graph]

    def query(self, q: GraphQuery) -> Subgraph:
        if q.walk is not None:
            return self._walk(q)
        if q.named is not None:
            raise NotSupported(f"source {self._description.name!r} has no named queries")
        g = self.graph
        missing = [s for s in q.seeds if s not in g]
        if missing:
            raise KeyError(f"seed node(s) not in the source: {missing}")

        def wanted(node_id: str) -> bool:
            return q.node_types is None or g.node(node_id).type in q.node_types

        # Breadth-first from the seeds; stop at the limit. Nodes in q.shown are on screen
        # already: walked through, but neither returned nor counted (seeds always return).
        # Truncated = a new, wanted node was still waiting when the limit was reached.
        picked: dict[str, None] = {}
        seen: set[str] = set()
        candidates: set[str] = set()
        queue = deque((s, 0) for s in q.seeds if wanted(s))
        truncated = False
        counted = 0
        while queue:
            node_id, depth = queue.popleft()
            if node_id in seen:
                continue
            seen.add(node_id)
            if node_id in q.shown:
                if depth == 0:
                    picked[node_id] = None  # a shown seed comes back for its edges, uncounted
            else:
                candidates.add(node_id)
                if counted >= q.limit:
                    truncated = True
                else:
                    picked[node_id] = None
                    counted += 1
            if depth < q.depth:
                queue.extend(
                    (n, depth + 1)
                    for n in g.neighbors(node_id, q.direction, q.edge_types)
                    if n not in seen and wanted(n)
                )

        ids = set(picked)
        on_screen = ids | q.shown
        edges = tuple(
            e
            for e in g.edges.values()
            if (e.source in ids or e.target in ids)
            and e.source in on_screen
            and e.target in on_screen
            and (q.edge_types is None or e.type in q.edge_types)
        )
        note = f"limit {q.limit} reached; {len(candidates)} in total" if truncated else ""
        return Subgraph(tuple(g.node(i) for i in picked), edges, truncated, note, len(candidates))

    def _walk(self, q: GraphQuery) -> Subgraph:
        """A walk (qt-graphkit D35) over the graph held: node types stand for labels."""
        from graphkit_core.schema.walk import parse_walk, run_walk, walk_note

        walk = parse_walk(q.walk)
        rings, reached, cut = run_walk(self.graph, walk, q.limit)
        g, kinds = self.graph, set(walk.relationships)
        on_screen = set(rings) | q.shown
        edges = tuple(
            e
            for e in g.edges.values()
            if e.type in kinds
            and (e.source in rings or e.target in rings)
            and e.source in on_screen
            and e.target in on_screen
        )
        note = walk_note(walk, reached, cut, q.limit)
        return Subgraph(tuple(g.node(i) for i in rings), edges, cut, note, rings=rings)

    def subscribe(self, listener: Callable[[GraphChange], None]) -> Unsubscribe:
        return self.graph.subscribe(listener)

    def apply(self, edit: GraphEdit) -> None:
        if edit.node_id not in self.graph:
            raise KeyError(f"node {edit.node_id!r} is not in the source")
        self.graph.update_node(edit.node_id, **edit.properties)
