"""Expand-on-demand: bounded batches, edges to what is shown, paging, exhaustion, hiding."""

import pytest

from graphkit_core.model import Edge, Graph, Node, Subgraph
from graphkit_core.sources import Explorer, GraphQuery, InMemorySource


def hub_source() -> InMemorySource:
    """'hub' is called by c0..c6; c0 also calls c1; 'base' is hub's base class."""
    g = Graph()
    for i in ["hub", "base", *[f"c{k}" for k in range(7)]]:
        g.add_node(Node(i, "Function"))
    for k in range(7):
        g.add_edge(Edge(f"call{k}", "CALLS", f"c{k}", "hub"))
    g.add_edge(Edge("c0c1", "CALLS", "c0", "c1"))
    g.add_edge(Edge("inh", "INHERITS", "hub", "base"))
    return InMemorySource(g)


def test_shown_nodes_are_not_returned_or_counted_but_their_edges_are():
    src = hub_source()
    sub = src.query(
        GraphQuery(seeds=("hub",), direction="in", limit=3, shown=frozenset({"hub", "c0"}))
    )
    ids = [n.id for n in sub.nodes]
    assert ids[0] == "hub" and "c0" not in ids and len(ids) == 4  # hub free + 3 new
    assert sub.truncated and sub.total == 6  # c1..c6 were candidates
    assert any(e.source == "c0" and e.target == "c1" for e in sub.edges if "c1" in ids)


def test_expand_pages_through_neighbours_then_is_exhausted():
    ex = Explorer(hub_source(), limit=3)
    ex.load(["hub"], depth=0)
    first = ex.expand("hub", direction="in", edge_types={"CALLS"})
    assert len(first.added) == 3 and first.truncated and first.total == 7
    assert first.remaining == 4
    second = ex.expand("hub", direction="in", edge_types={"CALLS"})
    assert len(second.added) == 3 and not set(second.added) & set(first.added)
    third = ex.expand("hub", direction="in", edge_types={"CALLS"})
    assert len(third.added) == 1 and third.exhausted and not third.truncated
    again = ex.expand("hub", direction="in", edge_types={"CALLS"})
    assert again.added == () and again.exhausted
    assert len(ex.graph) == 8  # hub + c0..c6


def test_new_nodes_connect_to_what_is_already_shown():
    ex = Explorer(hub_source(), limit=10)
    ex.load(["c1"], depth=0)
    ex.expand("c1", direction="in")  # brings c0, with its edge to c1
    assert ex.graph.neighbors("c1") == ["c0"]
    ex.expand("c0", direction="out")  # brings hub; c0 -> c1 already shown, c0 -> hub new
    assert set(ex.graph.neighbors("c0", "out")) == {"c1", "hub"}


def test_one_change_event_per_expansion():
    ex, events = Explorer(hub_source(), limit=10), []
    ex.load(["hub"], depth=0)
    ex.graph.subscribe(events.append)
    ex.expand("hub")
    assert len(events) == 1 and len(events[0].added_nodes) == 8  # base + 7 callers


def test_hide_removes_and_lets_nodes_come_back():
    ex = Explorer(hub_source(), limit=10)
    ex.load(["hub"], depth=0)
    assert ex.expand("hub", direction="in").exhausted
    ex.hide(["c3", "c4", "not-there"])
    assert "c3" not in ex.graph and len(ex.graph) == 6
    back = ex.expand("hub", direction="in")
    assert set(back.added) == {"c3", "c4"}


def test_load_replaces_or_adds():
    ex = Explorer(hub_source())
    ex.load(["base"], depth=0)
    ex.load(["c0"], depth=0, replace=False)
    assert set(ex.graph.nodes) == {"base", "c0"}
    ex.load(["c5"], depth=0)
    assert set(ex.graph.nodes) == {"c5"}
    with pytest.raises(ValueError):
        ex.load([])  # no seeds, no named query


def test_a_replacing_load_keeps_what_both_show():
    # a node in both results stays (so a renderer keeps it where it is drawn, D30)
    ex, events = Explorer(hub_source()), []
    ex.load(["hub"], depth=1)
    ex.graph.subscribe(events.append)
    ex.load(["c0"], depth=1)  # c0's neighbours: hub and c1
    assert set(ex.graph.nodes) == {"c0", "hub", "c1"}
    (change,) = events
    assert "hub" not in change.removed_nodes and "c0" not in change.added_nodes
    assert "c2" in change.removed_nodes and change.added_nodes == []


def test_a_kept_node_keeps_properties_a_computed_or_partial_one_leaves_out():
    g = Graph()
    full = Node("gui", "Component", "Gui", {"kind": "module", "layer": "3 Core"}, computed=True)
    g.add_node(full)
    ex = Explorer(InMemorySource(g))
    ex.load(["gui"], depth=0)
    ex.apply_load(Subgraph((Node("gui", "Component", "Gui", {"calls": 5}, computed=True),)))
    kept = ex.graph.node("gui")
    assert kept.properties == {"kind": "module", "layer": "3 Core", "calls": 5}
    assert kept.computed and kept.complete

    ex.apply_load(Subgraph((Node("f", "Function", "f", {"line": 3, "doc": "d"}),)))
    ex.apply_load(Subgraph((Node("f", "Function", "f", {"n": 1}, missing=None),)))
    assert ex.graph.node("f").properties == {"line": 3, "doc": "d", "n": 1}
    assert ex.graph.node("f").complete  # the two together have everything
    ex.apply_load(Subgraph((Node("f", "Function", "f", {"line": 4}),)))
    assert ex.graph.node("f").properties == {"line": 4}  # complete: the rest is gone there too


def test_a_node_knows_how_many_neighbours_are_left_out():
    ex = Explorer(hub_source(), limit=3)
    ex.load(["hub"], depth=0)
    g = ex.graph
    assert g.left_out("hub") is None  # nobody has asked yet
    ex.expand("hub")
    assert g.left_out("hub") == 5  # 8 neighbours, 3 shown
    ex.hide([g.neighbors("hub")[0]])
    assert g.left_out("hub") == 6  # right without asking again
    ex.expand("hub", limit=50)
    assert g.left_out("hub") == 0
    assert g.left_out("hub", "in", ["CALLS"]) is None  # another question
    ex.expand("hub", "in", ["CALLS"])
    assert g.left_out("hub", "in", ["CALLS"]) == 0
    ex.load(["hub"], depth=0)
    assert g.left_out("hub") is None  # read anew: the source may have changed
