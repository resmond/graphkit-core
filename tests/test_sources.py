"""GraphSource protocol and the in-memory source, on a codegraph-shaped graph."""

import pytest

from graphkit_core.model import Edge, Graph, Node
from graphkit_core.sources import (
    Capability,
    GraphEdit,
    GraphQuery,
    GraphSource,
    InMemorySource,
    NotSupported,
)


def codegraph_like() -> InMemorySource:
    """PartDesign::Pad and friends: inheritance, members, callers."""
    g = Graph()
    nodes = {
        "Feature": "Class",
        "FeatureExtrude": "Class",
        "Pad": "Class",
        "Pocket": "Class",
        "Pad::execute": "Function",
        "Pocket::execute": "Function",
        "extrude": "Function",
        "Length": "Field",
    }
    for i, t in nodes.items():
        g.add_node(Node(i, t))
    edges = [
        ("FeatureExtrude", "INHERITS", "Feature"),
        ("Pad", "INHERITS", "FeatureExtrude"),
        ("Pocket", "INHERITS", "FeatureExtrude"),
        ("Pad", "CONTAINS", "Pad::execute"),
        ("Pocket", "CONTAINS", "Pocket::execute"),
        ("FeatureExtrude", "CONTAINS", "extrude"),
        ("FeatureExtrude", "CONTAINS", "Length"),
        ("Pad::execute", "CALLS", "extrude"),
        ("Pocket::execute", "CALLS", "extrude"),
    ]
    for n, (a, t, b) in enumerate(edges):
        g.add_edge(Edge(f"e{n}", t, a, b))
    return InMemorySource(g)


def ids(sub):
    return [n.id for n in sub.nodes]


def test_is_a_graph_source_with_all_capabilities():
    src = codegraph_like()
    assert isinstance(src, GraphSource)
    caps = src.describe().capabilities
    assert Capability.SUBSCRIBE in caps and Capability.APPLY in caps


def test_depth_and_direction():
    src = codegraph_like()
    callers = src.query(
        GraphQuery(seeds=("extrude",), direction="in", edge_types=frozenset({"CALLS"}))
    )
    assert ids(callers) == ["extrude", "Pad::execute", "Pocket::execute"]
    assert {e.type for e in callers.edges} == {"CALLS"} and not callers.truncated
    two = src.query(GraphQuery(seeds=("Pad",), depth=2, direction="out"))
    assert ids(two) == ["Pad", "FeatureExtrude", "Pad::execute", "Feature", "extrude", "Length"]
    assert ids(src.query(GraphQuery(seeds=("Pad",), depth=0))) == ["Pad"]


def test_edges_returned_only_between_returned_nodes():
    sub = codegraph_like().query(GraphQuery(seeds=("Pad",), depth=1))
    got = set(ids(sub))
    assert all(e.source in got and e.target in got for e in sub.edges)


def test_limit_truncates_breadth_first_and_says_so():
    src = codegraph_like()
    sub = src.query(GraphQuery(seeds=("FeatureExtrude",), depth=2, limit=3))
    assert len(sub.nodes) == 3 and sub.truncated and "limit 3" in sub.note
    assert ids(sub)[0] == "FeatureExtrude"  # seeds first, then nearest
    # extrude has 3 incoming edges (2 CALLS, 1 CONTAINS): 4 nodes fit a limit of 4 exactly
    exact = src.query(GraphQuery(seeds=("extrude",), direction="in", limit=4))
    assert len(exact.nodes) == 4 and not exact.truncated  # nothing left out
    one_short = src.query(GraphQuery(seeds=("extrude",), direction="in", limit=3))
    assert one_short.truncated


def test_node_type_filter():
    sub = codegraph_like().query(
        GraphQuery(seeds=("FeatureExtrude",), depth=1, node_types=frozenset({"Class"}))
    )
    assert ids(sub) == ["FeatureExtrude", "Feature", "Pad", "Pocket"]  # neighbours by edge id


def test_bad_queries():
    src = codegraph_like()
    with pytest.raises(ValueError, match="seeds, a named query or a walk"):
        GraphQuery()
    with pytest.raises(ValueError, match="limit"):
        GraphQuery(seeds=("Pad",), limit=0)
    with pytest.raises(KeyError, match="nope"):
        src.query(GraphQuery(seeds=("nope",)))
    with pytest.raises(NotSupported):
        src.query(GraphQuery(named="callers", params={"symbol": "x"}))


def test_subscribe_and_apply():
    src, events = codegraph_like(), []
    stop = src.subscribe(events.append)
    src.apply(GraphEdit("Length", {"group": "Side1", "doc": "Pad length"}))
    assert events[-1].updated_nodes[0].properties["doc"] == "Pad length"
    stop()
    with pytest.raises(KeyError):
        src.apply(GraphEdit("ghost", {"x": 1}))
