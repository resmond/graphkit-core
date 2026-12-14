"""Graph model: integrity, neighbours, change events and batching; type registry fallbacks."""

import pytest

from graphkit_core.model import (
    Edge,
    EdgeType,
    Graph,
    GraphChange,
    Node,
    NodeType,
    PortDirection,
    PortSpec,
    Subgraph,
    TypeRegistry,
)


def small() -> Graph:
    g = Graph()
    for i, t in [("pad", "Class"), ("extrude", "Class"), ("exec", "Function"), ("len", "Field")]:
        g.add_node(Node(i, t))
    g.add_edge(Edge("e1", "INHERITS", "pad", "extrude"))
    g.add_edge(Edge("e2", "CONTAINS", "extrude", "exec"))
    g.add_edge(Edge("e3", "CONTAINS", "extrude", "len"))
    return g


def test_nodes_default_label_and_frozen_properties():
    n = Node("PartDesign::Pad", "Class", properties={"file": "FeaturePad.h"})
    assert n.label == "PartDesign::Pad"
    with pytest.raises(TypeError):
        n.properties["file"] = "x"  # type: ignore[index]


def test_neighbors_by_direction_and_type():
    g = small()
    assert g.neighbors("extrude") == ["pad", "exec", "len"]  # stable: by edge id
    assert g.neighbors("extrude", "out") == ["exec", "len"]
    assert g.neighbors("extrude", "in") == ["pad"]
    assert g.neighbors("extrude", types={"INHERITS"}) == ["pad"]


def test_edges_need_both_ends():
    g = small()
    with pytest.raises(KeyError, match="ghost"):
        g.add_edge(Edge("bad", "CALLS", "pad", "ghost"))


def test_remove_node_removes_its_edges_in_one_event():
    g, events = small(), []
    g.subscribe(events.append)
    g.remove_node("extrude")
    assert len(events) == 1
    assert sorted(events[0].removed_edges) == ["e1", "e2", "e3"]
    assert events[0].removed_nodes == ["extrude"]
    assert g.neighbors("pad") == [] and "extrude" not in g


def test_batch_merges_events_and_replacing_a_node_is_an_update():
    g, events = Graph(), []
    g.subscribe(events.append)
    with g.batch():
        g.add_node(Node("a", "Class"))
        g.add_node(Node("b", "Class"))
        g.add_edge(Edge("ab", "CALLS", "a", "b"))
        with g.batch():  # nested: joins the outer batch
            g.add_node(Node("a", "Class", label="A"))
    assert len(events) == 1
    ch: GraphChange = events[0]
    assert [n.id for n in ch.added_nodes] == ["a", "b"]
    assert [n.label for n in ch.updated_nodes] == ["A"]
    assert [e.id for e in ch.added_edges] == ["ab"]


def test_what_comes_and_goes_in_one_batch_is_not_reported_as_added():
    g, events = small(), []
    g.subscribe(events.append)
    with g.batch():
        g.add_node(Node("x", "Class"))
        g.add_edge(Edge("px", "CALLS", "pad", "x"))
        g.remove_node("x")
    assert all(not ch.added_nodes and not ch.added_edges for ch in events)


def test_facts_are_not_copied_on_their_way():
    n = Node("a", "Class", properties={"x": 1})
    assert Node("b", "Class", properties=n.properties).properties is n.properties


def test_two_partial_nodes_know_what_both_lack():
    a = Node("a", "Class", "a", {"x": 1}, missing=frozenset({"y", "z"}))
    b = Node("a", "Class", "a", {"y": 2}, missing=None)
    both = b.joined(a)
    assert both.properties == {"x": 1, "y": 2} and both.missing == {"z"} and not both.complete
    assert b.joined(Node("a", "Class", "a", {}, missing=None)).missing is None


def test_merge_query_result_skips_dangling_edges_and_unchanged_nodes():
    g, events = small(), []
    g.subscribe(events.append)
    sub = Subgraph(
        nodes=(Node("pad", "Class"), Node("pocket", "Class")),
        edges=(
            Edge("e4", "INHERITS", "pocket", "extrude"),
            Edge("e5", "CALLS", "pocket", "nowhere"),
        ),
    )
    g.merge(sub)
    assert len(events) == 1
    assert [n.id for n in events[0].added_nodes] == ["pocket"]  # pad unchanged: no event
    assert [e.id for e in events[0].added_edges] == ["e4"]  # e5's target is absent


def test_update_node_and_unsubscribe():
    g, events = small(), []
    stop = g.subscribe(events.append)
    g.update_node("len", group="Side1")
    assert g.node("len").properties["group"] == "Side1"
    stop()
    g.update_node("len", group="Side2")
    assert len(events) == 1


def test_registry_falls_back_for_unknown_types():
    reg = TypeRegistry(
        [NodeType("Class", "C++ class", style={"color": "#4a7"})], [EdgeType("CALLS")]
    )
    assert reg.node_type("Class").title == "C++ class"
    unknown = reg.node_type("PyFunc")
    assert unknown.name == "PyFunc" and not reg.has_node_type("PyFunc")
    assert reg.edge_type("INHERITS").directed
    with pytest.raises(ValueError, match="already"):
        reg.add_node_type(NodeType("Class"))


def test_node_type_ports():
    t = NodeType(
        "Function",
        ports=(PortSpec("callers", PortDirection.IN), PortSpec("calls", PortDirection.OUT)),
    )
    assert t.port("calls").direction is PortDirection.OUT
    with pytest.raises(KeyError):
        t.port("in")
    with pytest.raises(ValueError, match="duplicate"):
        NodeType("X", ports=(PortSpec("p", PortDirection.IN), PortSpec("p", PortDirection.OUT)))
