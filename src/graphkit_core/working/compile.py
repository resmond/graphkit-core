"""Compilation: the rows of a question's steps joined into one working graph.

A node is a value of a step's key column (a ``uid`` where the source has one), so a node that
several steps find is one node; its properties are joined (``Graph.merge``). A link becomes an
edge between two such nodes, of this step or an earlier one. The working graph remembers which
steps found each node and edge, and which revision of the source the rows came from. A node or
edge found again keeps the properties an earlier step gave it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from graphkit_core.model import Edge, Graph, Node, Subgraph
from graphkit_core.working.steps import Ask, Question, Rows, run


def edge_id(type_: str, source: str, target: str) -> str:
    return f"{type_}:{source}>{target}"


@dataclass
class WorkingGraph:
    """What a question found, in one graph: facts from its steps, and later derived edges."""

    question: Question
    inputs: Mapping[str, Any]
    revision: str  # of the source the rows came from
    rows: Mapping[str, Rows]
    graph: Graph = field(default_factory=Graph)
    found_by: dict[str, list[str]] = field(default_factory=dict)  # node or edge id -> step ids

    def nodes_of(self, step_id: str, label: str | None = None) -> list[Node]:
        """The nodes a step found, in the order of its rows."""
        return [
            self.graph.node(i)
            for i, steps in self.found_by.items()
            if step_id in steps
            and i in self.graph
            and (label is None or self.graph.node(i).type == label)
        ]

    def edges_of(self, step_id: str, type_: str | None = None) -> list[Edge]:
        return [
            self.graph.edges[i]
            for i, steps in self.found_by.items()
            if step_id in steps
            and i in self.graph.edges
            and (type_ is None or self.graph.edges[i].type == type_)
        ]

    def nodes_in(self, part: str, label: str | None = None) -> list[Node]:
        """The nodes the steps of one part found (``Step.part``), each once, in order."""
        out: dict[str, Node] = {}
        for step in self.question.in_part(part):
            out.update((n.id, n) for n in self.nodes_of(step.id, label) if n.id not in out)
        return list(out.values())

    def edges_in(self, part: str, type_: str | None = None) -> list[Edge]:
        """The edges the steps of one part found, each once, in order."""
        out: dict[str, Edge] = {}
        for step in self.question.in_part(part):
            out.update((e.id, e) for e in self.edges_of(step.id, type_) if e.id not in out)
        return list(out.values())

    def rows_in(self, part: str) -> bool:
        """Whether any step of the part found anything."""
        return any(self.rows.get(s.id) for s in self.question.in_part(part))

    @property
    def limits(self) -> dict[str, tuple[str, ...]]:
        """Each step's known limits, by step id: what it cannot see."""
        return {s.id: s.limits for s in self.question.steps if s.limits}


def _value(v: Any) -> str:
    return v if isinstance(v, str) else str(v)


def compile_rows(
    question: Question, inputs: Mapping[str, Any], rows: Mapping[str, Rows], revision: str
) -> WorkingGraph:
    """Join each step's rows into one graph, step by step, in the question's order."""
    wg = WorkingGraph(question, question.given(inputs), revision, rows)

    def found(item_id: str, step_id: str) -> None:
        steps = wg.found_by.setdefault(item_id, [])
        if step_id not in steps:
            steps.append(step_id)

    for step in question.steps:
        nodes: list[Node] = []
        edges: list[Edge] = []
        for row in rows.get(step.id, ()):
            for spec in step.nodes:
                key = row.get(spec.key)
                if key is None:
                    continue
                props = {p: row[c] for p, c in spec.about.items() if row.get(c) is not None}
                nid = _value(key)
                before = wg.graph.nodes.get(nid)
                label = (
                    _value(props["name"]) if "name" in props else before.label if before else nid
                )
                nodes.append(Node(nid, spec.label, label, props, (spec.label,), missing=None))
            for ln in step.links:
                a, b = row.get(ln.source), row.get(ln.target)
                if a is None or b is None:
                    continue
                props = {p: row[c] for p, c in ln.about.items() if row.get(c) is not None}
                a, b = _value(a), _value(b)
                kind = ln.type_of(row)
                eid = edge_id(kind, a, b)
                before = wg.graph.edges.get(eid)
                if before is not None:  # found again: keep what the earlier step said of it
                    props = {**before.properties, **props}
                edges.append(Edge(eid, kind, a, b, props))
        wg.graph.merge(Subgraph(tuple(nodes), tuple(edges)))
        for n in nodes:
            found(n.id, step.id)
        for e in edges:
            if e.id in wg.graph.edges:
                found(e.id, step.id)
    return wg


def compile_record(question: Question, record: Mapping[str, Any]) -> WorkingGraph:
    """A recorded run (codegraph's ``--record``: inputs, revision, each step's rows)."""
    if record.get("question") not in (None, question.id):
        raise ValueError(f"the recording is of {record['question']!r}, not {question.id!r}")
    return compile_rows(question, record["inputs"], record["steps"], record.get("revision", ""))


def compile_live(
    question: Question, inputs: Mapping[str, Any], ask: Ask, revision: str
) -> WorkingGraph:
    """Run the steps now, through ``ask``, and join what they find."""
    return compile_rows(question, inputs, run(question, inputs, ask), revision)
