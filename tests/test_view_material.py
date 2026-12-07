"""A graph view kept as a material: tables, the steps that showed it, origin and anchors."""

from types import SimpleNamespace

import pytest

from graphkit_core.model import Edge, Graph, Node
from graphkit_core.perspective.trail import Trail
from graphkit_core.tools import DirectTools
from graphkit_core.view_material import ANCHOR_LIMIT, keep_view_tool, view_material
from graphkit_core.work_items import WorkItemStore
from graphkit_core.work_items.materials import Materials

REV = "weekly-2026.12.02-17-g6019e3cd64"


class View:
    def __init__(self, graph, selected=()):
        self.graph, self.selected, self.trail = graph, list(selected), Trail()

    def describe_source(self):
        return SimpleNamespace(name="codegraph", queries=())


def graph(n=2):
    g = Graph()
    for i in range(n):
        g.add_node(Node(f"f{i}", "PyFunc", f"fn|{i}", {"project": "freecad"}))
    g.add_edge(Edge("e", "CALLS", "f0", "f1"))
    return g


def rev(node):
    return REV if node.properties.get("project") == "freecad" else None


def test_the_view_as_markdown_with_its_query_origin_and_anchors():
    v = View(graph(), selected=["f1"])
    v.trail.record("select", {"node_ids": ["f1"]}, ["f1"], None)  # not a shaping step
    v.trail.record("query", {"name": "callers_of", "params": {"name": "fuse"}}, [], None)
    vm = view_material(v, rev)
    assert vm.title == "codegraph: query callers_of(name='fuse')"
    assert vm.origin == {
        "note": "graph view of codegraph",
        "command": "query callers_of(name='fuse')",
        "commit": "6019e3cd64",
    }
    assert vm.anchors == [{"node": "f1", "source": "codegraph", "revision": REV}]  # selection
    md = vm.markdown
    assert md.startswith("# codegraph: 2 nodes, 1 edges\n")
    assert f"- Read at: {REV}" in md and "- Selected: `f1`" in md
    assert "| PyFunc | fn\\|0 | `f0` |" in md  # pipes escaped
    assert "| fn\\|0 | CALLS | fn\\|1 |" in md
    assert "select" not in md.split("## Nodes")[0].split("Shown by")[-1]


def test_without_selection_every_node_up_to_the_limit_is_an_anchor():
    vm = view_material(View(graph(ANCHOR_LIMIT + 5)))
    assert len(vm.anchors) == ANCHOR_LIMIT and "revision" not in vm.anchors[0]
    assert "commit" not in vm.origin and vm.title == f"codegraph: {ANCHOR_LIMIT + 5} nodes"
    with pytest.raises(ValueError, match="no nodes"):
        view_material(View(Graph()))


def test_keep_view_adds_a_private_material(tmp_path):
    store = WorkItemStore(tmp_path / ".work-items")
    item = store.create("CSG import", author="Ada").item_id
    mats = Materials(store.root)
    v = View(graph())
    v.trail.record("show", {"seeds": ["f0"], "replace": True}, [], None)
    specs = keep_view_tool(lambda: view_material(v, rev), lambda: mats, lambda: "Ada")
    assert specs[0].needs_approval and specs[0].side_effect == "write"
    out = DirectTools(specs).call("keep_view", {"id": item, "summary": "Who calls f1."})
    assert not out.is_error, out.content
    (m,) = mats.list(item)
    assert not m.shared and m.meta["type"] == "excerpt" and m.meta["tags"] == ["graph-view"]
    assert m.meta["origin"]["command"] == "show(seeds=['f0'], replace=True)"
    assert m.meta["anchors"][0] == {"node": "f0", "source": "codegraph", "revision": REV}
    assert "## Edges" in m.text() and m.meta["author"] == "Ada"
