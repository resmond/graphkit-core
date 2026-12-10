"""The walk tools (qt-graphkit D35, slice 4): a model builds a walk in tandem, by the trail."""

import pytest

from graphkit_core.backstage import (
    Backstage,
    Param,
    TemplateError,
    TemplateStore,
    WalkTemplate,
    bind,
    guideposts,
    template_from,
    tune,
)
from graphkit_core.model import Edge, Graph, Node
from graphkit_core.perspective.trail import Trail
from graphkit_core.schema import parse_walk, probe_graph, run_walk
from graphkit_core.walk_tools import BY, walk_tools


def graph():
    g = Graph()
    for f in ("f1", "f2"):
        g.add_node(Node(f, "File", f))
    for n in ("main", "a", "b", "c"):
        g.add_node(Node(n, "Function", n, {"name": n}))
    for i, (s, t) in enumerate([("main", "a"), ("main", "b"), ("a", "c")]):
        g.add_edge(Edge(f"call{i}", "CALLS", s, t))
    for n, f in (("main", "f1"), ("a", "f2"), ("b", "f2"), ("c", "f1")):
        g.add_edge(Edge(f"decl:{n}", "DECLARED_IN", n, f))
    return g


CALLEES = WalkTemplate(
    "Callees of a function",
    {
        "focus": {"label": "Function", "where": {"name": "$name"}},
        "steps": [{"relationship": "CALLS", "direction": "out"}],
    },
    "what a function calls",
    {"name": Param("its name", "main")},
)


class FakeView:
    """The view the tools act on: a backstage state, a trail, results by run_walk."""

    def __init__(self, tmp_path):
        self.g = graph()
        self.schema = probe_graph(self.g)
        self.walk = None
        self.rings = {}
        self.trail = Trail()
        self.walk_templates = TemplateStore(tmp_path / "mine", [tmp_path / "shipped"])
        self.open_card = None
        self.selected = []
        self.selected_edges = []

    def why(self, _node_id):
        return None

    def edge_why(self, _edge_ids):
        return None

    @property
    def backstage(self):
        return Backstage(walk=self.walk, schema=self.schema)

    @property
    def ring_counts(self):
        out = []
        for r in self.rings.values():
            out += [0] * (r + 1 - len(out))
            out[r] += 1
        return out

    def tune(self, path, value, by=""):
        new, t = tune(self.backstage, path, value)
        self.walk = new.walk
        self.rings = run_walk(self.g, parse_walk(self.walk))[0] if self.walk else {}
        self.trail.record("tune", {"path": path, "after": t.after}, by=by)
        return t

    def trace(self, node_id):
        from graphkit_core.backstage import trace

        return trace(self.backstage, self.g, self.rings, node_id)


def tools(view):
    return {t.name: t.handler for t in walk_tools(view)}


def test_templates_bind_save_and_read_back(tmp_path):
    walk = bind(CALLEES, {"name": "a"})
    assert walk["focus"]["where"] == {"name": "a"}
    with pytest.raises(TemplateError, match="not a parameter"):
        bind(CALLEES, {"nom": "a"})
    store = TemplateStore(tmp_path / "mine", [tmp_path / "shipped"])
    (tmp_path / "shipped").mkdir()
    store.save(CALLEES)
    t = store.load("Callees of a function")
    assert t.params["name"].default == "main" and bind(t)["focus"]["where"] == {"name": "main"}
    made = template_from({**walk, "skip": ["x"]}, "From a")
    assert made.walk["focus"]["where"] == {"name": "$name"} and "skip" not in made.walk
    assert made.params["name"].default == "a"
    schema = probe_graph(graph())
    odd = WalkTemplate("Odd", {"focus": {"label": "Nope"}, "steps": []})
    store.save(odd)
    assert [x.name for x in store.fitting(schema)] == ["Callees of a function"]


def test_the_query_card_offers_the_templates_that_fit(tmp_path):
    schema = probe_graph(graph())
    state = Backstage(schema=schema, templates=(CALLEES,))
    posts = {p.label: p for p in guideposts(state, "stage:query")}
    start = posts["Template: Callees of a function"]
    state, _ = tune(state, start.path, start.value)
    assert state.walk["steps"][0]["relationship"] == "CALLS"


def test_a_model_and_the_person_build_one_walk_in_one_trail(tmp_path):
    view = FakeView(tmp_path)
    view.walk_templates.save(CALLEES)
    t = tools(view)
    assert t["describe_schema"]()["labels"][0] == {"label": "Function", "count": 4}
    steps = t["describe_schema"]("Function")["steps"]
    calls = next(x for x in steps if (x["relationship"], x["direction"]) == ("CALLS", "out"))
    assert calls["reaches"] == {"Function": 3} and calls["class"] == "few"
    assert [x["name"] for x in t["walk_templates"]()] == ["Callees of a function"]
    out = t["use_walk_template"]("Callees of a function", {"name": "main"})
    assert out["ring_counts"] == [1, 2]
    view.tune("walk.steps", [*view.walk["steps"], {"relationship": "CALLS"}])  # the person
    out = t["change_walk"]("walk.steps[1].cap", 1)  # the model again, with "walk." kept
    assert out["ring_counts"] == [1, 2, 1]
    assert [d.get("by", "") for d in out["trail"]] == [BY, "", BY]
    assert len(t["describe_walk"](1)["trail"]) == 1 and t["describe_walk"](0)["trail"] == []
    stops = t["trace_node"]("c")["stops"]
    assert [s["node"] for s in stops] == ["main", "a", "c"] and stops[2]["via"] == "CALLS →"
    t["save_walk_template"]("Two hops")
    assert "two-hops" in view.walk_templates.names()
    assert t["set_walk"]()["walk"] is None  # ended


def test_a_model_sees_the_card_the_person_has_open(tmp_path):
    view = FakeView(tmp_path)
    t = tools(view)
    assert t["describe_open_card"]()["card"] is None
    view.tune("walk", {"focus": {"label": "Function", "where": {"name": "main"}}})
    view.tune("walk.steps", [{"relationship": "CALLS", "direction": "out"}])
    view.open_card = "walk:step:0"
    card = t["describe_open_card"]()
    assert card["card"] == "walk:step:0" and "CALLS" in card["title"]
    values = {v["path"]: v for v in card["values"]}
    assert values["walk.steps[0].direction"]["choices"] == ["out", "in", "both"]
    assert any(g.get("path") == "walk.steps[0].direction" for g in card["guideposts"])


def test_who_made_a_step_from_the_link_initiator():
    from graphkit_core.perspective.trail import AGENT, PERSON, by_initiator

    assert by_initiator("user") == PERSON and by_initiator(None) == PERSON
    assert by_initiator("host-agent") == by_initiator("agent") == AGENT
    assert by_initiator("someone else") == AGENT  # unknown: the cautious mark
