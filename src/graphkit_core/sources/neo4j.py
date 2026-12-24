"""Neo4j adapter: a read-only ``GraphSource`` over Cypher (optional extra ``graphkit-core[neo4j]``).

A ``Neo4jMapping`` says how the database looks to the view: which labels become which node
types (most specific first, so ``:Symbol:Function`` shows as ``Function``), which property is a
label's stable key and which is its display text, which labels to leave out, and the named
Cypher queries the source offers (see ``presets/`` for codegraph's).

Node ids are ``"<type>:<key>"``, stable across reloads of the same data. Each query is bounded
(``GraphQuery.limit``); neighbourhood queries skip nodes already shown and report the total.
A node keeps every label and its whole values, and names the properties left out (D56). The
queries ask for id, labels and properties (``FACTS``), so the driver makes no node objects of its
own in between; a mapping's query may return the node itself as well.
Calls are synchronous; the driver is thread-safe and every call opens its own session, so the
widget can run queries on a worker thread. No live changes.

Write-back needs two opt-ins: the mapping lists which properties of which labels may be set
(``write``; never the key), and the source is opened with ``writable=True``. Anything else is
read-only and ``apply`` raises ``NotSupported``. Mappings can be written as files
(``mapping_file``).

A mapping's ``text`` says which nodes have source text (a file and line range, for the
read-only text viewer; ``node_text``) and how to ask the database which revision it was read at.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from dataclasses import replace as replace_dc
from types import MappingProxyType
from typing import Any

from graphkit_core.model import Edge, EdgeType, Node, NodeType, Subgraph, TypeRegistry
from graphkit_core.node_text import SourceFields, TableSpec
from graphkit_core.sources.protocol import (
    Capability,
    GraphEdit,
    GraphQuery,
    NotSupported,
    QuerySpec,
    SourceDescription,
    Unsubscribe,
)


@dataclass(frozen=True)
class LabelMap:
    label: str  # Neo4j label
    type: str  # model node type
    key: str  # stable key property
    text: str  # display property (falls back to key)
    color: str = ""  # display hint, e.g. "#3a6ea5"


@dataclass(frozen=True)
class EdgeMap:
    relationship: str  # Neo4j relationship type
    type: str = ""  # model edge type (defaults to the relationship type)
    title: str = ""
    color: str = ""

    def __post_init__(self) -> None:
        if not self.type:
            object.__setattr__(self, "type", self.relationship)


@dataclass(frozen=True)
class TextMap:
    """Which nodes have source text, and the Cypher that returns the revision the database
    was read at (column ``rev``; ``$project`` is passed), if it records one."""

    fields: SourceFields = SourceFields()
    revision: str = ""
    tables: tuple[TableSpec, ...] = ()  # built text from Cypher (``$key``: the node's key)


@dataclass(frozen=True)
class NamedQuery:
    """Cypher returning nodes as column ``n`` (one row each), as the node or as its facts
    ``{id: elementId(n), labels: labels(n), properties: properties(n)}``, which is quicker;
    ``$limit`` is always passed.
    ``returns="graph"``: a derived graph instead, as one row with columns ``nodes`` and
    ``edges`` (``derived_graph``)."""

    spec: QuerySpec
    cypher: str
    returns: str = "nodes"


@dataclass(frozen=True)
class Neo4jMapping:
    name: str
    labels: tuple[LabelMap, ...]  # most specific first
    edges: tuple[EdgeMap, ...] = ()
    exclude_labels: frozenset[str] = frozenset()
    queries: tuple[NamedQuery, ...] = ()
    hidden_properties: frozenset[str] = field(default_factory=frozenset)
    write: Mapping[str, frozenset[str]] = field(default_factory=dict)  # label -> properties
    # parameters every named query gets unless given, e.g. {"project": "freecad"} (D16)
    defaults: Mapping[str, Any] = field(default_factory=dict)
    text: TextMap | None = None  # nodes with source text (the text viewer)

    def __post_init__(self) -> None:
        write = {k: frozenset(v) for k, v in dict(self.write).items()}
        object.__setattr__(self, "write", MappingProxyType(write))
        maps = {m.label: m for m in self.labels}
        for label, props in write.items():
            if label not in maps:
                raise ValueError(f"{self.name}: write rule for unmapped label {label!r}")
            if maps[label].key in props:
                raise ValueError(f"{self.name}: {label}.{maps[label].key} is the key")

    @property
    def edge_types(self) -> tuple[EdgeType, ...]:
        seen: dict[str, EdgeType] = {}
        for e in self.edges:
            if e.type not in seen:
                style = {"color": e.color} if e.color else {}
                seen[e.type] = EdgeType(e.type, e.title, style=style)
        return tuple(seen.values())

    def types(self) -> TypeRegistry:
        seen: dict[str, NodeType] = {}
        for m in self.labels:
            if m.type not in seen:
                style = {"color": m.color} if m.color else {}
                seen[m.type] = NodeType(m.type, style=style)
        return TypeRegistry(seen.values(), self.edge_types)

    def edge_type_of(self, relationship: str) -> str:
        return next((e.type for e in self.edges if e.relationship == relationship), relationship)

    def relationships_of(self, types: Iterable[str]) -> list[str]:
        """Relationship types for model edge types (an unmapped name is taken as it is)."""
        wanted, out = set(types), set()
        for e in self.edges:
            if e.type in wanted:
                out.add(e.relationship)
        mapped = {e.type for e in self.edges}
        return sorted(out | {t for t in wanted if t not in mapped})

    def label_of_type(self, node_type: str) -> LabelMap | None:
        return next((m for m in self.labels if m.type == node_type), None)

    def editable(self) -> dict[str, frozenset[str]]:
        """Node type -> properties that may be written (when the source is writable)."""
        out: dict[str, frozenset[str]] = {}
        for label, props in self.write.items():
            m = next(x for x in self.labels if x.label == label)
            out[m.type] = out.get(m.type, frozenset()) | props
        return out

    def label_for(self, labels: Iterable[str]) -> LabelMap | None:
        present = set(labels)
        return next((m for m in self.labels if m.label in present), None)


def node_from_neo4j(
    mapping: Neo4jMapping, labels: Iterable[str], props: Mapping[str, Any], element_id: str
) -> Node:
    """Model node for a Neo4j node (pure: unit-tested without a database)."""
    labels = list(labels)
    m = mapping.label_for(labels)
    if m is None:
        node_type = labels[0] if labels else "unknown"
        key, text = element_id, str(props.get("name") or element_id)
    else:
        node_type = m.type
        key = str(props.get(m.key) if props.get(m.key) is not None else element_id)
        text = str(props.get(m.text) or key)
    hidden = mapping.hidden_properties
    given = MappingProxyType({k: props[k] for k in sorted(props) if k not in hidden})
    missing = frozenset(k for k in props if k in hidden) if hidden else frozenset()
    return Node(f"{node_type}:{key}", node_type, text, given, tuple(sorted(labels)), missing)


def derived_graph(
    nodes: Iterable[Mapping[str, Any]], edges: Iterable[Mapping[str, Any]], limit: int
) -> tuple[list[Node], list[Edge], bool, set[str]]:
    """Nodes and edges a query computed (counts, groupings), not stored ones (pure).

    A node map has ``id``, ``type`` and optionally ``text``; its other keys are properties.
    Its model id is ``"<type>:<id>"``. ``stored: true`` says it is a node of the database
    (``id`` its key, ``type`` its mapped type), so it can be expanded like any other. An edge
    map has ``source`` and ``target`` (node ``id`` values as the query gave them), ``type``,
    optionally ``source_port`` and ``target_port`` (the ports it is drawn between, D30), and
    properties. Nodes past ``limit`` are left out (truncated), and so are edges with an end
    that is not shown. Returns the nodes, the edges, whether truncated, and the derived ids."""
    out: list[Node] = []
    ids: dict[str, str] = {}
    made: set[str] = set()
    truncated = False
    for m in nodes:
        if m is None:
            continue
        key, node_type = str(m["id"]), str(m.get("type") or "Derived")
        if key in ids:
            continue
        if len(out) >= limit:
            truncated = True
            break
        ids[key] = f"{node_type}:{key}"
        if not m.get("stored"):
            made.add(ids[key])
        own = ("id", "type", "text", "stored")
        props = MappingProxyType({k: v for k, v in sorted(m.items()) if k not in own})
        stored = bool(m.get("stored"))  # then the database has more to say than the query gave
        text = str(m.get("text") or key)
        missing = None if stored else frozenset()
        out.append(Node(ids[key], node_type, text, props, missing=missing, computed=not stored))
    links: list[Edge] = []
    for m in edges:
        if m is None:
            continue
        a, b = ids.get(str(m["source"])), ids.get(str(m["target"]))
        if a is None or b is None:
            continue
        edge_type = str(m.get("type") or "DERIVED")
        ends = ("source", "target", "type", "source_port", "target_port")
        props = MappingProxyType({k: v for k, v in sorted(m.items()) if k not in ends})
        sp, tp = m.get("source_port"), m.get("target_port")
        sp, tp = (str(sp) if sp else None), (str(tp) if tp else None)
        port = f"[{sp or ''}>{tp or ''}]" if sp or tp else ""
        links.append(Edge(f"{edge_type}:{a}->{b}{port}", edge_type, a, b, props, sp, tp))
    return out, links, truncated, made


# A node as plain data: the driver hands over decoded values and makes no node object. (For a
# relationship ``EDGES_CYPHER`` does the same.)
FACTS = "{id: elementId(n), labels: labels(n), properties: properties(n)}"


def facts_of(n: Any) -> tuple[str, Iterable[str], Mapping[str, Any]]:
    """elementId, labels and properties of a ``FACTS`` map, or of the driver's own node."""
    if hasattr(n, "element_id"):
        return n.element_id, n.labels, dict(n)
    return n["id"], n["labels"], n["properties"]


PATTERNS = {"out": "(s)-[r]->(n)", "in": "(s)<-[r]-(n)", "both": "(s)-[r]-(n)"}


def neighbourhood_cypher(direction: str) -> str:
    """One hop from the seeds: new neighbours (not excluded), their total, a bounded page."""
    return f"""
MATCH (s) WHERE elementId(s) IN $seeds
MATCH {PATTERNS[direction]}
WHERE ($types IS NULL OR type(r) IN $types)
  AND NOT elementId(n) IN $exclude
  AND NOT any(l IN labels(n) WHERE l IN $excluded_labels)
  AND ($node_labels IS NULL OR any(l IN labels(n) WHERE l IN $node_labels))
WITH DISTINCT n
ORDER BY coalesce(n.qname, n.type_name, n.name, n.path, n.id, elementId(n))
WITH collect(n) AS ns
RETURN size(ns) AS total, [n IN ns[0..$limit] | {FACTS}] AS picked
"""


WRITE_CYPHER = f"""
MATCH (n) WHERE elementId(n) = $eid AND n[$key] = $value
SET n += $props
RETURN {FACTS} AS n
"""

SCALARS = (str, int, float, bool)


def check_value(name: str, value: Any) -> None:
    """Neo4j stores scalars and lists of one scalar type; None would delete, so it is refused."""
    ok = isinstance(value, SCALARS) or (
        isinstance(value, list | tuple)
        and all(isinstance(v, SCALARS) for v in value)
        and len({type(v) for v in value}) <= 1
    )
    if not ok:
        raise TypeError(f"{name}: cannot store {type(value).__name__} {value!r}")


EDGES_CYPHER = """
MATCH (a) WHERE elementId(a) IN $returned
MATCH (a)-[r]-(b) WHERE elementId(b) IN $on_screen
  AND ($types IS NULL OR type(r) IN $types)
WITH DISTINCT r
RETURN elementId(r) AS id, type(r) AS type, properties(r) AS properties,
  elementId(startNode(r)) AS s, elementId(endNode(r)) AS t
"""


class Neo4jSource:
    def __init__(
        self,
        uri: str,
        auth: tuple[str, str] | Callable[[], tuple[str, str]],
        mapping: Neo4jMapping,
        database: str = "neo4j",
        writable: bool = False,
        defaults: Mapping[str, Any] | None = None,
    ) -> None:
        """``defaults`` override the mapping's own query defaults (e.g. another project)."""
        from neo4j import GraphDatabase  # optional extra: graphkit-core[neo4j]

        user, pw = auth() if callable(auth) else auth
        self._driver = GraphDatabase.driver(uri, auth=(user, pw))
        self.uri, self.database, self.mapping = uri, database, mapping
        self.writable = writable and bool(mapping.write)
        self.defaults = {**mapping.defaults, **(defaults or {})}
        self._eid: dict[str, str] = {}  # model node id -> Neo4j elementId
        self._alias: dict[str, str] = {}  # a bare key -> its model node id
        self._derived: set[str] = set()  # model ids of nodes a query computed (derived_graph)
        self._lock = threading.Lock()
        self._description = SourceDescription(
            name=mapping.name,
            types=mapping.types(),
            capabilities=Capability.QUERY | (Capability.APPLY if self.writable else Capability(0)),
            queries=tuple(q.spec for q in mapping.queries),
            editable=mapping.editable() if self.writable else {},
        )

    def close(self) -> None:
        self._driver.close()

    # ---- protocol ----------------------------------------------------------------------
    def describe(self) -> SourceDescription:
        return self._description

    def subscribe(self, listener) -> Unsubscribe:
        raise NotSupported(f"{self.mapping.name}: no live changes (refreshes after each load)")

    def apply(self, edit: GraphEdit) -> None:
        """Set properties on one node, if the mapping allows them and the source is writable."""
        if not self.writable:
            raise NotSupported(f"{self.mapping.name}: read-only (not opened writable)")
        node_type, _, key = edit.node_id.partition(":")
        m = self.mapping.label_of_type(node_type)
        allowed = self.mapping.write.get(m.label, frozenset()) if m else frozenset()
        refused = sorted(set(edit.properties) - allowed)
        if refused:
            raise NotSupported(f"{self.mapping.name}: {node_type} {refused} not writable")
        for name, value in edit.properties.items():
            check_value(name, value)
        eid = self._resolve([edit.node_id])[0]

        def tx(t):
            return list(
                t.run(WRITE_CYPHER, eid=eid, key=m.key, value=key, props=dict(edit.properties))
            )

        with self._driver.session(database=self.database) as s:
            rows = s.execute_write(tx)
        if len(rows) != 1:
            raise KeyError(f"{edit.node_id!r}: changed or gone in {self.mapping.name}")
        self._node(rows[0]["n"])

    def query(self, q: GraphQuery) -> Subgraph:
        if q.walk is not None:
            return self._walk(q)
        if q.named is not None:
            return self._named(q)
        return self._neighbourhood(q)

    def revision(self, project: str = "") -> str | None:
        """The revision the database was read at, for ``project`` (default: the defaults'
        project), if the mapping says how to ask; None when it does not know."""
        if self.mapping.text is None or not self.mapping.text.revision:
            return None
        project = project or str(self.defaults.get("project", ""))
        rows = self._run(self.mapping.text.revision, project=project)
        return str(rows[0]["rev"]) if rows and rows[0]["rev"] else None

    def read(self, cypher: str, params: Mapping[str, Any]) -> tuple[list[str], list[dict]]:
        """One read-only query, as plain data: its columns and its rows (the working-graph
        engine's ``ask``). The session is opened for reading, so a write is refused."""
        with self._driver.session(database=self.database, default_access_mode="READ") as s:
            result = s.run(cypher, dict(params))
            return list(result.keys()), result.data()

    def probe(self, sample: int | None = None):
        """The schema of the database (qt-graphkit D35), for the defaults' project: labels,
        relationships, fan-out and property values, counted (property values over a sample).
        It reads the whole database once, so run it after a load and keep the result
        (``SchemaStore``)."""
        from graphkit_core.schema import SAMPLE, probe_cypher

        return probe_cypher(
            lambda cypher, **params: [dict(r) for r in self._run(cypher, **params)],
            self.mapping.name,
            project=str(self.defaults.get("project", "")),
            exclude=self.mapping.exclude_labels,
            sample=sample or SAMPLE,
            revision=self.revision() or "",
        )

    def text_rows(self, spec: TableSpec, key: str) -> list[dict[str, Any]]:
        """A text table's rows for a node key (read only; defaults such as project passed)."""
        return [dict(r) for r in self._run(spec.query, **{**self.defaults, "key": key})]

    # ---- where text is (graphkit_core.locate) -------------------------------------------
    @property
    def text_fields(self) -> SourceFields | None:
        """Which node properties say where a node's text is; None: the mapping has no text."""
        return self.mapping.text.fields if self.mapping.text is not None else None

    def nodes_in_file(self, file: str, project: str = "") -> list[Node]:
        """Every node whose text is in ``file`` (relative to its project's checkout): nodes of
        the text-bearing types with that file, and nodes of the whole types naming it. Which of
        them a line means is ``locate.innermost``'s rule, not this query's. ``project`` empty:
        the defaults' project."""
        f = self.text_fields
        if f is None:
            return []
        project = project or str(self.defaults.get("project", ""))
        whole, out, seen = dict(f.whole), {}, set()
        for m in self.mapping.labels:
            if m.label in seen:
                continue
            seen.add(m.label)
            prop = whole.get(m.type) or (f.file if not f.types or m.type in f.types else None)
            if prop is None:
                continue
            rows = self._run(
                f"MATCH (n:`{m.label}`) WHERE n[$prop] = $file "
                f"AND ($project = '' OR n[$pp] = $project) RETURN {FACTS} AS n",
                prop=prop,
                file=file,
                project=project,
                pp=f.project,
            )
            for row in rows:
                node = self._node(row["n"])
                out.setdefault(node.id, node)
        return list(out.values())

    def node(self, node_id: str) -> Node | None:
        """One node by its model id (or a bare key), with its properties; None if not there."""
        try:
            (eid,) = self._resolve([node_id])
        except KeyError:
            return None
        rows = self._run(f"MATCH (n) WHERE elementId(n) = $eid RETURN {FACTS} AS n", eid=eid)
        return self._node(rows[0]["n"]) if rows else None

    # ---- internals ---------------------------------------------------------------------
    def _run(self, cypher: str, **params) -> list:
        with self._driver.session(database=self.database, default_access_mode="READ") as s:
            return list(s.run(cypher, **params))

    def _node(self, n) -> Node:
        eid, labels, props = facts_of(n)
        node = node_from_neo4j(self.mapping, labels, props, eid)
        with self._lock:
            self._eid[node.id] = eid
        return node

    def _eids(self, ids: Iterable[str]) -> list[str]:
        with self._lock:
            return [self._eid[i] for i in ids if i in self._eid]

    def canonical(self, node_id: str) -> str:
        """The model id for ``node_id``: itself when it starts with a mapped type, else the id
        of the node a bare key (a codegraph ``uid``) names. KeyError when there is none."""
        with self._lock:
            derived = node_id in self._derived
        if derived or any(m.type == node_id.partition(":")[0] for m in self.mapping.labels):
            return node_id
        self._resolve([node_id])
        with self._lock:
            return self._alias.get(node_id, node_id)

    def known(self, ids: Iterable[str]) -> list[str]:
        """Those of ``ids`` (model ids, as a saved view keeps them) the database has, in their
        order: one query per node type, and none for a node seen before. A node a query computed
        is not in the database."""
        ids = list(ids)
        with self._lock:
            new = [i for i in ids if i not in self._eid and i not in self._derived]
        for m in self.mapping.labels:
            keys = [i.partition(":")[2] for i in new if i.partition(":")[0] == m.type]
            if keys:
                rows = self._run(
                    # the key by name, not n[$key]: an index can be used, however many nodes
                    f"MATCH (n:`{m.label}`) WHERE n.`{m.key}` IN $values RETURN {FACTS} AS n",
                    values=keys,
                )
                for row in rows:
                    self._node(row["n"])  # caches its elementId
        with self._lock:
            return [i for i in ids if i in self._eid and i not in self._derived]

    def _resolve(self, ids: Iterable[str]) -> list[str]:
        """elementIds for model ids: cached, or looked up by "<type>:<key>". An id with no
        known type in front is taken as a bare key (codegraph's ``uid`` in run records and
        anchors), looked up in each mapped label in turn; the first match wins."""
        out = []
        for node_id in ids:
            with self._lock:
                eid = self._eid.get(node_id)
                derived = node_id in self._derived
            if derived:
                raise KeyError(f"{node_id!r}: computed by a query, not stored in the database")
            if eid is None:
                node_type, _, key = node_id.partition(":")
                m = next((x for x in self.mapping.labels if x.type == node_type), None)
                tries = [(m, key)] if m is not None else [(x, node_id) for x in self.mapping.labels]
                rows = []
                for label, value in tries:
                    rows = self._run(
                        f"MATCH (n:`{label.label}`) WHERE n[$key] = $value "
                        f"RETURN {FACTS} AS n LIMIT 1",
                        key=label.key,
                        value=value,
                    )
                    if rows:
                        break
                if not rows:
                    raise KeyError(f"{node_id!r}: not in {self.mapping.name}")
                node = self._node(rows[0]["n"])  # caches its elementId
                eid = facts_of(rows[0]["n"])[0]
                with self._lock:
                    self._eid.setdefault(node_id, eid)  # a bare key: found next time too
                if node.id != node_id:
                    with self._lock:
                        self._alias[node_id] = node.id
            out.append(eid)
        return out

    def _labels_of_types(self, types: frozenset[str] | None) -> list[str] | None:
        if types is None:
            return None
        return [m.label for m in self.mapping.labels if m.type in types]

    def _neighbourhood(self, q: GraphQuery) -> Subgraph:
        seed_eids = self._resolve(q.seeds)
        shown_eids = set(self._eids(q.shown))
        seed_rows = self._run(
            f"MATCH (n) WHERE elementId(n) IN $ids RETURN {FACTS} AS n", ids=seed_eids
        )
        nodes: dict[str, Node] = {}
        for row in seed_rows:
            node = self._node(row["n"])
            nodes[node.id] = node
        counted = sum(1 for e in seed_eids if e not in shown_eids)  # as InMemorySource:
        frontier, total, truncated = seed_eids, counted, False  # new seeds count
        visited = set(seed_eids) | shown_eids
        types = self.mapping.relationships_of(q.edge_types) if q.edge_types is not None else None
        for _ in range(q.depth):
            if not frontier:
                break
            room = max(q.limit - counted, 0)
            row = self._run(
                neighbourhood_cypher(q.direction),
                seeds=frontier,
                types=types,
                exclude=sorted(visited),
                excluded_labels=sorted(self.mapping.exclude_labels),
                node_labels=self._labels_of_types(q.node_types),
                limit=room,
            )[0]
            total += row["total"]
            picked = row["picked"]
            truncated = truncated or row["total"] > len(picked)
            frontier = []
            for n in picked:
                node = self._node(n)
                nodes[node.id] = node
                eid = facts_of(n)[0]
                frontier.append(eid)
                visited.add(eid)
            counted += len(picked)
            if counted >= q.limit:
                truncated = truncated or bool(frontier and q.depth > 1)
                break
        edges = self._edges(list(nodes), q.shown, types)
        note = f"limit {q.limit} reached; {total:,} in total" if truncated else ""
        return Subgraph(tuple(nodes.values()), edges, truncated, note, total)

    def _edges(self, returned: list[str], shown: Iterable[str], types) -> tuple[Edge, ...]:
        ret = self._eids(returned)
        on_screen = sorted(set(ret) | set(self._eids(shown)))
        with self._lock:
            model_of = {v: k for k, v in self._eid.items()}
        edges = []
        for row in self._run(EDGES_CYPHER, returned=ret, on_screen=on_screen, types=types):
            a, b = model_of.get(row["s"]), model_of.get(row["t"])
            if a and b:
                edge_type = self.mapping.edge_type_of(row["type"])
                props = MappingProxyType(row["properties"])
                edges.append(Edge(row["id"], edge_type, a, b, props))
        return tuple(edges)

    def _walk(self, q: GraphQuery) -> Subgraph:
        """A walk (qt-graphkit D35), for the defaults' project; nodes keep their ring."""
        from graphkit_core.schema.walk import Focus, parse_walk, walk_cypher, walk_note

        walk = parse_walk(q.walk)
        if walk.focus.ids:  # model ids -> elementIds
            f = walk.focus
            walk = replace_dc(
                walk, focus=Focus(f.label, f.where, tuple(self._resolve(f.ids)), f.limit)
            )
        cypher, params = walk_cypher(
            walk,
            str(self.defaults.get("project", "")),
            self.mapping.exclude_labels,
            q.limit,
        )
        rows = self._run(cypher, **params)
        cut = len(rows) > q.limit
        nodes: dict[str, Node] = {}
        rings: dict[str, int] = {}
        for row in rows[: q.limit]:
            node = self._node(row["n"])
            nodes[node.id] = node
            rings[node.id] = int(row["ring"])
        reached = list(rows[0]["reached"]) if rows else []
        edges = self._edges(list(nodes), q.shown, walk.relationships)
        note = walk_note(walk, reached, cut, q.limit)
        return Subgraph(tuple(nodes.values()), edges, cut, note, rings=rings)

    def _named(self, q: GraphQuery) -> Subgraph:
        nq = next((x for x in self.mapping.queries if x.spec.name == q.named), None)
        if nq is None:
            raise NotSupported(f"{self.mapping.name} has no named query {q.named!r}")
        missing = [p for p in nq.spec.params if p not in q.params]
        if missing:
            raise ValueError(f"query {q.named!r} needs {missing}")
        params = {**self.defaults, **dict(q.params)}
        rows = self._run(nq.cypher, **(params | {"limit": q.limit + 1}))
        if nq.returns == "graph":
            row = rows[0] if rows else {}
            nodes_, edges_, cut, made = derived_graph(
                row.get("nodes") or (), row.get("edges") or (), q.limit
            )
            with self._lock:
                self._derived.update(made)
            note = f"limit {q.limit} reached" if cut else ""
            return Subgraph(tuple(nodes_), tuple(edges_), cut, note)
        truncated = len(rows) > q.limit
        nodes = {}
        for row in rows[: q.limit]:
            node = self._node(row["n"])
            nodes[node.id] = node
        edges = self._edges(list(nodes), q.shown, None)
        note = f"limit {q.limit} reached" if truncated else ""
        return Subgraph(tuple(nodes.values()), edges, truncated, note)
