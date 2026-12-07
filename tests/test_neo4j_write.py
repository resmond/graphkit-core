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
