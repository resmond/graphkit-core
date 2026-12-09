"""Mapping files: the format, its errors, and the shipped codegraph preset."""

from pathlib import Path

import pytest

from graphkit_core.sources import MappingError, load_mapping
from graphkit_core.sources.mapping_file import FORMAT, mapping_from_dict
from graphkit_core.sources.presets import CODEGRAPH, PRESETS

MOVIES = Path(__file__).resolve().parents[1] / "examples" / "mappings" / "movies.toml"


def base(**extra):
    d = {
        "format": FORMAT,
        "name": "t",
        "labels": [{"label": "Person", "key": "name"}],
        "queries": [
            {"name": "p", "params": ["name"], "cypher": "MATCH (n:Person {name: $name}) RETURN n"}
        ],
    }
    d.update(extra)
    return d


def test_example_file():
    m = load_mapping(MOVIES)
    assert [x.type for x in m.labels] == ["Person", "Movie"]
    assert m.labels[0].text == "name"  # text defaults to the key
    assert [e.name for e in m.edge_types] == ["ACTED_IN", "DIRECTED", "REVIEWED"]
    assert m.edge_types[0].title == "acted in"
    assert m.queries[0].spec.params == ("name",)
    assert m.write == {"Movie": frozenset({"tagline"}), "Person": frozenset({"born"})}
    assert m.editable() == {"Movie": frozenset({"tagline"}), "Person": frozenset({"born"})}


def test_relationships_map_to_edge_types():
    m = mapping_from_dict(base(relationships=[{"relationship": "ACTED_IN", "type": "ActedIn"}]))
    assert m.edge_type_of("ACTED_IN") == "ActedIn" and m.edge_type_of("OTHER") == "OTHER"
    assert m.relationships_of(["ActedIn", "OTHER"]) == ["ACTED_IN", "OTHER"]


@pytest.mark.parametrize(
    "change,message",
    [
        ({"colour": "red"}, "unknown keys \\['colour'\\]"),
        ({"format": "other/1"}, "format 'other/1'"),
        ({"labels": [{"label": "Person"}]}, "labels\\[0\\]: missing \\['key'\\]"),
        ({"labels": [{"label": "A", "key": "k"}, {"label": "A", "key": "k"}]}, "mapped twice"),
        (
            {"queries": [{"name": "q", "params": ["x"], "cypher": "MATCH (n) RETURN n"}]},
            "'x' is not used",
        ),
        ({"queries": [{"name": "q", "cypher": "MATCH (m) RETURN m"}]}, "column n"),
        (
            {"queries": [{"name": "q", "params": ["limit"], "cypher": "RETURN $limit AS n"}]},
            "bad parameter name",
        ),
        ({"write": {"Person": ["name"]}}, "Person.name is the key"),
        ({"write": {"Movie": ["title"]}}, "unmapped label 'Movie'"),
        ({"write": {"Person": "born"}}, "write: expected"),
        ({"exclude_labels": "KgDoc"}, "expected a list of strings"),
    ],
)
def test_errors_say_where(change, message):
    with pytest.raises(MappingError, match=message):
        mapping_from_dict(base(**change))


def test_bad_toml_names_the_file(tmp_path):
    p = tmp_path / "bad.toml"
    p.write_text("name = \n")
    with pytest.raises(MappingError, match="bad.toml"):
        load_mapping(p)


def test_codegraph_preset_is_a_read_only_mapping_file():
    assert PRESETS["codegraph"] is CODEGRAPH
    assert not CODEGRAPH.write and "KgDoc" in CODEGRAPH.exclude_labels
    assert len(CODEGRAPH.labels) == 22 and len(CODEGRAPH.queries) == 11


def test_query_defaults(tmp_path):
    # D16: parameters every named query gets unless given (codegraph: project = "freecad")
    from graphkit_core.sources.presets import CODEGRAPH

    assert CODEGRAPH.defaults == {"project": "freecad"}
    assert {m.key for m in CODEGRAPH.labels if m.label in ("Function", "File", "PyModule")} == {
        "uid"
    }
    base = {"format": FORMAT, "name": "x", "labels": [{"label": "A", "key": "k"}]}
    assert mapping_from_dict(base | {"defaults": {"n": 3, "on": True}}).defaults == {
        "n": 3,
        "on": True,
    }
    for bad in ({"limit": 1}, {"x": [1]}, {"bad name": "a"}):
        with pytest.raises(MappingError, match="defaults"):
            mapping_from_dict(base | {"defaults": bad})
