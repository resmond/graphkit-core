"""The MCP bridge for a host that is not a repository (``--link NAME``): one link, no core."""

from __future__ import annotations

import io
import json
import os
import time

import pytest

from graphkit_core.rpc import discovery, mcp
from graphkit_core.rpc.mcp import Bridge, Host
from graphkit_core.rpc.protocol import Dispatcher
from graphkit_core.rpc.server import SocketServer
from graphkit_core.tools import ToolSpec

pytestmark = pytest.mark.skipif(os.name != "posix", reason="the link needs Unix sockets")
NAME = "a-probe"
HOST = Host(
    NAME,
    "probe",
    instructions="A probe of a running program.",
    read_only_note="This connection is read-only.",
    status_tool="probe_status",
    status_text="Whether the probe is on.",
    absent="No probe: turn it on in the program.",
    label="program",
    hello_keys=("pid", "program"),
)


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    return tmp_path


def serve(version="1.0"):
    specs = [
        ToolSpec("ask", "a question", lambda: f"answer from {version}", effect="read"),
        ToolSpec("redo", "a change", lambda: "done", effect="write"),
    ]
    info = {"pid": os.getpid(), "program": version}
    d = Dispatcher(SocketServer.new_token(), lambda: specs, lambda s, i: True, info=lambda: info)
    # the host writes any directory as its work_items_dir: the bridge does not look at it
    server = SocketServer(d, work_items_dir=f"/nowhere/{version}", name=NAME)
    server.start()
    return server


def ask(bridge, method, params=None, rid=1):
    return bridge.handle({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})


def call(bridge, tool, **args):
    out = ask(bridge, "tools/call", {"name": tool, "arguments": args})["result"]
    return out["isError"], out["content"][0]["text"]


def test_initialize_says_what_the_host_gives(runtime):
    init = ask(Bridge.for_host(HOST, io.StringIO()), "initialize")["result"]
    assert init["serverInfo"] == {"name": "probe", "version": "0.1"}
    assert init["instructions"] == "A probe of a running program."
    ro = ask(Bridge.for_host(HOST, io.StringIO(), read_only=True), "initialize")["result"]
    assert ro["instructions"].endswith(" This connection is read-only.")


def test_nothing_running_lists_only_its_status_which_says_how(runtime):
    bridge = Bridge.for_host(HOST, io.StringIO())
    tools = ask(bridge, "tools/list")["result"]["tools"]
    assert [(t["name"], t["description"]) for t in tools] == [
        ("probe_status", "Whether the probe is on.")
    ]
    assert call(bridge, "probe_status") == (
        True,
        json.dumps({"program": "No probe: turn it on in the program."}),
    )
    assert call(bridge, "graphkit_status")[0]  # the repository bridge's name is not offered
    assert not (runtime / discovery.CORE_DIR).exists()  # no core was started or looked for


def test_tools_go_to_the_one_process_and_read_only_leaves_out_writes(runtime):
    server = serve()
    try:
        bridge = Bridge.for_host(HOST, io.StringIO())
        names = [t["name"] for t in ask(bridge, "tools/list")["result"]["tools"]]
        assert names == ["ask", "redo", "probe_status"]
        assert call(bridge, "ask") == (False, "answer from 1.0")
        error, text = call(bridge, "probe_status")
        assert not error and json.loads(text) == {"program": {"pid": os.getpid(), "program": "1.0"}}
        ro = Bridge.for_host(HOST, io.StringIO(), read_only=True)
        assert [t["name"] for t in ask(ro, "tools/list")["result"]["tools"]] == [
            "ask",
            "probe_status",
        ]
        assert call(ro, "redo") == (True, "redo writes, and this bridge is read-only.")
        assert json.loads(call(ro, "probe_status")[1])["read_only"] is True
    finally:
        server.stop()
    error, text = call(bridge, "ask")
    assert error and text == f"{NAME} is not running."


def test_the_newest_of_several(runtime, monkeypatch):
    old = serve("old")
    time.sleep(0.05)  # discovery files are ordered by time written
    new = serve("new")
    try:
        bridge = Bridge.for_host(HOST, io.StringIO())
        found = bridge.app.instance()
        assert found is not None and found.socket == new.socket_name
    finally:
        new.stop()
        old.stop()


def test_defaults_name_the_status_after_the_server():
    assert Host("qt-graphkit-linuxcnc").status["name"] == "qt_graphkit_linuxcnc_status"
    assert Host("x", "linuxcnc-probe").status["name"] == "linuxcnc_probe_status"


def test_the_command_line(runtime, monkeypatch):
    server = serve()
    try:
        stdin = io.StringIO(
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            + "\n"
            + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
            + "\n"
        )
        out = io.StringIO()
        monkeypatch.setattr("sys.stdin", stdin)
        monkeypatch.setattr("sys.stdout", out)
        mcp.main(["--link", NAME, "--server-name", "probe", "--status-tool", "probe_status"])
        init, listed = (json.loads(line) for line in out.getvalue().splitlines())
        assert init["result"]["serverInfo"]["name"] == "probe"
        assert [t["name"] for t in listed["result"]["tools"]] == ["ask", "redo", "probe_status"]
    finally:
        server.stop()
