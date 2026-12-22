"""The editor link (D18): the Qt-free dispatcher, discovery, and the socket end to end."""

from __future__ import annotations

import json
import os
import threading

import pytest

from graphkit_core.rpc import discovery
from graphkit_core.rpc.protocol import (
    METHOD_NOT_FOUND,
    NOT_AUTHENTICATED,
    PARSE_ERROR,
    PROTOCOL,
    PROTOCOL_MISMATCH,
    Dispatcher,
    Session,
)
from graphkit_core.tools import ToolSpec

TOKEN = "secret-token"


def _specs():
    return [
        ToolSpec(
            "echo",
            "say it back",
            lambda text: {"said": text},
            {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            group="graph",
        ),
        ToolSpec(
            "write", "change something", lambda: "written", needs_approval=True, group="work-items"
        ),
        ToolSpec("hidden", "not for agents", lambda: "x", group="job-draft"),
    ]


def _dispatcher(approve=False, calls=None):
    return Dispatcher(
        TOKEN,
        _specs,
        offered=lambda spec, who: who == "user" or spec.group != "job-draft",
        approver=lambda spec, args: approve,
        info=lambda: {"app": "test"},
        called=(lambda *a: calls.append(a)) if calls is not None else None,
    )


def _ask(d, session, method, rid=1, **params):
    reply = d.handle(
        session, json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
    )
    return json.loads(reply)


def _hello(d):
    s = Session()
    assert _ask(d, s, "rpc.hello", token=TOKEN, client="t")["result"]["app"] == "test"
    return s


def test_hello_guards_everything():
    d = _dispatcher()
    s = Session()
    assert _ask(d, s, "tools.list")["error"]["code"] == NOT_AUTHENTICATED
    assert _ask(d, s, "rpc.hello", token="wrong")["error"]["code"] == NOT_AUTHENTICATED
    bad = _ask(d, s, "rpc.hello", token=TOKEN, protocol=PROTOCOL + 1)
    assert bad["error"]["code"] == PROTOCOL_MISMATCH and bad["error"]["data"]["protocol"] == 1
    ok = _ask(d, s, "rpc.hello", token=TOKEN, client="vscode")["result"]
    assert ok["protocol"] == PROTOCOL and s.authenticated and s.client == "vscode"


def test_tools_by_initiator_and_approval():
    calls = []
    d = _dispatcher(approve=False, calls=calls)
    s = _hello(d)
    names = lambda who: [t["name"] for t in _ask(d, s, "tools.list", initiator=who)["result"]]  # noqa: E731
    assert names("user") == ["echo", "write", "hidden"] and names("agent") == ["echo", "write"]
    out = _ask(d, s, "tools.call", name="echo", args={"text": "hi"}, initiator="user")["result"]
    assert out == {"content": '{"said": "hi"}', "is_error": False}
    # the person clicked: no approval; a model asked: approval refused here
    assert (
        _ask(d, s, "tools.call", name="write", initiator="user")["result"]["content"] == "written"
    )
    refused = _ask(d, s, "tools.call", name="write", initiator="agent")["result"]
    assert refused["is_error"] and "did not approve" in refused["content"]
    hidden = _ask(d, s, "tools.call", name="hidden", initiator="agent")["result"]
    assert hidden["is_error"] and "not offered" in hidden["content"]
    unsaid = _ask(d, s, "tools.call", name="write")["result"]  # no initiator: treated as agent
    assert unsaid["is_error"]
    bad = _ask(d, s, "tools.call", name="echo", args={}, initiator="user")["result"]
    assert bad["is_error"] and "INVALID_INPUT" in bad["content"]
    assert [c[0] for c in calls] == ["echo", "write", "write", "hidden", "write", "echo"]
    assert calls[1][3] == "user" and calls[2][3] == "agent"


def test_malformed_and_host_methods():
    d = _dispatcher()
    d.add_method("view.show", lambda p: {"shown": p.get("nodes", [])})
    with pytest.raises(ValueError):
        d.add_method("tools.call", lambda p: None)
    s = _hello(d)
    assert json.loads(d.handle(s, "not json"))["error"]["code"] == PARSE_ERROR
    assert _ask(d, s, "nope")["error"]["code"] == METHOD_NOT_FOUND
    assert _ask(d, s, "view.show", nodes=["a"])["result"] == {"shown": ["a"]}
    assert d.handle(s, json.dumps({"jsonrpc": "2.0", "method": "view.show"})) is None  # notif.


def test_discovery_files(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    repo = tmp_path / "repo"
    (repo / ".work-items").mkdir(parents=True)
    f = discovery.write(os.getpid(), "/x.sock", "t", PROTOCOL, str(repo / ".work-items"))
    assert oct(f.stat().st_mode & 0o777) == "0o600"
    assert oct(f.parent.stat().st_mode & 0o777) == "0o700"
    discovery.write(999_999_999, "/gone.sock", "t", PROTOCOL, str(repo / ".work-items"))
    assert [i.socket for i in discovery.instances()] == ["/x.sock"]  # the dead one dropped
    assert discovery.for_directory(repo).socket == "/x.sock"
    assert discovery.for_directory(tmp_path / "elsewhere") is None
    (tmp_path / "qt-graphkit-app" / "999999999.sock").write_text("")
    removed = discovery.prune()
    assert sorted(x.name for x in removed) == ["999999999.json", "999999999.sock"]
    assert [x.name for x in sorted((tmp_path / "qt-graphkit-app").iterdir())] == [f.name]


def test_host_agent_is_approved_once_in_its_host():
    calls = []
    d = _dispatcher(approve=False, calls=calls)
    s = _hello(d)
    names = [t["name"] for t in _ask(d, s, "tools.list", initiator="host-agent")["result"]]
    assert names == ["echo", "write"]  # the agent's profile, not the user's
    out = _ask(d, s, "tools.call", name="write", args={}, initiator="host-agent")["result"]
    assert out == {"content": "written", "is_error": False}  # no app dialog: the host asked
    out = _ask(d, s, "tools.call", name="write", args={}, initiator="agent")["result"]
    assert out["is_error"]  # a model through this link without a host: the app asks


def test_editor_focus():
    from graphkit_core.rpc.focus import EditorFocus

    f = EditorFocus()
    assert f.spec().handler()["selected"] is None
    f.set({"work_item": "2026-12-02-x-0000", "material": "m1", "colour": "red"})
    got = f.spec().handler()["selected"]
    assert got["work_item"] == "2026-12-02-x-0000" and got["material"] == "m1"
    assert "colour" not in got and got["at"]


def _serve(sock_path, d, stop, ready=None):
    """A tiny threaded socket server for the dispatcher (the app's LinkServer without Qt).
    ``ready`` is set once it listens, so a caller never connects too early."""
    import socket

    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(sock_path)
    srv.listen()
    srv.settimeout(0.2)
    if ready is not None:
        ready.set()

    def conn(c):
        session = Session()
        with c, c.makefile("rwb") as f:
            for line in f:
                reply = d.handle(session, line)
                if reply is not None:
                    f.write(reply.encode() + b"\n")
                    f.flush()

    while not stop.is_set():
        try:
            c, _ = srv.accept()
        except OSError:
            continue
        threading.Thread(target=conn, args=(c,), daemon=True).start()
    srv.close()


def test_mcp_bridge(tmp_path, monkeypatch):
    import io

    from graphkit_core.rpc.mcp import Bridge

    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    repo = tmp_path / "repo"
    (repo / ".work-items").mkdir(parents=True)
    out = io.StringIO()
    bridge = Bridge(repo, out, start=None)  # no core: only the app, as before B2

    def ask(rid, method, **params):
        return bridge.handle({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})

    init = ask(1, "initialize", protocolVersion="2025-06-18")["result"]
    assert init["protocolVersion"] == "2025-06-18" and init["capabilities"]["tools"]["listChanged"]
    assert "claim it with claim_work_item" in init["instructions"]  # who is driving shows
    assert bridge.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    # nothing running: only the status tool, which says so
    assert [t["name"] for t in ask(2, "tools/list")["result"]["tools"]] == ["graphkit_status"]
    status = ask(3, "tools/call", name="graphkit_status", arguments={})["result"]
    assert status["isError"] and "No qt-graphkit-app" in status["content"][0]["text"]

    calls = []
    d = _dispatcher(approve=False, calls=calls)
    sock = str(tmp_path / "run" / "app.sock")
    discovery.write(os.getpid(), sock, TOKEN, PROTOCOL, str(repo / ".work-items"))
    stop, ready = threading.Event(), threading.Event()
    server = threading.Thread(target=_serve, args=(sock, d, stop, ready), daemon=True)
    server.start()
    assert ready.wait(5)
    try:
        tools = ask(4, "tools/list")["result"]["tools"]
        assert [t["name"] for t in tools] == ["echo", "write", "graphkit_status"]
        assert tools[0]["inputSchema"]["required"] == ["text"]
        echo = ask(5, "tools/call", name="echo", arguments={"text": "hi"})["result"]
        assert not echo["isError"] and json.loads(echo["content"][0]["text"]) == {"said": "hi"}
        write = ask(6, "tools/call", name="write", arguments={})["result"]
        assert write == {"content": [{"type": "text", "text": "written"}], "isError": False}
        assert [c[3] for c in calls] == ["host-agent", "host-agent"]
        assert ask(7, "nothing/here")["error"]["code"] == -32601
    finally:
        stop.set()
        server.join(2)
        bridge.app.drop()


def test_mcp_bridge_routes_between_core_and_app(tmp_path, monkeypatch):
    """Writes go to the core even when the app has the same tool; the rest to the app."""
    import io

    from graphkit_core import sidecar
    from graphkit_core.rpc.mcp import Bridge
    from graphkit_core.rpc.server import SocketServer
    from graphkit_core.settings.store import Settings

    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    repo = tmp_path / "repo"
    wid = repo / ".work-items"
    wid.mkdir(parents=True)
    core = sidecar.Core(wid, Settings(author="Ada"))
    started = []

    def start(directory):  # what the bridge runs when no core is found
        started.append(directory)
        core.server = SocketServer(core.dispatcher, str(wid))
        core.server.start()

    app_calls = []
    app = Dispatcher(
        TOKEN,
        lambda: [
            ToolSpec("list_work_items", "the app's copy", lambda: app_calls.append("list") or []),
            ToolSpec(
                "query", "the graph", lambda: app_calls.append("query") or "nodes", effect="view"
            ),
            ToolSpec(
                "publish_view",
                "the app shows it",
                lambda: app_calls.append("view") or "ok",
                effect="write",
            ),
        ],
        lambda spec, initiator: True,
    )
    sock = str(tmp_path / "run" / "app.sock")
    discovery.write(os.getpid() + 1, sock, TOKEN, PROTOCOL, str(wid))  # another "process"
    monkeypatch.setattr(discovery, "_alive", lambda pid: True)
    stop, ready = threading.Event(), threading.Event()
    server = threading.Thread(target=_serve, args=(sock, app, stop, ready), daemon=True)
    server.start()
    assert ready.wait(5)
    bridge = Bridge(repo, io.StringIO(), start=start)

    def ask(rid, method, **params):
        return bridge.handle({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})

    try:
        names = [t["name"] for t in ask(1, "tools/list")["result"]["tools"]]
        assert started == [repo]  # no core was running: the bridge started one
        assert names.count("list_work_items") == 1 and "query" in names
        assert "create_work_item" in names and names[-1] == "graphkit_status"
        listed = ask(2, "tools/call", name="list_work_items", arguments={})["result"]
        assert not listed["isError"] and app_calls == []  # the core answered
        assert not ask(3, "tools/call", name="query", arguments={})["result"]["isError"]
        assert not ask(4, "tools/call", name="publish_view", arguments={})["result"]["isError"]
        assert app_calls == ["query", "view"]  # the graph and the viewer: the app
        status = ask(5, "tools/call", name="graphkit_status", arguments={})["result"]
        both = json.loads(status["content"][0]["text"])
        assert not status["isError"] and both["core"]["work_items_dir"] == str(wid)
        assert isinstance(both["app"], dict)

        ro = Bridge(repo, io.StringIO(), start=start, read_only=True)  # the same processes
        tools = ro.handle({"jsonrpc": "2.0", "id": 6, "method": "tools/list"})["result"]["tools"]
        names = {t["name"] for t in tools}
        assert {"list_work_items", "read_work_item", "query", "graphkit_status"} <= names
        assert not names & {"create_work_item", "save_iteration", "publish_view", "add_material"}
        refused = ro.handle(
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {"name": "publish_view", "arguments": {}},
            }
        )["result"]
        assert refused["isError"] and "read-only" in refused["content"][0]["text"]
        assert app_calls == ["query", "view"]  # not run
        init = ro.handle({"jsonrpc": "2.0", "id": 8, "method": "initialize", "params": {}})
        assert "read-only" in init["result"]["instructions"]
        ro.app.drop()
        ro.core.drop()
    finally:
        stop.set()
        server.join(2)
        bridge.app.drop()
        bridge.core.drop()
        if core.server:
            core.server.stop()


def test_mcp_bridge_reports_a_core_that_cannot_start(tmp_path, monkeypatch):
    import io

    from graphkit_core.rpc.mcp import Bridge

    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))

    def start(directory):
        raise OSError("graphkit-core cannot listen: AF_UNIX path too long")

    bridge = Bridge(tmp_path, io.StringIO(), start=start)
    listed = bridge.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert [t["name"] for t in listed["result"]["tools"]] == ["graphkit_status"]
    status = bridge.handle(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "graphkit_status", "arguments": {}},
        }
    )["result"]
    assert status["isError"] and "path too long" in status["content"][0]["text"]


def test_a_picture_travels_as_an_image():
    from graphkit_core.claude_chat.backend import _result
    from graphkit_core.rpc.mcp import _content
    from graphkit_core.tools import Picture

    snap = ToolSpec("snap", "a picture", lambda: Picture(b"\x89PNG", note="the view"))
    d = Dispatcher(
        TOKEN, lambda: [snap], offered=lambda spec, who: True, info=lambda: {"app": "test"}
    )
    out = _ask(d, _hello(d), "tools.call", name="snap", args={})["result"]
    assert out["content"] == "the view"
    assert out["images"] == [{"media_type": "image/png", "data": "iVBORw=="}]
    mcp = _content(out["content"], False, out["images"])["content"]
    assert mcp[1] == {"type": "image", "data": "iVBORw==", "mimeType": "image/png"}
    claude = _result("t1", "the view", False, [("image/png", "iVBORw==")])["content"]
    assert claude[0] == {"type": "text", "text": "the view"}
    assert claude[1]["source"] == {"type": "base64", "media_type": "image/png", "data": "iVBORw=="}
    assert _result("t1", "plain", False)["content"] == "plain"


def test_effects_bounds_and_mcp_hints():
    from graphkit_core.rpc.mcp import _annotations
    from graphkit_core.tools import ToolSpec as Spec
    from graphkit_core.tools import run_handler

    long = Spec("long", "much text", lambda: "x" * 500, max_chars=100)
    out = run_handler(long, {}).content
    assert out.startswith("x" * 100) and "[cut: the result has 500 characters, 100 shown" in out
    assert run_handler(Spec("short", "a little", lambda: "ok"), {}).content == "ok"
    assert Spec("r", "", lambda: 1).side_effect == "read"
    assert Spec("w", "", lambda: 1, needs_approval=True).side_effect == "write"
    assert Spec("v", "", lambda: 1, effect="view").side_effect == "view"
    with pytest.raises(ValueError, match="not one of"):
        Spec("bad", "", lambda: 1, effect="delete")
    d = _dispatcher()
    listed = _ask(d, _hello(d), "tools.list")["result"]
    assert {t["name"]: t["effect"] for t in listed} == {"echo": "read", "write": "write"}
    assert _annotations("read")["readOnlyHint"] and not _annotations("view")["readOnlyHint"]
