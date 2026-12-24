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
        ({"name": "x", "camera": []}, "camera: a table"),
        ({"name": "x", "rules": [{"match": {}, "form": "big"}]}, "rules[0].form: one of dot"),
        ({"name": "x", "rules": [{"match": {}}]}, "rules[0]: sets no channel"),
        ({"name": "x", "rules": [{"match": {"edge": "C"}, "form": "dot"}]}, "not a edge channel"),
        ({"name": "x", "rules": [{"match": {"kind": "C"}, "opacity": 1}]}, "rules[0].match.kind"),
        ({"name": "x", "rules": [{"color": "rouge"}]}, "rules[0].color: a colour"),
        ({"name": "x", "rules": [{"opacity": 2}]}, "a number from 0.0 to 1.0"),
        (
            {"name": "x", "rules": [{"match": {"where": {"f": {"like": 1}}}, "opacity": 1}]},
            "rules[0].match.where.f: one operator",
        ),
        ({"name": "x", "chosen": "z"}, "chosen: one of the rule sets: there are none"),
        ({"name": "x", "selection": {"name": "q"}}, "selection: unknown .'name'.; keys: query"),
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
        "depth",
        "scale",
        "desaturate",
        "emphasis",
        "outline",
        "note",
        "entry",
        "exit",
        "rich",
    }
    assert set(VOCABULARY["edge_channels"]) == {"color", "style", "opacity", "attach"}
    assert "interest" not in VOCABULARY["not_yet"] and "arrangement" not in VOCABULARY["not_yet"]


def test_comparisons_tolerate_mixed_types(graph):
    p = parse({"name": "x", "rules": [{"match": {"where": {"file": {"gt": 3}}}, "opacity": 0.5}]})
    assert resolve(p, graph).nodes["a"].opacity == 1.0


# ---- step 2: interest tiers and depth ------------------------------------------------------
CHAIN = Graph()
for n in "abcdef":
    CHAIN.add_node(Node(n, "Function", n))
for i, (s_, t_) in enumerate([("a", "b"), ("b", "c"), ("c", "d")]):
    CHAIN.add_edge(Edge(f"c{i}", "CALLS", s_, t_))
CHAIN.add_edge(Edge("u1", "USES_TYPE", "a", "e"))

TIERED = {
    "name": "tiers",
    "params": {"target": "a"},
    "interest": {"focus": "{target}", "follow": ["CALLS"], "direction": "out", "context": 1},
    "rules": [
        {"match": {"tier": "focus"}, "form": "card"},
        {"match": {"tier": "background"}, "form": "dot", "opacity": 0.3, "scale": 0.5},
        {"match": {"tier": ["context", "background"]}, "desaturate": 0.6},
    ],
}


def test_tiers_from_a_focus():
    looks = resolve(parse(TIERED).bind(), CHAIN)
    n = looks.nodes
    assert looks.focus == ("a",)
    assert (n["a"].tier, n["a"].distance, n["a"].depth, n["a"].form) == ("focus", 0, 0.0, "card")
    assert (n["b"].tier, n["b"].distance, n["b"].depth) == ("context", 1, 0.5)
    assert (n["c"].tier, n["c"].distance) == ("background", 2)
    assert n["c"].form == "dot" and n["c"].scale == 0.5 and n["c"].depth == 1.0
    # e is reached only over USES_TYPE (not followed); f not at all: background, no distance
    assert (n["e"].tier, n["e"].distance) == ("background", None)
    assert n["b"].desaturate == 0.6 and n["a"].desaturate == 0.0
    assert looks.edges["c1"].opacity == 0.3  # b -> c: as faint as c


def test_parameter_moves_the_focus():
    looks = resolve(parse(TIERED).bind(target="c"), CHAIN)
    assert looks.focus == ("c",) and looks.nodes["d"].tier == "context"
    assert looks.nodes["a"].tier == "background"  # out-edges only: a is upstream


def test_the_focus_may_be_a_name():
    """A focus entry that is no node id names nodes by label (the owner, 2026-12-22): the test
    bed's ``{target}`` is a class name, its node id a codegraph uid."""
    g = Graph()
    g.add_node(Node("Class:freecad:c:@N@App@S@DocumentObject", "Class", "App::DocumentObject"))
    g.add_node(Node("Function:freecad:f1", "Function", "App::DocumentObject::execute"))
    g.add_node(Node("Function:freecad:f2", "Function", "Part::Feature::execute"))
    g.add_edge(
        Edge("k", "CONTAINS", "Class:freecad:c:@N@App@S@DocumentObject", "Function:freecad:f1")
    )
    p = parse({**TIERED, "interest": {**TIERED["interest"], "follow": None, "direction": "both"}})
    looks = resolve(p.bind(target="App::DocumentObject"), g)
    assert looks.focus == ("Class:freecad:c:@N@App@S@DocumentObject",)
    assert looks.nodes["Function:freecad:f1"].tier == "context"
    assert looks.nodes["Function:freecad:f2"].tier == "background"
    assert resolve(p.bind(target="Function:freecad:f2"), g).focus == ("Function:freecad:f2",)
    assert resolve(p.bind(target="No::Such"), g).focus == ()  # no node: no focus, all context


def test_a_name_held_by_several_nodes_focuses_them_all():
    from graphkit_core.perspective import Interest, focus_of

    class Live:  # the live graph's node: the fact inside
        def __init__(self, label):
            self.fact = Node("x", "T", label)

    here = {"1": Live("run"), "2": Live("run"), "3": Live("stop")}
    assert focus_of(Interest(focus=("run", "3")), (), here) == ("1", "2", "3")
    assert focus_of(Interest(focus=("run",)), (), {"1", "2"}) == ()  # ids only: no labels


def test_focus_on_the_selection_and_without_one():
    p = parse({"name": "sel", "interest": {}, "rules": [{"match": {"tier": "focus"}, "scale": 2}]})
    assert p.uses_selection
    looks = resolve(p.bind(), CHAIN, selected=["b"])
    assert looks.nodes["b"].tier == "focus" and looks.nodes["a"].tier == "context"
    assert looks.nodes["d"].tier == "context"  # both directions, within 2 steps
    assert looks.nodes["f"].tier == "background"
    nothing = resolve(p.bind(), CHAIN)  # no focus: nothing pushed back
    assert {lk.tier for lk in nothing.nodes.values()} == {"context"}


def test_distances_walk_both_ways_by_default():
    from graphkit_core.perspective import Interest, distances

    assert distances(CHAIN, Interest(), ["c"]) == {"c": 0, "b": 1, "d": 1, "a": 2, "e": 3}


@pytest.mark.parametrize(
    "data, where",
    [
        ({"name": "x", "rules": [{"match": {"tier": "focus"}, "scale": 1}]}, "needs an"),
        ({"name": "x", "interest": {"near": 1}}, "interest.near: unknown"),
        ({"name": "x", "interest": {"direction": "up"}}, "interest.direction: one of"),
        ({"name": "x", "interest": {"context": -1}}, "interest.context: a whole number"),
        (
            {"name": "x", "interest": {}, "rules": [{"match": {"tier": "near"}, "scale": 1}]},
            "tiers are",
        ),
        ({"name": "x", "rules": [{"scale": 3}]}, "0.25 to 2.0"),
    ],
)
def test_interest_errors(data, where):
    with pytest.raises(PerspectiveError, match=where):
        parse(data)


LENSED = """
name = "lensed"

[[rules]]
match = { lens = "dag-mutators" }
color = "#c33"

[[rules]]
match = { where = { "dag-mutation.directness" = "indirect" } }
form = "card"
fields = ["dag-mutation.directness", "file"]

[[rules]]
match = { lens = ["dag-mutators", "unknown"], where = { "dag-mutation.stale" = true } }
desaturate = 0.6
"""


def test_overlay_values_and_lens_membership_in_rules(graph):
    """D26: a results overlay is seen as properties; rules match lens membership; a highlight
    marks nodes over the rules; the graph's facts are untouched."""
    p = loads(LENSED)
    assert p.lenses == ("dag-mutators", "unknown")
    overlay = {
        "a": {"dag-mutation.directness": "direct", "dag-mutation.stale": True},
        "b": {"dag-mutation.directness": "indirect"},
    }
    looks = resolve(
        p, graph, TYPES, overlay=overlay, lenses={"dag-mutators": {"a", "c"}}, highlight=["b"]
    )
    a, b, c, d = (looks.nodes[k] for k in "abcd")
    assert a.color == "#c33" and c.color == "#c33" and d.color is None
    assert a.desaturate == 0.6 and c.desaturate == 0.0  # c has no overlay: not stale
    assert b.form == "card"
    assert b.lines == ("dag-mutation.directness: indirect", "file: src/Gui/B.cpp")
    assert b.border_color == "#ffb000" and a.border_color is None
    assert "dag-mutation.directness" not in graph.nodes["b"].properties
    # without memberships a lens rule matches nothing
    assert resolve(p, graph, TYPES).nodes["a"].color == "#4a7"  # the type's colour


def test_an_unquoted_overlay_name_is_explained():
    with pytest.raises(PerspectiveError, match='quote its name: "dag-mutation.directness"'):
        loads(
            'name = "x"\n[[rules]]\nmatch = { where = { dag-mutation.directness = "d" } }\n'
            'color = "#fff"\n'
        )


def test_a_selection_from_lenses_round_trips():
    from graphkit_core.perspective.write import dumps, to_dict

    p = loads('name = "x"\n[selection]\nlenses = ["dag-mutators", "hot"]\ncombine = "any"\n')
    assert p.selection.lenses == ("dag-mutators", "hot") and p.selection.combine == "any"
    assert p.selection.query is None and p.bind().selection == p.selection
    assert loads(dumps(to_dict(p))).selection == p.selection
    assert loads('name = "x"\n[selection]\nlenses = "one"\n').selection.combine == "all"
    for bad, msg in (
        ('query = "q"\nlenses = ["a"]', "one of them"),
        ("lenses = []", "a lens's name"),
        ('lenses = ["a"]\ncombine = "both"', "all .in every lens"),
        ('query = "q"\ncombine = "any"', "query: a string"),
        ('query = "q"\nnodes = ["a"]', "one of them"),
        ("nodes = []", "not empty"),
        ('query = "q"\nsource = "demo"', "goes with nodes"),
    ):
        with pytest.raises(PerspectiveError, match=msg):
            loads(f'name = "x"\n[selection]\n{bad}\n')


def test_a_selection_of_nodes_and_the_chosen_rule_set_are_kept(tmp_path):
    from graphkit_core.perspective import PerspectiveStore
    from graphkit_core.perspective.write import to_dict

    p = loads(
        'name = "x"\nchosen = "calls"\n[selection]\nnodes = ["a:1", "b:2", "a:1"]\n'
        'source = "demo"\n[[rule_sets]]\nname = "calls"\ntitle = "Calls"\n'
    )
    assert p.selection.nodes == ("a:1", "b:2") and p.selection.source == "demo"
    assert p.bind().selection == p.selection and p.chosen == "calls"
    store = PerspectiveStore(tmp_path)
    store.save(p)
    kept = store.load("x")
    assert kept.selection == p.selection and kept.chosen == "calls"
    assert "chosen" not in to_dict(p)  # a step of the trail: the choice is a step of its own


def test_looks_repr_is_short(graph):
    assert repr(resolve(None, graph)) == "Looks(perspective=None, 4 nodes, 3 edges)"
