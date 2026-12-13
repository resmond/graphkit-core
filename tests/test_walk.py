"""Walks (qt-graphkit D35): a query as a route out from a focus, checked against the schema."""

import pytest

from graphkit_core.model import Edge, Graph, Node
from graphkit_core.schema import (
    WalkError,
    parse_walk,
    probe_graph,
    ring_labels,
    run_walk,
    step_options,
    walk_cypher,
)
from graphkit_core.sources import GraphQuery, InMemorySource


@pytest.fixture
def graph() -> Graph:
    # main calls a, b; a calls c; c is declared in f1; every function in f1 or f2
    g = Graph()
    for f in ("f1", "f2"):
        g.add_node(Node(f, "File", f))
    for n in ("main", "a", "b", "c"):
        g.add_node(Node(n, "Function", n, {"name": n}))
    for i, (s, t) in enumerate([("main", "a"), ("main", "b"), ("a", "c"), ("c", "main")]):
        g.add_edge(Edge(f"call{i}", "CALLS", s, t))
    for n, f in (("main", "f1"), ("a", "f2"), ("b", "f2"), ("c", "f1")):
        g.add_edge(Edge(f"decl:{n}", "DECLARED_IN", n, f))
    return g


WALK = {
    "focus": {"label": "Function", "where": {"name": "main"}},
    "steps": [
        {"relationship": "CALLS", "direction": "out"},
        {"relationship": "CALLS", "direction": "out", "cap": 5},
    ],
}


def test_a_walk_reads_and_writes_its_dict_form():
    w = parse_walk(WALK)
    assert w.focus.label == "Function" and dict(w.focus.where) == {"name": "main"}
    assert [(s.relationship, s.direction, s.cap) for s in w.steps] == [
        ("CALLS", "out", 50),
        ("CALLS", "out", 5),
    ]
    assert parse_walk(w.to_dict()) == w
    for bad, says in [
        ({}, "a focus"),
        ({"focus": {}}, "a label, or the nodes"),
        ({"focus": {"label": "F"}, "steps": [{"relationship": "X", "direction": "up"}]}, "one of"),
        ({"focus": {"label": "F"}, "steps": [{"relationship": "X", "cap": 0}]}, "1 to 1000"),
    ]:
        with pytest.raises(WalkError, match=says):
            parse_walk(bad)


def test_a_walk_is_checked_against_the_schema(graph):
    schema = probe_graph(graph)
    parse_walk(WALK, schema)
    with pytest.raises(WalkError, match="'Nope' has no nodes"):
        parse_walk({"focus": {"label": "Nope"}}, schema)
    with pytest.raises(WalkError, match="does not leave File"):
        parse_walk({"focus": {"label": "File"}, "steps": [{"relationship": "CALLS"}]}, schema)
    bad_way = {"focus": {"label": "File"}, "steps": [{"relationship": "DECLARED_IN"}]}
    with pytest.raises(WalkError, match="goes in from here"):
        parse_walk(bad_way, schema)
    bad_keep = {
        "focus": {"label": "Function"},
        "steps": [{"relationship": "DECLARED_IN", "keep": "Function"}],
    }
    with pytest.raises(WalkError, match="reaches File"):
        parse_walk(bad_keep, schema)


def test_the_next_steps_come_from_the_last_rings_labels(graph):
    schema = probe_graph(graph)
    w = parse_walk({"focus": {"label": "Function"}, "steps": [{"relationship": "DECLARED_IN"}]})
    assert ring_labels(w, schema) == [{"Function"}, {"File"}]
    assert [(o.relationship, o.direction) for o in step_options(w, schema)] == [
        ("DECLARED_IN", "in")
    ]
    start = parse_walk({"focus": {"label": "Function"}})
    assert {(o.relationship, o.direction) for o in step_options(start, schema)} == {
        ("CALLS", "out"),
        ("CALLS", "in"),
        ("DECLARED_IN", "out"),
    }


def test_rings_are_measured_along_the_walk(graph):
    rings, reached, cut = run_walk(graph, parse_walk(WALK))
    assert rings == {"main": 0, "a": 1, "b": 1, "c": 2}
    assert reached == [2, 1] and not cut
    capped = parse_walk({**WALK, "steps": [{"relationship": "CALLS", "cap": 1}]})
    rings, reached, _ = run_walk(graph, capped)
    assert rings == {"main": 0, "a": 1} and reached == [2]
    rings, _, cut = run_walk(graph, parse_walk(WALK), limit=2)
    assert len(rings) == 2 and cut
    back = parse_walk({"focus": {"ids": ["c"]}, "steps": [{"relationship": "CALLS"}]})
    assert run_walk(graph, back)[0] == {"c": 0, "main": 1}  # c calls main
    either = parse_walk(
        {"focus": {"ids": ["c"]}, "steps": [{"relationship": "CALLS", "direction": "both"}]}
    )
    assert run_walk(graph, either)[0] == {"c": 0, "main": 1, "a": 1}


def test_an_in_memory_source_runs_a_walk(graph):
    sub = InMemorySource(graph).query(GraphQuery(walk=WALK))
    assert dict(sub.rings) == {"main": 0, "a": 1, "b": 1, "c": 2}
    assert {e.type for e in sub.edges} == {"CALLS"}  # only the walk's relationships
    assert {(e.source, e.target) for e in sub.edges} >= {("main", "a"), ("a", "c")}
    capped = {**WALK, "steps": [{"relationship": "CALLS", "cap": 1}]}
    assert InMemorySource(graph).query(GraphQuery(walk=capped)).note == "step 1: 1 of 2"


def test_the_cypher_for_a_walk():
    w = parse_walk(
        {
            "focus": {"label": "Function", "where": {"name": "main"}, "limit": 3},
            "steps": [
                {"relationship": "CALLS", "direction": "in", "keep": "Function", "cap": 20},
                {"relationship": "DECLARED_IN"},
            ],
        }
    )
    cypher, params = walk_cypher(w, project="freecad", exclude={"Run"}, limit=100)
    assert cypher.splitlines()[0] == (
        "MATCH (n0:`Function`) WHERE n0.project = $project AND "
        "NOT any(l IN labels(n0) WHERE l IN $exclude) AND n0[$k0] = $v0"
    )
    assert "OPTIONAL MATCH (a)<-[:`CALLS`]-(b:`Function`)" in cypher
    assert "OPTIONAL MATCH (a)-[:`DECLARED_IN`]->(b)" in cypher
    assert "c1[0..$cap1] AS r1" in cypher and "c2[0..$cap2] AS r2" in cypher
    assert cypher.splitlines()[-2] == "WITH n, ring, reached ORDER BY ring LIMIT $limit"
    assert "properties: properties(n)} AS n" in cypher.splitlines()[-1]  # plain data (D56)
    assert params == {
        "limit": 101,
        "focus_limit": 3,
        "project": "freecad",
        "exclude": ["Run"],
        "k0": "name",
        "v0": "main",
        "cap1": 20,
        "cap2": 50,
    }
    plain, p = walk_cypher(parse_walk({"focus": {"ids": ["4:x:1"]}}))
    assert plain.splitlines()[0] == "MATCH (n0) WHERE elementId(n0) IN $ids"
    assert p["ids"] == ["4:x:1"] and "[] AS reached" in plain


def test_a_walk_skips_the_nodes_excluded():
    from graphkit_core.schema import parse_walk, walk_cypher

    w = parse_walk(
        {
            "focus": {"label": "Function"},
            "steps": [{"relationship": "CALLS"}],
            "skip": ["4:x:1", "4:x:1"],
        }
    )
    assert w.skip == ("4:x:1",) and w.to_dict()["skip"] == ["4:x:1"]
    cypher, params = walk_cypher(w)
    assert params["skip"] == ["4:x:1"] and cypher.count("NOT elementId(") == 2  # focus, step
