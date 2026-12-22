"""Locate: which node an editor position means, and where a node's text is (VS Code trees)."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

from graphkit_core import sidecar
from graphkit_core.locate import Locator, Place, checkout_of, innermost
from graphkit_core.model import Node
from graphkit_core.node_text import SourceFields
from graphkit_core.rpc.client import Client, ClientError
from graphkit_core.rpc.server import SocketServer
from graphkit_core.settings.store import Settings

FIELDS = SourceFields(
    types=frozenset({"Function", "Class"}), whole=(("File", "path"),)
)  # codegraph's shape, smaller
FILE = "src/App/Thing.cpp"


def fn(key, line, end=None, file=FILE, type_="Function", project="freecad"):
    props = {"file": file, "line": line, "project": project}
    if end is not None:
        props["end"] = end
    return Node(f"{type_}:{project}:{key}", type_, key, props)


THING = [
    Node("File:freecad:" + FILE, "File", "Thing.cpp", {"path": FILE, "project": "freecad"}),
    fn("Thing", 10, 50, type_="Class"),
    fn("Thing::run", 20, 30),
    fn("Thing::stop", 35, 40),
    fn("Thing::typeId", 48),  # five declared by one macro line: all of them
    fn("Thing::create", 48),
    Node("Namespace:freecad:App", "Namespace", "App", {"file": FILE, "line": 1, "end": 99}),
    fn("Other::run", 20, 30, file="src/App/Other.cpp"),
]


def labels(nodes):
    return [n.label for n in nodes]


# ---- the rule --------------------------------------------------------------------------------
def test_the_innermost_range_holding_the_line_wins():
    assert labels(innermost(THING, FIELDS, FILE, 25)) == ["Thing::run"]  # method in class in file
    assert labels(innermost(THING, FIELDS, FILE, 20)) == ["Thing::run"]  # its first line
    assert labels(innermost(THING, FIELDS, FILE, 32)) == ["Thing"]  # between methods: the class
    assert labels(innermost(THING, FIELDS, FILE, 48)) == ["Thing::typeId", "Thing::create"]


def test_a_whole_file_only_when_nothing_narrower_holds_the_line():
    assert labels(innermost(THING, FIELDS, FILE, 5)) == ["Thing.cpp"]
    no_whole = SourceFields(types=FIELDS.types)
    assert innermost(THING, no_whole, FILE, 5) == []  # between symbols: no node, not the nearest
    assert innermost(THING, no_whole, FILE, 60) == []


def test_only_text_bearing_types_and_the_same_file():
    # the Namespace spans 1-99 but is not a text type; Other::run is in another file
    assert "App" not in labels(innermost(THING, SourceFields(types=FIELDS.types), FILE, 5))
    assert labels(innermost(THING, FIELDS, "src/App/Other.cpp", 25)) == ["Other::run"]


def test_checkouts_by_path(tmp_path):
    a, b = tmp_path / "FreeCAD", tmp_path / "openscad"
    inner = a / "src" / "3rdParty"
    for d in (a, b, inner):
        d.mkdir(parents=True, exist_ok=True)
    co = {"freecad": a, "openscad": b, "vendored": inner}
    assert checkout_of(a / "src/App/Thing.cpp", co) == ("freecad", a.resolve(), FILE)
    assert checkout_of(b / "src/main.cc", co)[0] == "openscad"
    assert checkout_of(inner / "x.c", co) == ("vendored", inner.resolve(), "x.c")  # the deepest
    assert checkout_of(tmp_path / "elsewhere.py", co) is None
    assert checkout_of(a, co) is None  # the checkout itself is no file in it
    assert checkout_of(a / "x.py", {"*": a}) == ("", a.resolve(), "x.py")


# ---- the locator, over a fake source and real git checkouts ----------------------------------
class FakeSource:
    text_fields = FIELDS

    def __init__(self, nodes, revision=""):
        self.nodes = list(nodes)
        self.rev = revision
        self.asked: list[tuple[str, str]] = []
        self.closed = False

    def nodes_in_file(self, file, project=""):
        self.asked.append((file, project))
        return [
            n
            for n in self.nodes
            if (n.properties.get("file") == file or n.properties.get("path") == file)
            and (not project or n.properties.get("project") == project)
        ]

    def node(self, node_id):
        return next((n for n in self.nodes if n.id == node_id), None)

    def revision(self, project=""):
        return self.rev

    def close(self):
        self.closed = True


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


@pytest.fixture
def checkout(tmp_path):
    root = tmp_path / "FreeCAD"
    (root / "src/App").mkdir(parents=True)
    (root / FILE).write_text("".join(f"line {i}\n" for i in range(1, 61)))
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "-c", "user.name=t", "-c", "user.email=t@x", "commit", "-qm", "one")
    return root


@pytest.fixture
def two(tmp_path, checkout):
    scad = tmp_path / "openscad"
    (scad / "src").mkdir(parents=True)
    (scad / "src/main.cc").write_text("int main() {}\n")
    rev = "weekly-2026.12.09-1-g" + git(checkout, "rev-parse", "--short=10", "HEAD")
    fc = FakeSource([*THING, fn("main", 1, 1, file="src/main.cc", project="openscad")], rev)
    places = [Place("codegraph", {"freecad": checkout, "openscad": scad}, lambda: fc)]
    return Locator(lambda: places), fc, checkout, scad


def test_at_a_position_in_either_project(two):
    loc, fc, checkout, scad = two
    found = loc.at(str(checkout / FILE), 25)
    assert labels(found.nodes) == ["Thing::run"] and found.source == "codegraph"
    assert fc.asked[-1] == (FILE, "freecad")
    found = loc.at(str(scad / "src/main.cc"), 1)
    assert labels(found.nodes) == ["main"] and fc.asked[-1] == ("src/main.cc", "openscad")
    assert found.to_dict()["nodes"] == [
        {"id": "Function:openscad:main", "label": "main", "type": "Function"}
    ]


def test_at_no_node_and_outside_every_checkout(two, tmp_path):
    loc, *_ = two
    found = loc.at(str(tmp_path / "FreeCAD/src/App/Nothing.cpp"), 3)
    assert found.nodes == () and found.message == (
        "No node at src/App/Nothing.cpp:3 (freecad) in codegraph"
    )
    found = loc.at(str(tmp_path / "notes.md"), 1)
    assert found.nodes == () and "in no checkout" in found.message


def test_a_source_that_cannot_be_opened_says_so(tmp_path):
    def refuse():
        raise ConnectionError("no route to host")

    loc = Locator(lambda: [Place("codegraph", {"*": tmp_path}, refuse)])
    found = loc.at(str(tmp_path / "x.cpp"), 1)
    assert found.nodes == () and "ConnectionError: no route to host" in found.message


def test_the_preferred_source_comes_first(tmp_path):
    a, b = FakeSource([fn("A", 1, 9)]), FakeSource([fn("B", 1, 9)])
    places = [Place("a", {"*": tmp_path}, lambda: a), Place("b", {"*": tmp_path}, lambda: b)]
    loc = Locator(lambda: places)
    assert labels(loc.at(str(tmp_path / FILE), 2).nodes) == ["A"]
    assert labels(loc.at(str(tmp_path / FILE), 2, prefer=["", "b"]).nodes) == ["B"]
    loc.close()
    assert a.closed and b.closed


def test_source_of_a_node_and_whether_its_lines_may_have_moved(two):
    loc, fc, checkout, _ = two
    where = loc.source("Function:freecad:Thing::run")
    assert where.path == str((checkout / FILE).resolve())
    assert (where.line, where.end, where.moved) == (20, 30, False)
    assert where.message == "Thing::run: src/App/Thing.cpp:20-30"
    whole = loc.source("File:freecad:" + FILE)
    assert (whole.line, whole.end) == (1, 0) and "whole file" in whole.message
    (checkout / FILE).write_text("new first line\n" + (checkout / FILE).read_text())
    moved = loc.source("Function:freecad:Thing::run")
    assert moved.moved is True and (moved.line, moved.end) == (20, 30)  # said, not adjusted
    assert "the lines may have moved" in moved.message


def test_source_when_the_revision_is_not_known_or_the_node_is_not_there(two):
    loc, fc, *_ = two
    fc.rev = ""
    assert loc.source("Function:freecad:Thing::run").moved is None
    fc.rev = "weekly-2026.12.09-1-g0123456789"  # not in this checkout
    assert loc.source("Function:freecad:Thing::run").moved is None
    gone = loc.source("Function:freecad:Nope")
    assert not gone.found and gone.to_dict() == {
        "message": "Function:freecad:Nope is in no source with checkouts"
    }
    scad = loc.source("Function:openscad:main")  # its checkout is no git repository
    assert scad.found and scad.moved is None
    Path(scad.path).unlink()
    gone_file = loc.source("Function:openscad:main")
    assert not gone_file.found and "is not in the working copy" in gone_file.message


# ---- over the editor link --------------------------------------------------------------------
pytestmark_posix = pytest.mark.skipif(os.name != "posix", reason="the sidecar needs Unix sockets")


class FakeApp:
    connected = True

    def __init__(self):
        self.sent = []

    def offers(self, method):
        return True

    def send(self, method, **params):
        self.sent.append((method, params))

    def stop(self):
        pass


@pytest.fixture
def core(tmp_path, monkeypatch, two):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    loc, fc, checkout, scad = two
    c = sidecar.Core(tmp_path / "repo" / ".work-items", Settings(author="Ada"), places=loc.places)
    c.server = SocketServer(c.dispatcher, str(c.work_items_dir))
    c.server.start()
    c.checkout = checkout
    yield c
    c.server.stop()


def connect(core, client="editor"):
    return Client(core.server.socket_name, core.dispatcher.token, client=client, timeout=5)


@pytestmark_posix
def test_the_hello_says_what_is_offered(core):
    with connect(core) as c:
        assert {"locate.at", "locate.source", "locate.open"} <= set(c.hello["methods"])
        assert "editor.open" in c.hello["notifications"]


@pytestmark_posix
def test_locate_at_selects_in_the_app_when_it_is_there(core):
    path = str(core.checkout / FILE)
    with connect(core) as c:
        out = c.call("locate.at", path=path, line=25)
        assert out["nodes"][0]["label"] == "Thing::run" and out["shown"] is False
        assert out["message"].endswith("not shown)")
        core.presenter = FakeApp()
        out = c.call("locate.at", path=path, line=25)
        assert out["shown"] is True
        assert core.presenter.sent == [("present.select", {"ids": ["Function:freecad:Thing::run"]})]
        out = c.call("locate.at", path=path, line=55)  # past the class: the file
        assert [n["type"] for n in out["nodes"]] == ["File"]
        with pytest.raises(ClientError):
            c.call("locate.at", path="src/App/Thing.cpp", line=1)  # not absolute
        with pytest.raises(ClientError):
            c.call("locate.at", path=path, line=0)


@pytestmark_posix
def test_locate_source_and_open_in_editor(core):
    with connect(core) as a, connect(core, "other") as b:
        b.call("session.state")  # authenticated, listening
        out = a.call("locate.source", node="Function:freecad:Thing::stop")
        assert (out["line"], out["end"], out["moved"]) == (35, 40, False)
        assert out["path"].endswith(FILE)
        opened = a.call("locate.open", node="Function:freecad:Thing::stop")
        assert opened == out
        b.call("session.state")
        assert {"jsonrpc": "2.0", "method": "editor.open", "params": out} in b.notifications
        assert a.call("locate.source", node="Nope") == {
            "message": "Nope is in no source with checkouts"
        }


@pytestmark_posix
def test_the_apps_open_in_editor(core):
    with connect(core) as a:
        a.call("session.state")
        core.presented("events.open", {"id": "Function:freecad:Thing::run"})
        end = time.monotonic() + 5
        while time.monotonic() < end and not any(
            n.get("method") == "editor.open" for n in a.notifications
        ):
            a.call("session.state")
        (n,) = [n for n in a.notifications if n.get("method") == "editor.open"]
        assert n["params"]["line"] == 20
