"""Perspectives (D25, step 4): writing back, the store, the trail, and the view's tools."""

import json
import tomllib
from types import SimpleNamespace

import pytest

from graphkit_core.graph_tools import (
    edited,
    graph_tools,
    perspective_file_tools,
    perspective_tools,
)
from graphkit_core.model import Edge, Graph, Node
from graphkit_core.perspective import (
    Camera,
    PerspectiveError,
    PerspectiveStore,
    Trail,
    dumps,
    load,
    parse,
    resolve,
    to_dict,
)
from graphkit_core.tools import DirectTools

FULL = {
    "name": "type-use-and-calls",
    "description": "A class's methods and callers",
    "tags": ["test-bed"],
    "params": {"target": "a", "limit": 150},
    "selection": {"query": "class_callers", "args": {"name": "{target}", "limit": "{limit}"}},
    "interest": {"focus": "selection", "follow": ["CALLS"], "context": 1},
    "arrangement": {
        "x": {"rank": "USES_TYPE"},
        "y": {"band": "file", "segments": 3},
        "z": {"rank": ["CALLS", "CONTAINS"], "reverse": True},
        "rows": 6,
    },
    "camera": {"viewpoint": "oblique", "projection": "perspective", "target": "all"},
    "rules": [
        {"match": {"tier": "focus"}, "form": "card", "fields": ["file", "line"]},
        {"match": {"where": {"file": {"prefix": "src/Gui/"}}}, "opacity": 0.3},
        {"match": {"edge": "CALLS"}, "style": "dashed", "color": "#c84"},
    ],
}


def test_to_dict_and_toml_read_back():
    p = parse(FULL)
    data = to_dict(p)
    assert parse(data) == p
    text = dumps(data)
    assert tomllib.loads(text) == data
    assert parse(tomllib.loads(text)) == p
    assert "[[rules]]" in text and "[arrangement]" in text


def test_the_camera_saved_is_where_the_view_was_turned():
    p = parse(FULL)
    turned = to_dict(p, Camera(yaw=12.5, pitch=-3, target="all"))
    assert turned["camera"] == {"yaw": 12.5, "pitch": -3.0, "target": "all"}
    assert to_dict(p, Camera.at("face-zy"))["camera"] == {"viewpoint": "face-zy"}
    assert "camera" not in to_dict(parse({"name": "flat"}), Camera())  # nothing arranged


def test_bound_parameters_are_saved_filled_in():
    p = parse(FULL).bind(target="App::DocumentObject")
    data = to_dict(p)
    assert data["selection"]["args"] == {"name": "App::DocumentObject", "limit": 150}
    assert parse(data).bind().selection.args["name"] == "App::DocumentObject"


def test_store_saves_lists_and_loads(tmp_path):
    store = PerspectiveStore(tmp_path / "perspectives")
    assert store.names() == [] and store.entries() == []
    path = store.save(parse(FULL), Camera.at("face-zy"), name="Calls into DocumentObject")
    assert path.name == "calls-into-documentobject.toml"
    assert load(path).camera.viewpoint == "face-zy"
    with pytest.raises(PerspectiveError, match="exists"):
        store.save(parse(FULL), name="Calls into DocumentObject")
    store.save(parse(FULL), name="Calls into DocumentObject", tags=["x"], overwrite=True)
    (tmp_path / "perspectives" / "broken.toml").write_text("name = ")
    entries = store.entries()
    assert entries[0]["file"] == "broken" and "not valid TOML" in entries[0]["error"]
    assert entries[1] == {
        "file": "calls-into-documentobject",
        "name": "Calls into DocumentObject",
        "description": FULL["description"],
        "tags": ["x"],
    }
    with pytest.raises(PerspectiveError, match="no saved perspective"):
        store.load("nope")


def test_trail_records_and_goes_back():
    trail = Trail(limit=3)
    heard = []
    stop = trail.subscribe(heard.append)
    for i in range(4):
        trail.record("pivot", {"yaw": i}, ["a"], {"name": f"p{i}"})
    assert [s.args["yaw"] for s in trail.steps] == [1, 2, 3]  # the oldest dropped off
    assert trail.describe(2)[0]["step"] == 2 and trail.describe(2)[-1]["perspective"] == "p3"
    assert trail.back().perspective == {"name": "p2"}
    assert trail.back(2) is None and len(trail) == 0
    assert len(heard) == 6 and heard[-1] is None and heard[-2].perspective == {"name": "p2"}
    with pytest.raises(ValueError, match="only 0 steps"):
        trail.back()
    stop()
    trail.record("x")
    assert len(heard) == 6  # no longer listening


def test_edits_name_the_key_at_fault():
    p = edited(to_dict(parse(FULL)), add_rules=[{"match": {"type": "Class"}, "form": "dot"}])
    assert len(p.rules) == 4 and p.rules[-1].set["form"] == "dot"
    p = edited(to_dict(p), remove_rules=[0, 3], remove_sections=["camera"], name="trimmed")
    assert len(p.rules) == 2 and p.camera is None and p.name == "trimmed"
    with pytest.raises(PerspectiveError, match=r"rules\[2\].form: one of"):
        edited(to_dict(p), add_rules=[{"match": {}, "form": "huge"}])
    with pytest.raises(PerspectiveError, match="no rule 7"):
        edited(None, remove_rules=[7])
    with pytest.raises(PerspectiveError, match="set_sections.rules"):
        edited(None, set_sections={"rules": []})


class FakeView:
    """What the tools need, over a plain graph (no renderer)."""

    def __init__(self, graph):
        self.graph, self.selected, self.trail = graph, [], Trail()
        self.perspective = self.looks = self.camera = None

    def describe_source(self):
        q = SimpleNamespace(name="callers", params=("name",), doc="who calls it")
        return SimpleNamespace(name="memory", queries=(q,))

    def node(self, node_id):
        return self.graph.node(node_id)

    def select(self, *ids, replace=True):
        self.selected = list(ids)
        self._record("select", ids=list(ids))

    def use(self, perspective, *, fetch=True, **params):
        self.fetched = fetch
        if isinstance(perspective, dict):
            perspective = parse(perspective)
        self.perspective = perspective.bind(**params) if perspective else None
        arranged = self.perspective is not None and self.perspective.arrangement
        self.camera = (self.perspective.camera or Camera()) if arranged else None
        self.looks = resolve(self.perspective, self.graph, selected=self.selected)
        self._record("use", name=self.perspective.name if self.perspective else None)
        return self.looks

    def viewpoint(self, name):
        if self.camera is None:
            return False
        self.camera = Camera.at(name)
        self._record("viewpoint", name=name)
        return True

    def pivot(self, yaw=0.0, pitch=0.0):
        if self.camera is None:
            return False
        self.camera = self.camera.pivot(yaw, pitch)
        self._record("pivot", yaw=yaw, pitch=pitch)
        return True

    def frame(self, *ids):
        self._record("frame", ids=list(ids))

    def back(self, steps=1):
        step = self.trail.back(steps)
        self.perspective = parse(step.perspective) if step and step.perspective else None
        self.looks = resolve(self.perspective, self.graph)
        self.camera = self.perspective.camera if self.perspective else None

    def _record(self, op, **args):
        snap = to_dict(self.perspective, self.camera) if self.perspective else None
        self.trail.record(op, args, self.selected, snap)


@pytest.fixture
def tools(tmp_path):
    g = Graph()
    for n in "abc":
        g.add_node(Node(n, "Function", n, {"file": f"src/{n}.cpp"}))
    g.add_edge(Edge("e1", "CALLS", "a", "b"))
    view = FakeView(g)
    store = PerspectiveStore(tmp_path)
    files = perspective_file_tools(
        lambda: store, lambda: (view.perspective, view.camera), lambda: len(view.trail)
    )
    return view, DirectTools(graph_tools(view) + perspective_tools(view, lambda: store) + files)


def call(tools, tool, **args):
    out = tools.call(tool, args)
    assert not out.is_error, out.content
    return json.loads(out.content) if out.content[:1] in "[{" else out.content


def test_a_conversation_through_the_tools(tools):
    view, t = tools
    assert {s.group for s in t.specs} == {
        *("graph", "node-text", "screen", "perspective", "perspective-files")
    }
    assert [s.name for s in t.specs if s.needs_approval] == ["save_perspective"]
    assert "node_channels" in call(t, "perspective_vocabulary")
    assert call(t, "describe_perspective") == {"perspective": None, "trail": []}
    call(t, "select", node_ids=["a"])
    got = call(
        t,
        "use_perspective",
        perspective={
            "name": "calls",
            "interest": {"follow": ["CALLS"], "context": 0},
            "arrangement": {"x": {"rank": "CALLS"}},
            "rules": [{"match": {"tier": "background"}, "form": "dot"}],
        },
    )
    assert got["tiers"] == {"focus": 1, "background": 2} and got["forms"]["dot"] == 2
    assert set(got["planes"]) == set()  # one bound axis: no plane
    got = call(
        t,
        "change_perspective",
        set_sections={"arrangement": {"x": {"rank": "CALLS"}, "z": {"band": "file"}}},
    )
    assert got["planes"] == {"xz": "rank CALLS / band file"} and view.fetched is False
    call(t, "change_perspective", set_sections={"selection": {"query": "callers"}})
    assert view.fetched is True
    call(t, "change_perspective", remove_sections=["selection"])
    assert call(t, "turn_view", viewpoint="face-zy") == {"camera": {"viewpoint": "face-zy"}}
    call(t, "turn_view", yaw=-90)
    assert view.camera.viewpoint == "face-xy"
    bad = t.call("change_perspective", {"add_rules": [{"match": {}, "colour": "#fff"}]})
    assert bad.is_error and "rules[1].colour: not a node channel" in bad.content
    assert call(t, "save_perspective", name="Calls", tags=["demo"]) == {
        "saved": "calls.toml",
        "steps_in_trail": 7,  # select, use, three changes, two turns
    }
    assert call(t, "list_perspectives")[0]["tags"] == ["demo"]
    assert call(t, "read_perspective", name="calls")["camera"] == {"viewpoint": "face-xy"}
    back = call(t, "trail_back", steps=2)  # before the two turns
    assert back["perspective"]["camera"] == {"viewpoint": "face-xy"} and len(view.trail) == 5
    trail = call(t, "describe_perspective")["trail"]
    assert [s["op"] for s in trail] == ["select", "use", "use", "use", "use"]
    call(t, "use_perspective", saved="calls")
    assert view.perspective.tags == ("demo",)
    call(t, "use_perspective")
    assert view.perspective is None
    flat = t.call("turn_view", {"yaw": 10})
    assert flat.is_error and "arranges nothing" in flat.content


def test_describe_view_names_the_perspective(tools):
    view, t = tools
    info = call(t, "describe_view", limit=2)
    assert info["named_queries"][0]["name"] == "callers" and len(info["nodes"]) == 2
    assert info["perspective"] is None


def test_query_names_come_from_the_open_source(tools):
    view, t = tools
    spec = next(s for s in t.specs if s.name == "query")
    assert "enum" not in spec.schema["properties"]["name"]  # the static schema
    assert spec.current_schema()["properties"]["name"]["enum"] == ["callers"]
    out = t.call("query", {"name": "nope"})
    assert out.is_error and "callers" in out.content  # checked against what is open
    view.describe_source = lambda: None  # no source: any name
    assert "enum" not in spec.current_schema()["properties"]["name"]
    view.describe_source = lambda: 1 / 0  # a failing refinement keeps the static schema
    assert spec.current_schema() is spec.schema


def test_every_graph_tool_says_what_it_changes(tools):
    _, t = tools
    effects = {s.name: s.side_effect for s in t.specs}
    assert {n for n, e in effects.items() if e == "read"} == {
        *["describe_view", "node", "read_text", "look_at_view", "perspective_vocabulary"],
        *["describe_perspective", "list_perspectives", "read_perspective"],
    }
    assert effects["save_perspective"] == "write" and effects["show"] == "view"
