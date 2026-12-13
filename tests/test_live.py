"""Live nodes: the same looks as ``resolve`` works out afresh, whatever happens to
the graph and the situation, and nothing asked or reported that a change did not reach."""

from __future__ import annotations

import random

import pytest

from graphkit_core.live import FIRST_RULES, EdgeRule, LiveGraph, RuleError, rule
from graphkit_core.live import Rule as LiveRule
from graphkit_core.model import Edge, EdgeType, Graph, Node, NodeType, TypeRegistry
from graphkit_core.perspective import Interest, Perspective, Rule, resolve
from graphkit_core.perspective.palette import Palette, Swatch, use_palette

TYPES = ("CALLS", "CONTAINS", "USES")


def line(n: int = 6) -> Graph:
    """n0 -> n1 -> ... calls."""
    g = Graph()
    for i in range(n):
        g.add_node(Node(f"n{i}", "Function"))
    for i in range(n - 1):
        g.add_edge(Edge(f"e{i}", "CALLS", f"n{i}", f"n{i + 1}"))
    return g


def told(live: LiveGraph) -> list:
    out = []
    live.subscribe(out.append)
    return out


def ids(nodes) -> set[str]:
    return {n.id for n in nodes}


TYPED = TypeRegistry(
    [NodeType("A", style={"color": "#3a6ea5"}), NodeType("B")],
    [EdgeType("CALLS", style={"color": "#cc8844"}), EdgeType("USES", style={"style": "dashed"})],
)
FULL = (
    Rule("node", {"type": "A"}, {"form": "card", "color": "azure"}),
    Rule("node", {"where": {"v": {"gt": 0.6}}}, {"opacity": 0.5, "border_color": "#123"}),
    Rule("node", {"tier": "background"}, {"opacity": 0.3, "form": "dot"}),
    Rule("node", {"selected": True}, {"emphasis": "bold"}),
    Rule("node", {"lens": ["one", "two"]}, {"text_color": "signal"}),
    Rule("edge", {"edge": "USES"}, {"style": "dotted", "opacity": 0.4}),
)
INTERESTS = (
    None,
    Interest(),
    Interest(direction="out", context=1),
    Interest(direction="in", follow=("CALLS", "USES")),
    Interest(focus=("n3", "n7"), follow=("CALLS",)),  # listed: here or not yet
)


def seen(interest: Interest | None = None, rules=()) -> Perspective:
    return Perspective("p", interest=interest, rules=rules)


def check(live: LiveGraph, args: dict) -> None:
    looks = resolve(graph=live.graph, **args)
    assert live.looks() == looks
    for n in live.nodes.values():
        assert (n.distance, n.tier) == (looks.nodes[n.id].distance, looks.nodes[n.id].tier)
        assert n.fact is live.graph.nodes[n.id]
        assert ids(n.out | n.into) == {e.id for e in live.graph.edges_of(n.id)}
    assert live.nodes.keys() == live.graph.nodes.keys()
    for i, e in live.edges.items():
        assert e.fact is live.graph.edges[i]
        assert e.source is live.nodes[e.fact.source] and e.target is live.nodes[e.fact.target]


@pytest.mark.parametrize("seed", range(60))
def test_the_same_answers_as_resolve_whatever_happens(seed):
    r = random.Random(seed)
    g = Graph()
    live = LiveGraph(g)
    args = {"perspective": seen(Interest(), FULL), "types": TYPED, "selected": ()}
    other = Palette([Swatch("azure", "#010203"), Swatch("signal", "#040506")])
    live.look_from(**args)
    shadow, lines = {}, {}  # what a listener that only goes by the changes would hold

    def follow(change):
        for n in change.removed:
            shadow.pop(n.id, None)
        for n in change.of("look"):
            shadow[n.id] = n.look
        for e in change.edges_of("look"):
            lines[e.id] = e.look

    live.subscribe(follow)
    made = 0

    def look() -> None:
        here = [*g.nodes, "absent"]

        def some(most=3):
            return tuple(r.sample(here, min(len(here), r.randint(0, most))))

        what = r.choice(("selected", "selected", "highlight", "overlay", "lenses", "p", "colours"))
        if what == "p":
            rules = r.choice((FULL, FULL[:2], ()))
            args["perspective"] = r.choice((None, *(seen(i, rules) for i in INTERESTS)))
        elif what == "overlay":
            args["overlay"] = {i: {"v": r.random()} for i in some()}
        elif what == "lenses":
            args["lenses"] = {n: set(some()) for n in r.sample(("one", "two", "three"), 2)}
        elif what == "colours":
            use_palette(r.choice((None, other)))
        else:
            args[what] = some()
        live.look_from(**args)

    def step() -> None:
        nonlocal made
        here = list(g.nodes)
        do = r.random()
        if do < 0.25 or len(here) < 4:
            made += 1
            g.add_node(Node(f"n{made % 40}", r.choice("AB"), properties={"v": r.random()}))
        elif do < 0.55:
            made += 1
            a, b = r.choice(here), r.choice(here)  # circles and loops included
            g.add_edge(Edge(f"e{made % 70}", r.choice(TYPES), a, b))
        elif do < 0.65 and g.edges:
            g.remove_edge(r.choice(list(g.edges)))
        elif do < 0.73:
            g.remove_node(r.choice(here))
        elif do < 0.78:
            g.update_node(r.choice(here), v=r.random())
        else:
            look()

    try:
        for _ in range(150):
            if r.random() < 0.3:
                with g.batch():
                    for _ in range(r.randint(2, 6)):
                        step()
            else:
                step()
            live.look_from(**args)  # (a palette changes without telling)
            check(live, args)
            assert shadow == {i: n.look for i, n in live.nodes.items()}
            assert {i: lines[i] for i in live.edges} == {i: e.look for i, e in live.edges.items()}
    finally:
        use_palette(None)


def test_a_change_reaches_only_what_follows_from_it():
    live = LiveGraph(line(), FIRST_RULES)
    live.look_from(seen(Interest(context=1)), ["n0"])
    news = told(live)
    live.look_from(seen(Interest(context=1)), ["n0"])
    assert news == []  # the same again: nobody is told
    live.graph.update_node("n2", v=1)
    change = news.pop()  # its look came out the same
    assert {n.id: w for n, w in change.nodes.items()} == {"n2": {"fact"}} and not change.edges
    live.graph.add_edge(Edge("far", "CALLS", "n4", "n0"))  # n4 is now one step away
    change = news.pop()
    assert ids(change.of("distance")) == {"n3", "n4", "n5"}
    assert ids(change.of("tier")) == {"n4"}  # n3 and n5 are nearer, but background still
    assert news == []


def test_an_edge_follows_the_looks_of_its_ends():
    faint = (Rule("node", {"tier": "background"}, {"opacity": 0.2}),)
    live = LiveGraph(line())
    live.look_from(seen(Interest(context=1), faint), ["n0"])
    assert [live.edges[f"e{i}"].look.opacity for i in range(4)] == [1.0, 0.2, 0.2, 0.2]
    news = told(live)
    live.look_from(seen(Interest(context=1), faint), ["n1"])
    assert {e.id for e in news.pop().edges_of("look")} == {"e1"}


def test_a_circle_cut_off_from_the_focus_does_not_keep_itself_alive():
    g = line(4)
    g.add_edge(Edge("back", "CALLS", "n3", "n1"))
    live = LiveGraph(g)
    live.look_from(seen(Interest(direction="out")), ["n0"])
    g.remove_edge("e0")
    assert [live.nodes[f"n{i}"].distance for i in range(4)] == [0, None, None, None]


def test_another_rule_joins_the_chain_wherever_it_is_listed():
    asked = []

    @rule(gives="size", needs=("tier", "weight"))
    def size(node, situation):
        asked.append(node.id)
        return {"focus": 3, "context": 2}.get(node.tier, 1) * node.weight

    @rule(gives="weight")
    def weight(node, situation):
        return node.fact.properties.get("w", 1)

    live = LiveGraph(line(), (size, *FIRST_RULES, weight))
    order = [s.gives for s in live.rules]
    assert order.index("size") > max(order.index("tier"), order.index("weight"))
    live.look_from(seen(Interest(context=1)), ["n0"])
    assert [live.nodes[f"n{i}"].size for i in range(4)] == [3, 2, 1, 1]
    asked.clear()
    live.graph.update_node("n1", w=5)
    assert asked == ["n1"] and live.nodes["n1"].size == 10
    asked.clear()
    live.graph.update_node("n1", other=5)
    assert asked == []  # its weight came out the same: it stops there


def test_rules_that_cannot_form_a_chain_are_refused():
    def none(node, situation):
        return None

    g = Graph()
    with pytest.raises(RuleError, match="need each other"):
        LiveGraph(g, (LiveRule("a", none, ("b",)), LiveRule("b", none, ("a",))))
    with pytest.raises(RuleError, match="no rule gives"):
        LiveGraph(g, (LiveRule("a", none, ("b",)),))
    with pytest.raises(RuleError, match="no rule gives"):
        LiveGraph(g, (EdgeRule("a", none, ends=("b",)),))
    with pytest.raises(RuleError, match="more than one"):
        LiveGraph(g, (LiveRule("a", none), LiveRule("a", none)))
    with pytest.raises(RuleError, match="cannot give"):
        LiveGraph(g, (LiveRule("fact", none),))


def test_after_a_rule_failed_every_node_is_asked_again():
    broken = [True]

    @rule(gives="half")
    def half(node, situation):
        if node.id == "n3" and broken[0]:
            raise ValueError("no")
        return node.id

    g = line()
    with pytest.raises(ValueError):
        LiveGraph(g, (half,))
    broken[0] = False
    live = LiveGraph(g, (half,))
    broken[0] = True
    with pytest.raises(ValueError):
        g.update_node("n3", v=1)
    broken[0] = False
    g.update_node("n0", v=1)
    assert all(n.half == n.id for n in live.nodes.values())


def test_a_closed_one_no_longer_follows():
    g = line()
    live = LiveGraph(g)
    live.close()
    g.remove_node("n0")
    assert "n0" in live.nodes
