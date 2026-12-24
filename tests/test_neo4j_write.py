"""Neo4j write-back with a fake driver (no database is ever written by the test suite)."""

from pathlib import Path

import pytest

from graphkit_core.sources import Capability, GraphEdit, NotSupported, load_mapping
from graphkit_core.sources.neo4j import WRITE_CYPHER, Neo4jSource, check_value

neo4j = pytest.importorskip("neo4j")
MOVIES = Path(__file__).resolve().parents[1] / "examples" / "mappings" / "movies.toml"


class FakeNode(dict):
    def __init__(self, eid, labels, props):
        super().__init__(props)
        self.element_id, self.labels = eid, frozenset(labels)


class FakeSession:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def run(self, cypher, **params):  # reads: the id lookup in _resolve
        self.db.reads.append(cypher)
        key, value = params["key"], params["value"]
        return [{"n": n} for n in self.db.nodes.values() if n.get(key) == value][:1]

    def execute_write(self, work):
        return work(self)  # the transaction function runs on this "transaction"

    def write(self, cypher, eid, key, value, props):
        self.db.writes.append((cypher, eid, props))
        n = self.db.nodes.get(eid)
        if n is None or n.get(key) != value:
            return []
        n.update(props)
        return [{"n": n}]


class FakeDriver:
    def __init__(self):
        self.nodes = {"4:p1": FakeNode("4:p1", ["Person"], {"name": "Keanu Reeves", "born": 1964})}
        self.reads, self.writes = [], []

    def session(self, **kwargs):
        s = FakeSession(self)
        if "default_access_mode" not in kwargs:  # write session: tx.run is the write
            s.run = lambda cypher, **p: s.write(cypher, **p)
        return s

    def close(self):
        pass


@pytest.fixture
def driver(monkeypatch):
    d = FakeDriver()
    monkeypatch.setattr(neo4j.GraphDatabase, "driver", lambda *a, **k: d)
    return d


def source(writable=True, mapping=None):
    return Neo4jSource(
        "bolt://fake", ("u", "p"), mapping or load_mapping(MOVIES), writable=writable
    )


def test_read_only_unless_opened_writable(driver):
    s = source(writable=False)
    assert Capability.APPLY not in s.describe().capabilities
    assert not s.describe().can_edit("Person", "born")
    with pytest.raises(NotSupported, match="not opened writable"):
        s.apply(GraphEdit("Person:Keanu Reeves", {"born": 1965}))
    assert driver.writes == []


def test_writable_needs_write_rules_in_the_mapping(driver):
    from graphkit_core.sources.presets import CODEGRAPH

    s = source(writable=True, mapping=CODEGRAPH)
    assert not s.writable and Capability.APPLY not in s.describe().capabilities


def test_allowed_property_is_written_in_a_write_transaction(driver):
    s = source()
    assert s.describe().can_edit("Person", "born")
    assert not s.describe().can_edit("Person", "name")  # the key
    s.apply(GraphEdit("Person:Keanu Reeves", {"born": 1965}))
    ((cypher, eid, props),) = driver.writes
    assert cypher == WRITE_CYPHER and eid == "4:p1" and props == {"born": 1965}
    assert driver.nodes["4:p1"]["born"] == 1965


def test_other_properties_are_refused_before_anything_is_sent(driver):
    s = source()
    with pytest.raises(NotSupported, match=r"\['name'\] not writable"):
        s.apply(GraphEdit("Person:Keanu Reeves", {"born": 1965, "name": "Neo"}))
    with pytest.raises(NotSupported, match="not writable"):
        s.apply(GraphEdit("Movie:The Matrix", {"title": "x"}))
    with pytest.raises(TypeError, match="cannot store NoneType"):
        s.apply(GraphEdit("Person:Keanu Reeves", {"born": None}))
    assert driver.writes == [] and driver.reads == []


def test_a_node_changed_meanwhile_is_not_written(driver):
    s = source()
    s.apply(GraphEdit("Person:Keanu Reeves", {"born": 1964}))  # caches the elementId
    driver.nodes["4:p1"]["name"] = "Renamed"
    with pytest.raises(KeyError, match="changed or gone"):
        s.apply(GraphEdit("Person:Keanu Reeves", {"born": 1965}))
    assert driver.nodes["4:p1"]["born"] == 1964


@pytest.mark.parametrize("value", [1, 1.5, "x", True, [1, 2], ["a"], []])
def test_storable_values(value):
    check_value("p", value)


@pytest.mark.parametrize("value", [None, {"a": 1}, [1, "a"], [[1]]])
def test_unstorable_values(value):
    with pytest.raises(TypeError):
        check_value("p", value)


def test_named_queries_get_defaults_then_source_then_explicit(driver, monkeypatch):
    from graphkit_core.sources import GraphQuery
    from graphkit_core.sources.presets import CODEGRAPH

    seen = []
    for defaults, params, expected in [
        (None, {"name": "Part::Feature"}, "freecad"),  # the mapping's default
        ({"project": "openscad"}, {"name": "Node"}, "openscad"),  # the source's
        ({"project": "openscad"}, {"name": "X", "project": "nodegraphqt"}, "nodegraphqt"),
    ]:
        s = Neo4jSource("bolt://fake", ("u", "p"), CODEGRAPH, defaults=defaults)
        monkeypatch.setattr(s, "_run", lambda cypher, **p: seen.append(p) or [])
        monkeypatch.setattr(s, "_edges", lambda *a: ())
        s.query(GraphQuery(named="class", params=params))
        assert seen[-1]["project"] == expected and seen[-1]["limit"] > 0


def test_a_bare_key_resolves_to_its_model_id(driver):
    s = source(writable=False)
    assert s.canonical("Person:Keanu Reeves") == "Person:Keanu Reeves"  # no lookup
    assert driver.reads == []
    assert s.canonical("Keanu Reeves") == "Person:Keanu Reeves"  # a uid-like key, any label
    reads = len(driver.reads)
    assert s.canonical("Keanu Reeves") == "Person:Keanu Reeves" and len(driver.reads) == reads
    with pytest.raises(KeyError, match="not in"):
        s.canonical("Nobody")


def test_known_asks_once_per_type_and_leaves_out_what_is_gone(driver):
    s = source(writable=False)
    ask, reads = s._run, []

    def run(cypher, **p):
        reads.append(p["values"])
        assert "n.`name` IN $values" in cypher  # by name, so an index can be used
        return [{"n": n} for n in driver.nodes.values() if n.get("name") in p["values"]]

    s._run = run
    ids = ["Person:Nobody", "Person:Keanu Reeves", "Person:Someone"]
    assert s.known(ids) == ["Person:Keanu Reeves"]
    assert len(reads) == 1 and len(reads[0]) == 3
    assert s.known(["Person:Keanu Reeves"]) == ["Person:Keanu Reeves"] and len(reads) == 1
    s._derived.add("Person:Computed")
    assert s.known(["Person:Computed"]) == [] and len(reads) == 1
    s._run = ask


def test_a_named_query_can_return_a_derived_graph(driver, monkeypatch):
    from graphkit_core.sources import GraphQuery
    from graphkit_core.sources.mapping_file import mapping_from_dict
    from graphkit_core.sources.neo4j import derived_graph

    nodes = [{"id": "Gui", "type": "Component", "files": 9}, {"id": "Base", "type": "Component"}]
    nodes += [None, {"id": "Gui", "type": "Component"}]  # a null and a repeat are skipped
    edges = [{"source": "Gui", "target": "Base", "type": "DEPENDS_ON", "n": 532}]
    edges += [{"source": "Gui", "target": "Qt", "type": "DEPENDS_ON"}]  # Qt not shown
    shown, links, cut, made = derived_graph(nodes, edges, limit=10)
    assert [(n.id, n.label, dict(n.properties)) for n in shown] == [
        ("Component:Gui", "Gui", {"files": 9}),
        ("Component:Base", "Base", {}),
    ]
    assert [(e.source, e.target, e.type, e.properties["n"]) for e in links] == [
        ("Component:Gui", "Component:Base", "DEPENDS_ON", 532)
    ]
    assert not cut
    shown, links, cut, _ = derived_graph(nodes, edges, limit=1)
    assert len(shown) == 1 and links == [] and cut

    base = {"format": "qt-graphkit/neo4j-mapping/1", "name": "x", "labels": []}
    base["labels"] = [{"label": "A", "key": "k"}]
    q = {"name": "parts", "returns": "graph", "cypher": "RETURN [] AS nodes, [] AS edges"}
    s = Neo4jSource("bolt://fake", ("u", "p"), mapping_from_dict(base | {"queries": [q]}))
    monkeypatch.setattr(s, "_run", lambda cypher, **p: [{"nodes": nodes, "edges": edges}])
    sub = s.query(GraphQuery(named="parts"))
    assert {n.id for n in sub.nodes} == {"Component:Gui", "Component:Base"}
    assert len(sub.edges) == 1
    # a derived node is its own model id, and has nothing stored to expand
    assert s.canonical("Component:Gui") == "Component:Gui"
    with pytest.raises(KeyError, match="computed by a query"):
        s._resolve(["Component:Gui"])


def test_a_derived_graph_query_must_return_nodes_and_edges():
    from graphkit_core.sources.mapping_file import MappingError, mapping_from_dict

    base = {"format": "qt-graphkit/neo4j-mapping/1", "name": "x"}
    base["labels"] = [{"label": "A", "key": "k"}]
    for q, msg in [
        ({"name": "q", "returns": "graph", "cypher": "RETURN n"}, "nodes and edges"),
        ({"name": "q", "returns": "table", "cypher": "RETURN n"}, "returns is one of"),
    ]:
        with pytest.raises(MappingError, match=msg):
            mapping_from_dict(base | {"queries": [q]})


def test_a_derived_graph_can_hold_stored_nodes_and_edges_between_ports():
    from graphkit_core.sources.neo4j import derived_graph

    nodes = [
        {"id": "bundled:coin", "type": "Component"},
        {"id": "u123", "type": "Class", "stored": True, "text": "View3DInventorViewer"},
    ]
    edges = [
        {"source": "u123", "target": "bundled:coin", "type": "USES", "target_port": "Render"},
        {"source": "u123", "target": "bundled:coin", "type": "USES", "target_port": "Camera"},
    ]
    shown, links, _, made = derived_graph(nodes, edges, limit=10)
    assert made == {"Component:bundled:coin"}  # the class is the database's own: expandable
    assert "stored" not in shown[1].properties and shown[1].id == "Class:u123"
    assert [(e.target_port, e.source_port) for e in links] == [("Render", None), ("Camera", None)]
    assert shown[0].computed and shown[0].complete
    assert not shown[1].computed and shown[1].missing is None  # the database knows more of it
    assert len({e.id for e in links}) == 2  # one edge per port
