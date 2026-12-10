"""The schema graph and probes (qt-graphkit D35)."""

import pytest

from graphkit_core.model import Edge, Graph, Node
from graphkit_core.schema import (
    FEW_MAX,
    MANY_MAX,
    FanOut,
    Schema,
    SchemaStore,
    classify,
    probe_cypher,
    probe_graph,
    property_kind,
    quote,
)
from graphkit_core.sources import InMemorySource


def test_cardinality_classes_from_the_least_and_greatest_fan_out():
    assert classify(0, 0) == "none"
    assert classify(1, 1) == "one"
    assert classify(0, 1) == "optional"
    assert classify(0, 2) == classify(1, FEW_MAX) == "few"
    assert classify(0, FEW_MAX + 1) == classify(3, MANY_MAX) == "many"
    assert classify(0, MANY_MAX + 1) == "huge"


def test_fan_out_summarises_each_nodes_count():
    f = FanOut.of([0, 1, 1, 2, 3, 3, 4, 5, 6, 2000])
    assert (f.nodes, f.edges, f.min, f.max) == (10, 2025, 0, 2000)
    assert f.median == 3 and f.p95 == 2000
    assert f.worst == "huge"
    g = FanOut.of([1] * 99 + [40])
    assert g.typical == "one" and g.worst == "many"  # most have one; the busiest, many
    assert FanOut.of([]) == FanOut() and FanOut().typical == "none"
    rare = FanOut.of([0] * 99 + [2242])  # most have none; one has thousands
    assert (rare.typical, rare.worst) == ("optional", "huge")


def test_properties_are_classed_by_their_distinct_values():
    assert property_kind(500, 1) == "constant"
    assert property_kind(500, 6) == "categorical"
    assert property_kind(500, 500) == "identifier"
    assert property_kind(500, 120) == "varied"
    assert property_kind(3, 3) == "categorical"  # few nodes: their values are still few


@pytest.fixture
def graph() -> Graph:
    g = Graph()
    for f in ("f1", "f2"):
        g.add_node(Node(f, "File", f, {"lang": "cpp"}))
    g.add_node(Node("gui", "Component", "Gui", {"kind": "lib"}))
    g.add_node(Node("app", "Component", "App", {"kind": "lib"}))
    for i in range(5):
        g.add_node(Node(f"u{i}", "Used", f"used {i}", {"name": f"u{i}", "kind": "fn"}))
        if i < 4:  # every Used but one is defined in a file
            g.add_edge(Edge(f"d{i}", "DEFINED_IN", f"u{i}", "f1" if i % 2 else "f2"))
    for i in range(3):
        g.add_edge(Edge(f"g{i}", "USES", "gui", f"u{i}"))
    g.add_edge(Edge("a0", "USES", "app", "u3"))
    return g


def test_an_in_memory_graph_is_probed(graph):
    s = probe_graph(graph, "demo")
    assert [(x.label, x.count) for x in s.labels] == [("Component", 2), ("File", 2), ("Used", 5)]
    used = s.label("Used")
    assert used.prop("name").kind == "categorical"  # five values: still few
    assert used.prop("kind").kind == "constant"
    uses = s.step("Component", "USES", "out")
    assert (uses.fan_out.min, uses.fan_out.max, uses.typical) == (1, 3, "few")
    assert dict(uses.targets) == {"Used": 4}
    defined = s.step("Used", "DEFINED_IN", "out")
    assert defined.typical == "optional"  # one Used has no file
    assert s.step("Used", "USES", "in").typical == "optional"  # u4 is used by none
    assert s.step("File", "DEFINED_IN", "in").fan_out.max == 2
    assert [x.relationship for x in s.steps_from("Used")] == ["DEFINED_IN", "USES"]
    assert InMemorySource(graph, name="demo").probe().steps == s.steps


def test_the_schema_is_drawn_as_a_graph(graph):
    g = probe_graph(graph).to_graph()
    assert set(g.nodes) == {"label:Component", "label:File", "label:Used"}
    assert g.node("label:Used").properties["count"] == 5
    e = g.edges["step:Component:USES:Used"]
    assert (e.source, e.target, e.type) == ("label:Component", "label:Used", "USES")
    assert e.properties["edges"] == 4
    assert (e.properties["out"], e.properties["in"]) == ("few", "optional")


def test_a_probed_schema_is_cached_for_its_revision(graph, tmp_path):
    store = SchemaStore(tmp_path)
    s = probe_graph(graph, "codegraph", revision="abc123")
    path = store.save(s)
    assert path.name == "codegraph.schema.json"
    back = store.load("codegraph", revision="abc123")
    assert back == s
    assert store.load("codegraph", revision="def456") is None  # probed at another revision
    assert store.load("other") is None
    path.write_text("{not json")
    assert store.load("codegraph") is None


class FakeNeo4j:
    """Answers probe_cypher's statements for a tiny database, recording them."""

    def __init__(self):
        self.statements: list[tuple[str, dict]] = []

    def __call__(self, cypher: str, **params):
        self.statements.append((cypher, params))
        if "db.labels" in cypher:
            return [{"label": x} for x in ("Function", "File", "Run", "Symbol")]
        if "count(n) AS c" in cypher:
            label = cypher.split("`")[1]
            return [{"c": {"Function": 50, "File": 4, "Run": 0, "Symbol": 90}[label]}]
        if "UNWIND keys(n)" in cypher:
            return [{"name": "uid", "present": 50, "distinct": 50}]
        if "type(r) AS rel" in cypher:
            if "(n:`Function`)-[r]->" in cypher:
                return [{"rel": "DEFINED_IN", "to": ["File"], "c": 50}]
            if "(n:`File`)<-[r]-" in cypher:
                # a node with several labels: the most specific (fewest nodes) is taken
                return [{"rel": "DEFINED_IN", "to": ["Symbol", "Function", "Excluded"], "c": 50}]
            return []
        if "COUNT {" in cypher:
            if "(n:`Function`)" in cypher:
                return [{"nodes": 50, "edges": 50, "min": 1, "median": 1, "p95": 1, "max": 1}]
            return [{"nodes": 4, "edges": 50, "min": 2, "median": 12, "p95": 20, "max": 20}]
        raise AssertionError(cypher)


def test_a_neo4j_database_is_probed_through_cypher():
    run = FakeNeo4j()
    s = probe_cypher(run, "codegraph", project="freecad", exclude={"Excluded"}, sample=1000)
    assert [x.label for x in s.labels] == ["File", "Function", "Symbol"]  # Run has none here
    assert s.project == "freecad"
    assert s.step("Function", "DEFINED_IN", "out").typical == "one"
    back = s.step("File", "DEFINED_IN", "in")
    assert back.typical == "many" and dict(back.targets) == {"Function": 50}
    assert s.label("Function").prop("uid").kind == "identifier"
    assert all(p.get("project") == "freecad" for c, p in run.statements if "$project" in c)
    assert all("$project" in c for c, _ in run.statements if "MATCH (n:" in c)


def test_names_are_quoted_for_cypher():
    assert quote("Func`tion") == "`Func``tion`"
    assert Schema.from_dict(Schema("x").to_dict()) == Schema("x")
    with pytest.raises(ValueError):
        Schema.from_dict({"format": 0})
