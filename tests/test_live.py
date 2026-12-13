"""Live nodes: the same distances and tiers as ``resolve`` works out afresh, whatever happens to
the graph and the situation, and nothing asked or reported that a change did not reach."""

from __future__ import annotations

import random

import pytest

from graphkit_core.live import FIRST_RULES, LiveGraph, Rule, RuleError, rule
from graphkit_core.model import Edge, Graph, Node
from graphkit_core.perspective import Interest, Perspective, resolve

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


def check(live: LiveGraph, interest: Interest | None, selected) -> None:
    looks = resolve(Perspective("p", interest=interest), live.graph, selected=selected)
    assert {i: (n.distance, n.tier) for i, n in live.nodes.items()} == {
        i: (look.distance, look.tier) for i, look in looks.nodes.items()
    }
    assert live.situation.focus == set(looks.focus)
    assert {i: n.fact for i, n in live.nodes.items()} == dict(live.graph.nodes)
    for n in live.nodes.values():
        assert ids(n.out | n.into) == {e.id for e in live.graph.edges_of(n.id)}
    for i, e in live.edges.items():
        assert e.fact is live.graph.edges[i]
        assert e.source is live.nodes[e.fact.source] and e.target is live.nodes[e.fact.target]


@pytest.mark.parametrize("seed", range(60))
def test_the_same_answers_as_resolve_whatever_happens(seed):
    r = random.Random(seed)
    g = Graph()
    live = LiveGraph(g)
    interest, selected = Interest(), ()
    live.look_from(interest, selected)
    shadow = {}  # what a listener that only goes by the changes would hold

    def follow(change):
        for n in change.removed:
            shadow.pop(n.id, None)
        for n in change.nodes:
            shadow[n.id] = (n.distance, n.tier)

    live.subscribe(follow)
    made = 0

    def step():
        nonlocal made, interest, selected
        here = list(g.nodes)
        do = r.random()
        if do < 0.25 or len(here) < 4:
            made += 1
            g.add_node(Node(f"n{made % 40}", "T", properties={"v": r.random()}))
        elif do < 0.6:
            made += 1
            a, b = r.choice(here), r.choice(here)  # circles and loops included
            g.add_edge(Edge(f"e{made % 70}", r.choice(TYPES), a, b))
        elif do < 0.7 and g.edges:
            g.remove_edge(r.choice(list(g.edges)))
        elif do < 0.78:
            g.remove_node(r.choice(here))
        elif do < 0.82:
            g.update_node(r.choice(here), v=r.random())
        elif do < 0.94:
            selected = tuple(r.sample([*here, "absent"], r.choice((0, 1, 1, 2))))
            live.look_from(interest, selected)
        else:
            interest = r.choice(
                (
                    None,
                    Interest(),
                    Interest(direction="out", context=1),
                    Interest(direction="in", follow=("CALLS", "USES")),
                    Interest(focus=("n3", "n7"), follow=("CALLS",)),  # listed: here or not yet
                )
            )
            live.look_from(interest, selected)

    for _ in range(150):
        if r.random() < 0.3:
            with g.batch():
                for _ in range(r.randint(2, 6)):
                    step()
        else:
            step()
        check(live, interest, selected)
        assert shadow == {i: (n.distance, n.tier) for i, n in live.nodes.items()}


def test_a_change_reaches_only_what_follows_from_it():
    live = LiveGraph(line(), FIRST_RULES)
    live.look_from(Interest(context=1), ["n0"])
    news = told(live)
    live.look_from(Interest(context=1), ["n0"])
    assert news == []  # the same again: nobody is told
    live.graph.update_node("n2", v=1)
    assert {n.id: w for n, w in news.pop().nodes.items()} == {"n2": {"fact"}}
    live.graph.add_edge(Edge("far", "CALLS", "n4", "n0"))  # n4 is now one step away
    change = news.pop()
    assert ids(change.of("distance")) == {"n3", "n4", "n5"}
    assert ids(change.of("tier")) == {"n4"}  # n3 and n5 are nearer, but background still
    assert news == []


def test_a_circle_cut_off_from_the_focus_does_not_keep_itself_alive():
    g = line(4)
    g.add_edge(Edge("back", "CALLS", "n3", "n1"))
    live = LiveGraph(g)
    live.look_from(Interest(direction="out"), ["n0"])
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
    assert [s.gives for s in live.rules].index("size") == 3
    live.look_from(Interest(context=1), ["n0"])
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
        LiveGraph(g, (Rule("a", none, ("b",)), Rule("b", none, ("a",))))
    with pytest.raises(RuleError, match="no rule gives"):
        LiveGraph(g, (Rule("a", none, ("b",)),))
    with pytest.raises(RuleError, match="more than one"):
        LiveGraph(g, (Rule("a", none), Rule("a", none)))
    with pytest.raises(RuleError, match="cannot give"):
        LiveGraph(g, (Rule("fact", none),))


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
