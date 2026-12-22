"""Read-only checks of ``Neo4jSource`` against a live codegraph database (opt-in).

    QT_GRAPHKIT_NEO4J_URI=bolt://host:7687 \\
    QT_GRAPHKIT_NEO4J_AUTH_COMMAND='ssh host grep ^NEO4J_AUTH /opt/codegraph/.env' pytest -m live

The command prints ``user/password`` (optionally as ``NEO4J_AUTH=user/password``).
"""

from __future__ import annotations

import os
import shlex
import subprocess

import pytest

from graphkit_core.sources import Explorer, GraphQuery, NotSupported
from graphkit_core.sources.presets.codegraph import CODEGRAPH

URI = os.environ.get("QT_GRAPHKIT_NEO4J_URI")
pytestmark = [pytest.mark.live, pytest.mark.skipif(not URI, reason="QT_GRAPHKIT_NEO4J_URI unset")]

CLASS = "PartDesign::FeatureExtrude"


def auth() -> tuple[str, str]:
    cmd = shlex.split(os.environ["QT_GRAPHKIT_NEO4J_AUTH_COMMAND"])
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()
    user, _, pw = out.rpartition("=")[2].strip().strip("\"'").partition("/")
    return user, pw


@pytest.fixture(scope="module")
def source():
    from graphkit_core.sources import Neo4jSource

    s = Neo4jSource(URI, auth, CODEGRAPH)
    yield s
    s.close()


def test_class_callers_returns_class_methods_and_edges(source):
    sub = source.query(GraphQuery(named="class_callers", params={"name": CLASS}))
    types = {n.type for n in sub.nodes}
    assert {"Class", "Function"} <= types
    assert {e.type for e in sub.edges} >= {"CONTAINS", "CALLS"}
    ids = {n.id for n in sub.nodes}
    assert all(e.source in ids and e.target in ids for e in sub.edges)
    assert not any(n.type.startswith("Kg") for n in sub.nodes)


def test_expand_pages_through_neighbours_without_repeats(source):
    ex = Explorer(source, limit=5)
    ex.load(named="class", params={"name": CLASS})
    (cls,) = ex.graph.nodes
    first = ex.expand(cls, limit=5)
    assert len(first.added) == 5 and first.truncated and first.remaining > 5
    second = ex.expand(cls, limit=5)
    assert second.added and not set(second.added) & set(first.added)
    assert second.remaining == first.remaining - 5


def test_ids_resolve_after_a_fresh_source(source):
    """A model id from one session resolves in another (no cached elementId)."""
    from graphkit_core.sources import Neo4jSource

    sub = source.query(GraphQuery(named="class", params={"name": CLASS}))
    other = Neo4jSource(URI, auth, CODEGRAPH)
    try:
        again = other.query(
            GraphQuery(seeds=(sub.nodes[0].id,), limit=1, edge_types=frozenset({"CONTAINS"}))
        )
        assert again.nodes[0].id == sub.nodes[0].id
    finally:
        other.close()


def test_read_only(source):
    with pytest.raises(NotSupported):
        source.apply(None)


def test_nodes_in_a_file_and_the_innermost_at_a_line(source):
    """locate.at's two halves on the live graph: the source's candidates, the core's rule."""
    from graphkit_core.locate import innermost

    file = "src/Mod/PartDesign/App/FeaturePad.cpp"
    nodes = source.nodes_in_file(file)
    assert any(n.type == "File" for n in nodes) and any(n.type == "Function" for n in nodes)
    (execute,) = [n for n in nodes if n.label == "PartDesign::Pad::execute"]
    line = execute.properties["line"]
    assert innermost(nodes, source.text_fields, file, line) == [execute]
    assert [n.type for n in innermost(nodes, source.text_fields, file, 1)] == ["File"]
    assert source.node(execute.id).properties["file"] == file
    assert source.node("Function:freecad:no such function") is None
