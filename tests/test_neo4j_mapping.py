"""The Neo4j adapter's pure parts: mapping, node conversion, Cypher builders (no database)."""

from __future__ import annotations

import pytest

from graphkit_core.model import MAX_CHARS, brief
from graphkit_core.sources.neo4j import (
    LabelMap,
    Neo4jMapping,
    facts_of,
    neighbourhood_cypher,
    node_from_neo4j,
)
from graphkit_core.sources.presets.codegraph import CODEGRAPH

M = Neo4jMapping(
    "t",
    (
        LabelMap("Function", "Function", "usr", "qname", "#a06030"),
        LabelMap("Symbol", "Symbol", "usr", "qname"),
    ),
    hidden_properties=frozenset({"secret"}),
)


def test_most_specific_label_wins_whatever_the_order():
    assert M.label_for(["Symbol", "Function"]).type == "Function"
    assert M.label_for(["Function", "Symbol"]).type == "Function"
    assert M.label_for(["Symbol"]).type == "Symbol"
    assert M.label_for(["Other"]) is None


def test_node_id_is_type_and_key_text_is_display_property():
    n = node_from_neo4j(M, ["Symbol", "Function"], {"usr": "c:@F@f#", "qname": "ns::f"}, "4:x:1")
    assert (n.id, n.type, n.label) == ("Function:c:@F@f#", "Function", "ns::f")


def test_fallbacks_for_missing_text_key_and_unmapped_labels():
    assert node_from_neo4j(M, ["Function"], {"usr": "u"}, "e").label == "u"
    assert node_from_neo4j(M, ["Function"], {"qname": "q"}, "e1").id == "Function:e1"
    n = node_from_neo4j(M, ["Weird"], {"name": "w"}, "e2")
    assert (n.id, n.type, n.label) == ("Weird:e2", "Weird", "w")


def test_a_node_keeps_whole_values_all_labels_and_names_what_is_left_out():
    props = {"usr": "u", "secret": 1, "calls": list(range(20)), "doc": "x" * 500}
    n = node_from_neo4j(M, ["Symbol", "Function"], props, "e")
    assert dict(n.properties) == {"usr": "u", "calls": list(range(20)), "doc": "x" * 500}
    assert list(n.properties) == ["calls", "doc", "usr"]  # a card shows the first few
    assert n.labels == ("Function", "Symbol")
    assert n.missing == {"secret"} and not n.complete and not n.computed
    assert node_from_neo4j(M, ["Function"], {"usr": "u"}, "e").complete


def test_values_are_cut_only_when_shown():
    assert brief(list(range(20))) == [*range(8), "... 12 more"]
    assert len(brief("x" * 500)) == MAX_CHARS + 3
    assert brief(7) == 7 and brief("short") == "short" and brief([1, 2]) == [1, 2]


def test_facts_come_as_plain_data_or_as_the_drivers_own_node():
    class DriverNode(dict):
        element_id, labels = "4:x:1", frozenset({"Function"})

    plain = {"id": "4:x:1", "labels": ["Function"], "properties": {"usr": "u"}}
    for n in (plain, DriverNode(usr="u")):
        eid, labels, props = facts_of(n)
        assert (eid, set(labels), dict(props)) == ("4:x:1", {"Function"}, {"usr": "u"})


def test_types_registry_keeps_first_colour_per_type():
    reg = M.types()
    assert reg.node_type("Function").style == {"color": "#a06030"}
    assert reg.node_type("Symbol").style == {}


@pytest.mark.parametrize(
    "direction,pattern", [("out", "-[r]->"), ("in", "<-[r]-"), ("both", "-[r]-(n)")]
)
def test_neighbourhood_cypher_direction_and_bounds(direction, pattern):
    cy = neighbourhood_cypher(direction)
    assert pattern in cy
    for param in ("$seeds", "$exclude", "$excluded_labels", "$limit", "$types", "$node_labels"):
        assert param in cy


def test_codegraph_preset_is_consistent():
    labels = [m.label for m in CODEGRAPH.labels]
    assert len(labels) == len(set(labels))
    # every specific symbol kind comes before the generic :Symbol it also carries
    assert labels.index("Symbol") > max(labels.index(k) for k in ("Function", "Class", "Field"))
    assert "KgDoc" in CODEGRAPH.exclude_labels
    for q in CODEGRAPH.queries:
        if q.returns == "graph":  # a derived graph: columns nodes and edges
            assert "AS nodes" in q.cypher and "AS edges" in q.cypher
            continue
        assert "$limit" in q.cypher and " AS n" in q.cypher or "RETURN n" in q.cypher
        for p in q.spec.params:
            assert f"${p}" in q.cypher, (q.spec.name, p)


def test_codegraph_maps_refactor_proposals():
    assert CODEGRAPH.label_for(["Annotation", "RefactorProposal"]).key == "id"
    assert "PROPOSAL_TARGETS" in {e.name for e in CODEGRAPH.edge_types}
