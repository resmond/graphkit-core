"""Probes (qt-graphkit D35): silent counts of what a source holds, giving its ``Schema``.

``probe_graph`` counts an in-memory graph (node types stand for labels). ``probe_cypher``
counts a Neo4j database through ``run(cypher, **params) -> rows``. It needs no driver here, so
it is tested with a stand-in. Its statements are kept simple and bounded:
- labels are counted from the count store;
- each label's outgoing relationships are counted by type and by the label they reach;
- fan-out is a degree count per node (``COUNT {}``), summarised by Cypher;
- property values are counted over a sample of each label's nodes.

A source that keeps several projects in one database (codegraph: a ``project`` property on
every node, qt-graphkit D16) is probed for one ``project``.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime
from typing import Any

from graphkit_core.model import Graph
from graphkit_core.schema.classes import FanOut
from graphkit_core.schema.model import LabelStats, PropertyStats, Schema, StepStats

SAMPLE = 10_000  # nodes per label whose property values are counted

Run = Callable[..., list[Mapping[str, Any]]]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# ---- an in-memory graph ----------------------------------------------------------------
def probe_graph(graph: Graph, source: str = "memory", revision: str = "") -> Schema:
    """The schema of ``graph``: node types as labels, edge types as relationships."""
    by_label: dict[str, list[str]] = defaultdict(list)
    for node in graph.nodes.values():
        by_label[node.type].append(node.id)
    labels = []
    for label in sorted(by_label):
        ids = by_label[label]
        present: Counter[str] = Counter()
        values: dict[str, set[str]] = defaultdict(set)
        for i in ids:
            for k, v in graph.node(i).properties.items():
                present[k] += 1
                values[k].add(repr(v))
        props = tuple(PropertyStats(k, present[k], len(values[k])) for k in sorted(present))
        labels.append(LabelStats(label, len(ids), props))
    # per label, relationship and direction: each node's count, and the labels reached
    counts: dict[tuple[str, str, str], Counter[str]] = defaultdict(Counter)
    targets: dict[tuple[str, str, str], Counter[str]] = defaultdict(Counter)
    for e in graph.edges.values():
        a, b = graph.node(e.source).type, graph.node(e.target).type
        counts[(a, e.type, "out")][e.source] += 1
        targets[(a, e.type, "out")][b] += 1
        counts[(b, e.type, "in")][e.target] += 1
        targets[(b, e.type, "in")][a] += 1
    steps = []
    for key in sorted(counts):
        label = key[0]
        per_node = [counts[key].get(i, 0) for i in by_label[label]]
        steps.append(StepStats(*key, FanOut.of(per_node), dict(targets[key])))
    return Schema(source, tuple(labels), tuple(steps), revision=revision, probed_at=_now())


# ---- Neo4j -----------------------------------------------------------------------------
def quote(name: str) -> str:
    """A label or relationship type as a Cypher identifier."""
    return "`" + name.replace("`", "``") + "`"


def _where(var: str, project: str) -> str:
    return f" WHERE {var}.project = $project" if project else ""


def probe_cypher(
    run: Run,
    source: str,
    project: str = "",
    exclude: Iterable[str] = (),
    sample: int = SAMPLE,
    revision: str = "",
) -> Schema:
    """The schema of a Neo4j database, through ``run``; only ``project``'s nodes when one is
    given; labels in ``exclude`` are left out (and so are the steps that reach them)."""
    skip = set(exclude)
    names = sorted(r["label"] for r in run("CALL db.labels() YIELD label RETURN label"))
    names = [n for n in names if n not in skip]
    p = {"project": project} if project else {}
    size = {}
    for name in names:
        q = quote(name)
        count = int(run(f"MATCH (n:{q}){_where('n', project)} RETURN count(n) AS c", **p)[0]["c"])
        if count:
            size[name] = count
    labels, steps = [], []
    for name, count in size.items():
        q = quote(name)
        rows = run(
            f"MATCH (n:{q}){_where('n', project)} WITH n LIMIT $sample "
            "UNWIND keys(n) AS k "
            "RETURN k AS name, count(*) AS present, count(DISTINCT n[k]) AS distinct",
            sample=sample,
            **p,
        )
        sampled = count > sample
        props = tuple(
            PropertyStats(r["name"], int(r["present"]), int(r["distinct"]), sampled)
            for r in sorted(rows, key=lambda r: r["name"])
        )
        labels.append(LabelStats(name, count, props))
        steps += _steps_of(run, name, project, size, p)
    return Schema(source, tuple(labels), tuple(steps), project, revision, _now())


def _steps_of(
    run: Run, name: str, project: str, size: Mapping[str, int], p: Mapping[str, Any]
) -> list[StepStats]:
    """The steps from ``name``. A node may carry several labels (codegraph: Symbol and
    Function); the label reached is its most specific one, the one with the fewest nodes."""
    q = quote(name)
    out = []
    for direction, arrow in (("out", ("-", "->")), ("in", ("<-", "-"))):
        rows = run(
            f"MATCH (n:{q}){arrow[0]}[r]{arrow[1]}(m){_where('n', project)} "
            "RETURN type(r) AS rel, labels(m) AS to, count(*) AS c",
            **p,
        )
        reached: dict[str, Counter[str]] = defaultdict(Counter)
        for r in rows:
            known = [x for x in r["to"] if x in size]  # not excluded, has nodes here
            to = min(known, key=lambda x: (size[x], x)) if known else None
            if to is not None:
                reached[r["rel"]][to] += int(r["c"])
        for rel in sorted(reached):
            f = run(
                f"MATCH (n:{q}){_where('n', project)} "
                f"WITH COUNT {{ (n){arrow[0]}[:{quote(rel)}]{arrow[1]}() }} AS k "
                "RETURN count(*) AS nodes, sum(k) AS edges, min(k) AS min, "
                "percentileDisc(k, 0.5) AS median, percentileDisc(k, 0.95) AS p95, "
                "max(k) AS max",
                **p,
            )[0]
            fan = FanOut(**{k: int(f[k] or 0) for k in FanOut().to_dict()})
            out.append(StepStats(name, rel, direction, fan, dict(reached[rel])))
    return out
