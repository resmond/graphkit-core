"""Neo4j mapping files: a ``Neo4jMapping`` as TOML, so any Neo4j database can be browsed
without code. Read with ``load_mapping(path)``; every problem is reported with its place.

    format = "qt-graphkit/neo4j-mapping/1"
    name = "movies"
    exclude_labels = ["KgDoc"]           # never shown
    hidden_properties = ["embedding"]    # not in the property panel

    [defaults]                           # optional: parameters every named query gets unless
    project = "freecad"                  # given (a source may override them; D16)

    [[labels]]                           # most specific first
    label = "Person"                     # Neo4j label
    type = "Person"                      # node type in the view (default: label)
    key = "name"                         # stable key property: node ids are "<type>:<key>"
    text = "name"                        # display property (default: key)
    color = "#3a6ea5"

    [[relationships]]
    relationship = "ACTED_IN"            # Neo4j relationship type
    type = "ACTED_IN"                    # edge type in the view (default: relationship)
    title = "acted in"

    [[queries]]                          # named queries: return nodes as column n
    name = "person"
    title = "Person and films"
    params = ["name"]                    # each used in the Cypher as $name; $limit is passed
    cypher = '''
    MATCH (p:Person {name: $name}) OPTIONAL MATCH (p)--(m:Movie)
    WITH collect(DISTINCT p) + collect(DISTINCT m) AS ns
    UNWIND ns AS n RETURN DISTINCT n LIMIT $limit'''

    [[queries]]                          # a derived graph: nodes and edges the query
    name = "co_stars"                    # computes (counts, groupings), not stored ones.
    returns = "graph"                    # One row, columns nodes and edges (lists of maps).
    cypher = '''
    MATCH (a:Person)-->(:Movie)<--(b:Person) WHERE a.name < b.name
    WITH a, b, count(*) AS films
    RETURN collect(DISTINCT {id: a.name, type: "Actor"}) + collect(DISTINCT {id: b.name,
        type: "Actor"}) AS nodes,
      collect({source: a.name, target: b.name, type: "CO_STARRED", films: films}) AS edges'''
                                         # A node map: id, type, text (optional) and its
                                         # properties; an edge map: source and target (node
                                         # ids as given), type and its properties.

    [text]                               # optional: nodes with source text (text viewer)
    types = ["Function"]                 # node types (default: any with a file and a line)
    file = "file"                        # property names (these are the defaults)
    line = "line"
    end = "end"
    project = "project"                  # picks the checkout (sources.toml: checkouts)
    revision = "MATCH (r:Run {project: $project}) RETURN r.rev AS rev"   # read at
    whole = { File = "path" }            # types whose text is a whole file (property: its path)

    [[text.tables]]                      # built text: rows from Cypher, as tables
    types = ["Person"]
    title = "Films"
    columns = ["Title", "Role"]          # returned columns; plus section (one table each)
    cypher = "MATCH (:Person {name: $key})-[r]->(m) RETURN type(r) AS section, ..."
    note = "Only films in this database."  # optional: shown under the table

    [write]                              # optional: label -> properties that may be set.
    Person = ["born"]                    # Off unless the source is also opened writable.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from graphkit_core.node_text import SourceFields, TableSpec
from graphkit_core.sources.neo4j import EdgeMap, LabelMap, NamedQuery, Neo4jMapping, TextMap
from graphkit_core.sources.protocol import QuerySpec

FORMAT = "qt-graphkit/neo4j-mapping/1"
TOP = {
    "format",
    "name",
    "exclude_labels",
    "hidden_properties",
    "labels",
    "relationships",
    "queries",
    "write",
    "defaults",
    "text",
}
TEXT = {"types", "file", "line", "end", "project", "revision", "tables", "whole"}
TABLE = {"types", "title", "columns", "cypher", "note"}
LABEL = {"label", "type", "key", "text", "color"}
REL = {"relationship", "type", "title", "color"}
QUERY = {"name", "title", "params", "doc", "cypher", "returns"}
RETURNS = ("nodes", "graph")
_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class MappingError(ValueError):
    pass


def _check(where: str, data: Any, allowed: set[str], required: set[str]) -> None:
    if not isinstance(data, Mapping):
        raise MappingError(f"{where}: expected a table")
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise MappingError(f"{where}: unknown keys {unknown} (allowed: {sorted(allowed)})")
    missing = sorted(required - set(data))
    if missing:
        raise MappingError(f"{where}: missing {missing}")
    for k, v in data.items():
        if k in {"params", "exclude_labels", "hidden_properties"}:
            if not (isinstance(v, list) and all(isinstance(x, str) for x in v)):
                raise MappingError(f"{where}.{k}: expected a list of strings")
        elif k not in {
            "labels",
            "relationships",
            "queries",
            "write",
            "defaults",
            "text",
            "types",
            "tables",
            "columns",
            "whole",
        } and not isinstance(v, str):
            raise MappingError(f"{where}.{k}: expected a string")


def mapping_from_dict(data: Mapping[str, Any], where: str = "mapping") -> Neo4jMapping:
    _check(where, data, TOP, {"format", "name", "labels"})
    if data["format"] != FORMAT:
        raise MappingError(f"{where}: format {data['format']!r}, expected {FORMAT!r}")
    labels = []
    for i, d in enumerate(data["labels"]):
        w = f"{where}: labels[{i}]"
        _check(w, d, LABEL, {"label", "key"})
        labels.append(
            LabelMap(
                d["label"],
                d.get("type", d["label"]),
                d["key"],
                d.get("text", d["key"]),
                d.get("color", ""),
            )
        )
    seen = [m.label for m in labels]
    if len(seen) != len(set(seen)):
        raise MappingError(f"{where}: a label is mapped twice: {seen}")
    edges = []
    for i, d in enumerate(data.get("relationships", [])):
        _check(f"{where}: relationships[{i}]", d, REL, {"relationship"})
        edges.append(
            EdgeMap(d["relationship"], d.get("type", ""), d.get("title", ""), d.get("color", ""))
        )
    queries = []
    for i, d in enumerate(data.get("queries", [])):
        w = f"{where}: queries[{i}]"
        _check(w, d, QUERY, {"name", "cypher"})
        params = tuple(d.get("params", ()))
        for p in params:
            if not _NAME.match(p) or p == "limit":
                raise MappingError(f"{w}: bad parameter name {p!r}")
            if f"${p}" not in d["cypher"]:
                raise MappingError(f"{w}: parameter {p!r} is not used in the Cypher")
        returns = d.get("returns", "nodes")
        if returns not in RETURNS:
            raise MappingError(f"{w}: returns is one of {', '.join(RETURNS)}")
        if returns == "graph":
            if not re.search(r"\bRETURN\b.*\bnodes\b.*\bedges\b", d["cypher"], re.S | re.I):
                raise MappingError(f"{w}: the Cypher must return columns nodes and edges")
        elif not re.search(r"\bRETURN\b.*\bn\b", d["cypher"], re.S | re.I):
            raise MappingError(f"{w}: the Cypher must return nodes as column n")
        spec = QuerySpec(d["name"], d.get("title", ""), params, d.get("doc", ""))
        queries.append(NamedQuery(spec, d["cypher"].strip(), returns))
    names = [q.spec.name for q in queries]
    if len(names) != len(set(names)):
        raise MappingError(f"{where}: a query name is used twice: {names}")
    write = data.get("write", {})
    if not isinstance(write, Mapping) or not all(
        isinstance(v, list) and all(isinstance(x, str) for x in v) for v in write.values()
    ):
        raise MappingError(f"{where}: write: expected label = [property, ...]")
    defaults = data.get("defaults", {})
    if not isinstance(defaults, Mapping) or not all(
        _NAME.match(k) and k != "limit" and isinstance(v, str | int | float | bool)
        for k, v in defaults.items()
    ):
        raise MappingError(f"{where}: defaults: expected name = string, number or boolean")
    text = None
    if "text" in data:
        d = data["text"]
        _check(f"{where}: text", d, TEXT, set())
        types = d.get("types", [])
        if not (isinstance(types, list) and all(isinstance(x, str) for x in types)):
            raise MappingError(f"{where}: text.types: expected a list of node types")
        known = {m.type for m in labels}
        if unknown := sorted(set(types) - known):
            raise MappingError(f"{where}: text.types: not node types of this mapping: {unknown}")
        if "revision" in d and not re.search(r"\bRETURN\b.*\brev\b", d["revision"], re.S | re.I):
            raise MappingError(f"{where}: text.revision must return the revision as column rev")
        names = {k: d[k] for k in ("file", "line", "end", "project") if k in d}
        whole = d.get("whole", {})
        if not (isinstance(whole, Mapping) and all(isinstance(v, str) for v in whole.values())):
            raise MappingError(f"{where}: text.whole: expected node type = file property")
        if unknown := sorted(set(whole) - known):
            raise MappingError(f"{where}: text.whole: not node types of this mapping: {unknown}")
        tables = []
        for i, s in enumerate(d.get("tables", [])):
            w = f"{where}: text.tables[{i}]"
            _check(w, s, TABLE, {"types", "columns", "cypher"})
            for k in ("types", "columns"):
                if not (isinstance(s[k], list) and s[k] and all(isinstance(x, str) for x in s[k])):
                    raise MappingError(f"{w}.{k}: expected a list of strings")
            if unknown := sorted(set(s["types"]) - known):
                raise MappingError(f"{w}.types: not node types of this mapping: {unknown}")
            if "$key" not in s["cypher"]:
                raise MappingError(f"{w}.cypher: must use $key (the node's key)")
            tables.append(
                TableSpec(
                    frozenset(s["types"]),
                    s.get("title", ""),
                    tuple(s["columns"]),
                    s["cypher"].strip(),
                    str(s.get("note", "")).strip(),
                )
            )
        text = TextMap(
            SourceFields(frozenset(types), **names, whole=tuple(sorted(whole.items()))),
            d.get("revision", "").strip(),
            tuple(tables),
        )
    try:
        return Neo4jMapping(
            name=data["name"],
            labels=tuple(labels),
            edges=tuple(edges),
            exclude_labels=frozenset(data.get("exclude_labels", ())),
            queries=tuple(queries),
            hidden_properties=frozenset(data.get("hidden_properties", ())),
            write={k: frozenset(v) for k, v in write.items()},
            defaults=dict(defaults),
            text=text,
        )
    except ValueError as exc:
        raise MappingError(f"{where}: {exc}") from exc


def load_mapping(path: str | Path) -> Neo4jMapping:
    path = Path(path)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise MappingError(f"{path}: {exc}") from exc
    return mapping_from_dict(data, str(path))
