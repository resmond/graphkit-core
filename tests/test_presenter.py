"""The core's link to a presenter (B5): a stand-in for qt-graphkit-app's editor link."""

import json
import threading
import time

import pytest

from graphkit_core import sidecar
from graphkit_core.job_builder.draft import Pass
from graphkit_core.presenter import PresenterLink
from graphkit_core.rpc import discovery
from graphkit_core.rpc.client import Client
from graphkit_core.rpc.protocol import Dispatcher
from graphkit_core.rpc.server import SocketServer
from graphkit_core.settings.store import Settings
from graphkit_core.work_items import WorkItemStore


class FakeApp:
    """An app with the editor link open: records what it is asked to present."""

    def __init__(self, work_items_dir):
        self.calls = []
        self.got = threading.Condition()
        d = Dispatcher(SocketServer.new_token(), lambda: [], lambda s, i: True)
        for m in (
            "present.query",
            "present.select",
            "present.input",
            "present.clear",
            "present.perspective",
            "present.camera",
            "editor.focus",
        ):
            d.add_method(m, lambda p, m=m: self._record(m, p))
        self.server = SocketServer(d, str(work_items_dir), discovery.APP_DIR)

    def _record(self, method, params):
        with self.got:
            self.calls.append((method, dict(params)))
            self.got.notify_all()
        return {"ok": True}

    def wait_for(self, method, timeout=3.0):
        end = time.monotonic() + timeout
        with self.got:
            while True:
                hit = [p for m, p in self.calls if m == method]
                if hit:
                    return hit[-1]
                left = end - time.monotonic()
                if left <= 0:
                    raise AssertionError(f"no {method}; got {[m for m, _ in self.calls]}")
                self.got.wait(left)


def wait(cond, timeout=3.0):
    end = time.monotonic() + timeout
    while not cond():
        if time.monotonic() > end:
            raise AssertionError("timed out")
        time.sleep(0.02)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    store = WorkItemStore(tmp_path / ".work-items")
    item = store.create("Pad callers", author="Ada").item_id
    core = sidecar.Core(store.root, Settings(author="Ada"), tmp_path / "state")
    core.server = SocketServer(core.dispatcher, str(core.work_items_dir))
    core.server.start()
    app = FakeApp(store.root)
    yield core, app, item
    core.presenter.stop()
    app.server.stop()
    core.server.stop()


def test_no_app_no_presenting(setup):
    core, app, _ = setup
    assert not core.presenter.check()  # the app's link is not open yet
    core.presenter.send("present.clear")  # dropped, no error
    assert not core.state({})["graph"]


def test_the_core_presents_and_hears_the_app(setup):
    core, app, item = setup
    app.server.start()
    core.presenter.start()
    wait(lambda: core.presenter.connected)
    assert core.state({})["graph"] is True
    core.builder.open(item)
    core.builder.fill("save", {"name": "pad", "source": "demo"})
    with Client(core.server.socket_name, core.dispatcher.token, timeout=5) as c:
        tree = c.call("describe.tree", panel="builder")["nodes"][0]
        sel = next(n for n in tree["children"] if n["id"] == "selection")
        assert "pick-in-graph" in [a["id"] for a in sel["actions"]]  # offered with a presenter
        # picking: the app is asked for node ids, and its answer fills the sample
        out = c.call("events.action", panel="builder", node="selection", action="pick-in-graph")
        assert "qt-graphkit-app" in out["message"]
        asked = app.wait_for("present.input")
        assert asked["node"] == "selection" and asked["key"] == "sample"
        app.server.notify("events.input", {"node": "selection", "key": "sample", "ids": ["a", "b"]})
        wait(lambda: core.builder.draft.sample == ("a", "b"))
        # selecting the pilot shows its targets; a pass shows where it stops
        core.builder.fill("pilot", {"pilot_targets": ["x", "y", "z"]})
        c.call("events.select", panel="builder", node="pilot")
        assert app.wait_for("present.select") == {"ids": ["x", "y", "z"]}
        assert app.wait_for("editor.focus")["node"] == "pilot"
        core.builder.set_passes([Pass("up", "CALLS", 1, ("stop",))])
        c.call("events.select", panel="builder", node="pass:1")
        wait(lambda: app.calls[-1] == ("present.select", {"ids": ["stop"]}))
        # what the person selects in the graph is prompt context for Claude
        app.server.notify("events.selection", {"ids": ["n1", "n2"], "source": "demo"})
        wait(lambda: core.focus.graph.get("count") == 2)
        got = json.loads(c.tool("editor_focus", {}, initiator="host-agent")["content"])
        assert got["graph_selection"]["ids"] == ["n1", "n2"]
        assert [e["kind"] for e in got["recent_events"]][-2:] == ["graph input", "graph selection"]
        c.call("events.action", panel="builder", node="job", action="close")
        app.wait_for("present.clear")
    # the app closes: the core notices and stops offering the graph
    app.server.stop()
    wait(lambda: not core.presenter.connected)
    assert core.state({})["graph"] is False


def test_bad_input_is_refused_quietly(setup):
    core, app, item = setup
    core.builder.open(item)
    core.presented("events.input", {"node": "task", "key": "prompt", "ids": ["x"]})
    core.presented("events.input", {"node": "selection", "key": "pilot_targets", "ids": ["x"]})
    assert core.builder.draft.sample == () and core.builder.draft.pilot_targets == ()


def test_peer_survives_an_app_that_goes_away(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    wid = tmp_path / ".work-items"
    app = FakeApp(wid)
    app.server.start()
    states = []
    link = PresenterLink(wid, lambda m, p: None, states.append, poll=0.05)
    assert link.check() and link.offers("present.select") and not link.offers("present.nope")
    app.server.stop()
    wait(lambda: states == [True, False])
    assert not link.connected
    link.stop()


def test_perspectives_shown_saved_and_presented(setup):
    """D25 step 5: the app reports what it shows, the core saves it and presents saved ones."""
    core, app, _ = setup
    app.server.start()
    core.presenter.start()
    wait(lambda: core.presenter.connected)
    shown = {
        "name": "calls",
        "arrangement": {"x": {"rank": "CALLS"}},
        "camera": {"viewpoint": "face-zy"},
        "rules": [{"match": {"type": "Function"}, "form": "dot"}],
    }
    with Client(core.server.socket_name, core.dispatcher.token, timeout=5) as c:
        empty = c.call("describe.tree", panel="perspectives")["nodes"]
        assert [n["id"] for n in empty] == ["none"]  # nothing reported, nothing saved
        version = core.session.version
        app.server.notify("events.perspective", {"perspective": shown, "steps": 4})
        wait(lambda: core.session.version > version)
        assert core.state({})["perspective"] == "calls"
        rows = c.call("describe.tree", panel="perspectives")["nodes"]
        assert rows[0]["label"] == "Shown: calls" and rows[0]["description"] == "face-zy"
        # save_perspective is the core's (one writer), and saves what the app shows
        tools = {t["name"]: t for t in c.call("tools.list", initiator="user")}
        assert tools["save_perspective"]["group"] == "perspective-files"
        saved = c.tool("save_perspective", {"name": "Calls side", "tags": ["t"]}, initiator="user")
        assert json.loads(saved["content"]) == {"saved": "calls-side.toml", "steps_in_trail": 4}
        rows = c.call("describe.tree", panel="perspectives")["nodes"]
        row = next(n for n in rows if n["id"] == "saved:calls-side")
        assert row["label"] == "Calls side" and row["open"].endswith("calls-side.toml")
        assert [a["id"] for a in row["actions"]] == ["show"]
        out = c.call("events.action", panel="perspectives", node="saved:calls-side", action="show")
        assert out["message"] == "Showing Calls side in the graph"
        sent = app.wait_for("present.perspective")["perspective"]
        assert sent["name"] == "Calls side" and sent["camera"] == {"viewpoint": "face-zy"}
        read = c.tool("read_perspective", {"name": "calls-side"}, initiator="user")
        assert json.loads(read["content"])["tags"] == ["t"]
    app.server.stop()
    wait(lambda: not core.presenter.connected)
    assert core.state({})["perspective"] is None  # nothing is shown without the app
