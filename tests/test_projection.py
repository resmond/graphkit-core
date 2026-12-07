"""Projections (B3): the Work Items panel described as data, the session state, and the
methods the sidecar offers for them."""

import json

import pytest

from graphkit_core import sidecar
from graphkit_core.projection.capture import capture_form
from graphkit_core.projection.session import SessionState
from graphkit_core.projection.tree import Node, escape
from graphkit_core.projection.work_items import WorkItemsPanel, category, short_name
from graphkit_core.rpc.client import Client, ClientError
from graphkit_core.rpc.server import SocketServer
from graphkit_core.settings.store import Settings
from graphkit_core.work_items import WorkItemStore
from graphkit_core.work_items.materials import Materials


@pytest.fixture
def repo(tmp_path):
    store = WorkItemStore(tmp_path / ".work-items")
    pad = store.create("Pad crash", author="Ada").item_id
    store.add_iteration(pad, "First look.\n", author="Ada")
    store.add_iteration(pad, "Second look.\n", author="Ada")
    empty = store.create("Sketch solver", author="Ada").item_id
    mats = Materials(store.root)
    mats.add(pad, "Crash log", "Segfault\n", "log", "log")
    mats.add(
        pad,
        "Issue #31390: Pad fails on recompute",
        "text\n",
        "md",
        "excerpt",
        origin={"url": "https://github.com/FreeCAD/FreeCAD/issues/31390"},
        shared=True,
    )
    mats.add(pad, "Test 10", "x\n", "scad", "test-case", label="Test 10")
    mats.add(pad, "Test 2", "x\n", "scad", "test-case", label="Test 2")
    return store, pad, empty


@pytest.fixture
def panel(repo, tmp_path):
    store, _, _ = repo
    session = SessionState(store.root, tmp_path / "state")
    return WorkItemsPanel(lambda: store, lambda: Materials(store.root), session)


def by_id(nodes, node_id):
    for n in nodes:
        if n.id == node_id:
            return n
        found = by_id(n.children or [], node_id)
        if found:
            return found
    return None


def test_work_items_and_their_rows(repo, panel):
    _, pad, empty = repo
    rows = panel.tree()
    assert sorted(r.label for r in rows) == ["Pad crash", "Sketch solver"]
    item = by_id(rows, f"item:{pad}")
    assert [c.label for c in item.children] == ["Charter", "Iterations", "Materials"]
    its = by_id(rows, f"iterations:{pad}")
    assert its.description == "2"
    assert [c.description for c in its.children] == ["latest", ""]  # newest first
    assert its.children[0].open.endswith(".md")
    assert by_id(rows, f"charter:{pad}").open.endswith(".md")
    assert by_id(rows, f"materials:{pad}").lazy  # read when expanded
    assert by_id(rows, f"iterations:{empty}").children[0].label == "No iterations yet"
    json.dumps([r.to_dict() for r in rows])  # plain data


def test_materials_sorted_into_categories(repo, panel):
    _, pad, empty = repo
    cats = panel.tree(f"materials:{pad}")
    assert [c.label for c in cats] == ["Test cases", "Issues & PRs", "Logs"]
    tests = cats[0]
    assert [m.label for m in tests.children] == ["Test 2", "Test 10"]  # natural order
    assert tests.description == "2 · 2 private"
    issue = cats[1].children[0]
    assert issue.label == "Pad fails on recompute"  # "Issue #N:" dropped
    assert issue.description == "#31390" and issue.icon == "issues"
    assert issue.decoration is None  # shared
    log = cats[2].children[0]
    assert log.decoration is not None and log.decoration.badge == "🔴"
    assert [a.id for a in log.actions] == ["open-provenance"]
    assert panel.tree(f"materials:{empty}")[0].label == "No materials yet"
    assert [m.label for m in panel.tree(f"category:{pad}:tests")] == ["Test 2", "Test 10"]


def test_tooltips_escape_what_people_wrote(repo, tmp_path):
    store, pad, _ = repo
    Materials(store.root).add(pad, "[click](command:rm)", "x\n", "md", "note", why="*bold*")
    panel = WorkItemsPanel(
        lambda: store, lambda: Materials(store.root), SessionState(store.root, tmp_path / "s")
    )
    note = panel.tree(f"category:{pad}:notes")[0]
    assert "\\[click\\]\\(command:rm\\)" in note.tooltip
    assert "\\*bold\\*" in note.tooltip
    assert escape("a_b") == "a\\_b"


def test_target_is_kept_across_restarts(repo, panel, tmp_path):
    store, pad, _ = repo
    seen = []
    panel.session.on_change = seen.append
    assert panel.action(f"item:{pad}", "set-target") == {}
    assert panel.session.target == pad and seen == [2]
    item = by_id(panel.tree(), f"item:{pad}")
    assert item.icon == "target" and item.description.endswith("· target")
    assert item.actions == []  # already the target
    again = SessionState(store.root, tmp_path / "state")
    assert again.target == pad


def test_focus_and_actions(repo, panel):
    _, pad, _ = repo
    panel.session.set_target(pad)
    log = panel.tree(f"category:{pad}:logs")[0]
    focus = panel.focus(log.id)
    assert focus["kind"] == "material (log)" and focus["target"] == pad
    assert panel.focus(f"charter:{pad}")["kind"] == "charter"
    out = panel.action(log.id, "open-provenance")
    assert out["open"].endswith(".yaml") and out["as"] == "text"
    with pytest.raises(KeyError):
        panel.action(log.id, "set-target")
    with pytest.raises(ValueError):
        panel.focus(f"material:{pad}:no-such-material")


def test_helpers():
    class M:
        def __init__(self, meta, title=""):
            self.meta, self.title = meta, title

    assert category(M({"type": "test-case"})) == "tests"
    assert category(M({"type": "web-page", "origin": {"url": "x/pull/7"}})) == "issues"
    assert category(M({"type": "web-page"})) == "sources"
    assert category(M({"type": "fcstd"})) == "files"
    assert short_name(M({}, "#12 test case: Box")) == "Box"
    assert short_name(M({"label": " Short "}, "Long")) == "Short"
    with pytest.raises(ValueError):
        Node("x", "x", state="busy")


# ---- over the link -------------------------------------------------------------------------
@pytest.fixture
def core(repo, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    store, _, _ = repo
    c = sidecar.Core(store.root, Settings(author="Ada"), tmp_path / "state")
    c.server = SocketServer(c.dispatcher, str(c.work_items_dir))
    c.server.start()
    yield c
    c.server.stop()


def test_over_the_link(core, repo):
    _, pad, _ = repo
    with Client(core.server.socket_name, core.dispatcher.token, timeout=5) as c:
        assert {"describe.tree", "events.select", "events.action"} <= set(c.hello["methods"])
        top = c.call("describe.tree", panel="workItems")
        assert top["version"] == 1 and any(n["id"] == f"item:{pad}" for n in top["nodes"])
        cats = c.call("describe.tree", panel="workItems", node=f"materials:{pad}")
        assert cats["nodes"][0]["label"] == "Test cases"
        c.call("events.action", panel="workItems", node=f"item:{pad}", action="set-target")
        state = c.call("session.state")
        assert state == {
            "version": 2,
            "target": pad,
            "target_title": "Pad crash",
            "graph": False,
            "perspective": None,
            "job": None,
        }
        sel = c.call("events.select", panel="workItems", node=f"charter:{pad}")
        assert sel["focus"]["kind"] == "charter"
        got = json.loads(c.tool("editor_focus", {}, initiator="host-agent")["content"])
        assert got["selected"]["target"] == pad
        out = c.tool(
            "add_material",
            {"id": pad, "title": "Note", "text": "x", "type": "note", "summary": "s"},
            initiator="user",
        )
        assert not out["is_error"], out
        c.call("session.state")  # the notifications came before this reply
        changed = [n for n in c.notifications if n["method"] == "describe.changed"]
        assert [n["params"]["version"] for n in changed] == [2, 3]
        with pytest.raises(ClientError):
            c.call("describe.tree", panel="nope")
        with pytest.raises(ClientError):
            c.call("events.action", panel="workItems", node=f"item:{pad}", action="nope")


# ---- forms (B3b) ---------------------------------------------------------------------------
def test_capture_form_defaults(repo):
    store, pad, _ = repo
    items = store.items()
    sel = capture_form(
        {"source": "selection", "name": "Pad.cpp", "lines": "10-20", "format": "cpp"}, items, pad
    )
    keys = [f.key for f in sel.fields]
    assert keys == ["title", "label", "type", "why", "summary"]  # a target: not asked
    assert sel.title == "Keep Pad.cpp:10-20"
    assert {f.key: f.value for f in sel.fields}["type"] == "code"
    clip = capture_form({"source": "clipboard", "line_count": 3, "first_line": "# Hi"}, items, None)
    assert [f.key for f in clip.fields][:1] == ["work_item"]  # no target: asked first
    assert "format" in [f.key for f in clip.fields] and "url" in [f.key for f in clip.fields]
    f = capture_form({"source": "file", "name": "box.scad"}, items, pad)
    assert {x.key: x.value for x in f.fields}["type"] == "test-case"
    long = capture_form({"source": "file", "name": "Issue #4: " + "word " * 20}, items, pad)
    label = {x.key: x.value for x in long.fields}["label"]
    assert len(label) <= 40 and label.endswith("…") and not label.startswith("Issue")
    with pytest.raises(ValueError):
        capture_form({"source": "camera"}, items, pad)


def test_form_values_are_checked(repo):
    store, pad, _ = repo
    form = capture_form({"source": "file", "name": "a.log"}, store.items(), pad)
    with pytest.raises(ValueError, match="Title: required"):
        form.values({"title": " "})
    with pytest.raises(ValueError, match="at most 40"):
        form.values({"label": "x" * 41})
    with pytest.raises(ValueError, match="not one of the choices"):
        form.values({"type": "poem"})
    assert form.values({})["type"] == "log"  # defaults fill what was not sent
    assert json.loads(json.dumps(form.to_dict()))["form"] == "capture"


def test_capture_over_the_link(core, repo):
    store, pad, empty = repo
    with Client(core.server.socket_name, core.dispatcher.token, timeout=5) as c:
        facts = {"source": "selection", "name": "Pad.cpp", "lines": "3-4", "format": "cpp"}
        form = c.call("describe.form", form="capture", facts=facts)
        assert form["fields"][0]["key"] == "work_item"  # no target yet
        out = c.call(
            "events.submit",
            form="capture",
            context=form["context"],
            values={"work_item": empty, "title": "Two lines"},
            payload={"text": "a\nb\n", "origin_file": "src/Pad.cpp", "lines": "3-4"},
        )
        assert out["message"] == 'Kept "Two lines" as a private material of Sketch solver.'
        assert c.call("session.state")["target"] == empty  # the choice became the target
        (m,) = Materials(store.root).list(empty)
        assert m.meta["type"] == "code" and m.meta["origin"]["file"] == "src/Pad.cpp"
        with pytest.raises(ClientError, match="no text"):
            c.call("events.submit", form="capture", context=form["context"], values={})
        c.call("events.submit", form="target", values={"work_item": pad})
        assert c.call("session.state")["target"] == pad
        with pytest.raises(ClientError, match="not one of the choices"):
            c.call("events.submit", form="target", values={"work_item": "nope"})


def test_a_driven_work_item_says_who_drives_it(repo, panel):
    from graphkit_core.work_items.driving import Driving

    store, pad, _ = repo
    row = by_id(panel.tree(), f"item:{pad}")
    assert row.decoration is None and "driving" not in row.description
    Driving(store.root).claim(pad, "claude-code - wt", "write *tests*")
    row = by_id(panel.tree(), f"item:{pad}")
    assert row.description.endswith(" · driving: claude-code - wt")
    assert row.decoration.badge == "●" and "write \\*tests\\*" in row.decoration.tooltip
