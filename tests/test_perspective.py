"""Perspectives (D25, step 1): the format is checked strictly, and resolve sets the channels."""

import pytest

from graphkit_core.model import Edge, EdgeType, Graph, Node, NodeType, TypeRegistry
from graphkit_core.perspective import (
    VOCABULARY,
    Looks,
    PerspectiveError,
    loads,
    parse,
    resolve,
)

TEXT = """
name = "mutators"
description = "What changes the dependency graph"
tags = ["dependency-graph"]

[params]
module = "src/App/"

[selection]
query = "callers"
args = { name = "App::DocumentObject::touch", depth = 2 }

[[rules]]
match = { type = "Function" }
form = "name-type"

[[rules]]
match = { type = "Function", where = { file = { prefix = "{module}" } } }
form = "card"
fields = ["file", "line", "missing"]
color = "#d04040"

[[rules]]
match = { where = { lines = { gt = 100 } } }
border_color = "#ff0"

[[rules]]
match = { selected = false, type = "Class" }
opacity = 0.25

[[rules]]
match = { edge = ["CALLS"] }
style = "dashed"
"""


@pytest.fixture
def graph():
    g = Graph()
    g.add_node(Node("a", "Function", "touch", {"file": "src/App/A.cpp", "line": 10, "lines": 5}))
    g.add_node(Node("b", "Function", "draw", {"file": "src/Gui/B.cpp", "line": 3, "lines": 140}))
    g.add_node(Node("c", "Class", "DocumentObject"))
    g.add_node(Node("d", "Class", "Document"))
    g.add_edge(Edge("e1", "CALLS", "b", "a"))
    g.add_edge(Edge("e2", "INHERITS", "c", "d"))
    g.add_edge(Edge("e3", "CONTAINS", "c", "a"))
    return g


TYPES = TypeRegistry(
    [NodeType("Function", "Function", style={"color": "#4a7"}), NodeType("Class", "Class")],
    [EdgeType("INHERITS", style={"color": "#888", "style": "dotted"})],
)


def test_parse_and_bind():
    p = loads(TEXT)
    assert p.name == "mutators" and p.tags == ("dependency-graph",)
    assert p.selection.query == "callers" and p.selection.args["depth"] == 2
    assert len(p.rules) == 5 and p.rules[-1].kind == "edge"
    assert p.uses_selection
    bound = p.bind(module="src/Gui/")
    assert bound.rules[1].match["where"]["file"]["prefix"] == "src/Gui/"
    with pytest.raises(PerspectiveError, match="unknown"):
        p.bind(nope=1)


def test_resolve(graph):
    looks = resolve(loads(TEXT).bind(), graph, TYPES, selected=["d"])
    assert isinstance(looks, Looks) and looks.perspective == "mutators"
    a, b, c, d = (looks.nodes[k] for k in "abcd")
    # a: card in src/App, missing field skipped; colour from the rule, not the type
    assert a.form == "card" and a.color == "#d04040"
    assert a.lines == ("file: src/App/A.cpp", "line: 10")
    # b: name-type from the first rule; the type's colour; border from lines > 100
    assert b.form == "name-type" and b.lines == ("Function",) and b.color == "#4a7"
    assert b.border_color == "#ff0"
    # c is a class not selected: faint; d is selected: untouched
    assert c.opacity == 0.25 and d.opacity == 1.0 and c.form == "name"
    # edges: type style applies (EdgeType.style), rules override, faint ends make faint edges
    assert looks.edges["e1"].style == "dashed"
    assert looks.edges["e2"].style == "dotted" and looks.edges["e2"].color == "#888"
    assert looks.edges["e2"].opacity == 0.25 and looks.edges["e3"].opacity == 0.25


def test_no_perspective_gives_type_defaults(graph):
    looks = resolve(None, graph, TYPES)
    assert looks.perspective is None
    assert looks.nodes["a"].form == "name" and looks.nodes["a"].color == "#4a7"
    assert looks.nodes["c"].color is None and looks.edges["e1"].style == "solid"


def test_card_default_fields(graph):
    p = parse({"name": "cards", "rules": [{"match": {}, "form": "card"}]})
    assert resolve(p, graph).nodes["a"].lines == ("file: src/App/A.cpp", "line: 10", "lines: 5")


@pytest.mark.parametrize(
    "data, where",
    [
        ({}, "name: required"),
        ({"name": "x", "colour": 1}, "colour: unknown key"),
        ({"name": "x", "camera": {}}, "camera: not supported yet"),
        ({"name": "x", "rules": [{"match": {}, "form": "big"}]}, "rules[0].form: one of dot"),
        ({"name": "x", "rules": [{"match": {}}]}, "rules[0]: sets no channel"),
        ({"name": "x", "rules": [{"match": {"edge": "C"}, "form": "dot"}]}, "not a edge channel"),
        ({"name": "x", "rules": [{"match": {"kind": "C"}, "opacity": 1}]}, "rules[0].match.kind"),
        ({"name": "x", "rules": [{"color": "red"}]}, "rules[0].color: a colour"),
        ({"name": "x", "rules": [{"opacity": 2}]}, "a number from 0.0 to 1.0"),
        (
            {"name": "x", "rules": [{"match": {"where": {"f": {"like": 1}}}, "opacity": 1}]},
            "rules[0].match.where.f: one operator",
        ),
        ({"name": "x", "selection": {"name": "q"}}, "selection: a table with query"),
    ],
)
def test_errors_say_where(data, where):
    with pytest.raises(PerspectiveError, match=where.replace("[", r"\[").replace("]", r"\]")):
        parse(data)


def test_bad_toml():
    with pytest.raises(PerspectiveError, match="not valid TOML"):
        loads("name = ")


def test_vocabulary_names_every_channel():
    assert set(VOCABULARY["node_channels"]) == {
        "form",
        "fields",
        "color",
        "border_color",
        "text_color",
        "opacity",
    }
    assert "camera" in VOCABULARY["not_yet"]


def test_comparisons_tolerate_mixed_types(graph):
    p = parse({"name": "x", "rules": [{"match": {"where": {"file": {"gt": 3}}}, "opacity": 0.5}]})
    assert resolve(p, graph).nodes["a"].opacity == 1.0
