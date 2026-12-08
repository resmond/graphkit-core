"""The core as a sidecar (B2): its link, one per repository, and its lifetime."""

import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from graphkit_core import sidecar
from graphkit_core.rpc import discovery
from graphkit_core.rpc.client import Client
from graphkit_core.rpc.server import SocketServer
from graphkit_core.settings.store import Settings
from graphkit_core.work_items import WorkItemStore

pytestmark = pytest.mark.skipif(os.name != "posix", reason="the sidecar needs Unix sockets")


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    return tmp_path / "run"


@pytest.fixture
def core(tmp_path, runtime):
    c = sidecar.Core(tmp_path / "repo" / ".work-items", Settings(author="Ada"))
    counts = []
    c.server = SocketServer(c.dispatcher, str(c.work_items_dir), on_clients=counts.append)
    c.server.start()
    c.counts = counts
    yield c
    c.server.stop()


def connect(core, client="test"):
    return Client(core.server.socket_name, core.dispatcher.token, client=client, timeout=5)


def wait_for(cond, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_discovery_file_is_under_the_core_directory(core, runtime):
    (inst,) = discovery.instances(runtime / discovery.CORE_DIR)
    assert inst.socket == core.server.socket_name and inst.pid == os.getpid()
    assert oct(os.stat(inst.path).st_mode & 0o777) == "0o600"
    assert discovery.instances(runtime / discovery.APP_DIR) == []  # not taken for the app


def test_tools_by_initiator(core):
    with connect(core) as c:
        assert c.hello["app"] == "graphkit-core"
        user = {t["name"] for t in c.call("tools.list", initiator="user")}
        claude = {t["name"] for t in c.call("tools.list", initiator="host-agent")}
    assert {"list_work_items", "create_work_item", "add_material", "publish_view"} <= user
    assert "editor_focus" in user and "import_material" in user
    assert "import_material" not in claude  # user-only: reads files from disk
    assert "query" not in user  # graph tools stay with the app


def test_writes_are_recorded_and_announced(core):
    with connect(core, "editor") as a, connect(core, "other") as b:
        b.call("tools.list", initiator="user")  # b is authenticated and listening
        out = a.tool(
            "create_work_item",
            {"title": "Pad callers", "intent": "Find who calls Pad."},
            initiator="host-agent",
        )
        assert not out["is_error"], out
        b.call("tools.list", initiator="user")  # reads the notification that came first
        assert {
            "jsonrpc": "2.0",
            "method": "workItems.changed",
            "params": {"tool": "create_work_item"},
        } in b.notifications
    (item,) = core.store().items()
    text = item.charter.path.read_text()
    assert "Ada" in text and "Claude Code (MCP bridge)" in text


def test_agents_are_refused_what_needs_approval(core):
    with connect(core) as c:
        out = c.tool("create_work_item", {"title": "x", "intent": "y"}, initiator="agent")
    assert out["is_error"] and "approve" in out["content"]


def test_editor_focus(core):
    with connect(core) as c:
        c.call("editor.focus", work_item="2026-12-03-x-0a1b")
        got = json.loads(c.tool("editor_focus", {}, initiator="host-agent")["content"])
    assert got["selected"]["work_item"] == "2026-12-03-x-0a1b"


def test_clients_are_counted(core):
    a = connect(core)  # counted once its hello is answered
    assert wait_for(lambda: core.counts and core.counts[-1] == 1)
    a.close()
    assert wait_for(lambda: core.counts[-1] == 0)


def test_one_core_per_repository(tmp_path, runtime):
    wid = tmp_path / ".work-items"
    held = sidecar.take_lock(wid)
    assert held is not None and sidecar.take_lock(wid) is None
    held.close()
    again = sidecar.take_lock(wid)
    assert again is not None
    again.close()


def test_lifetime():
    life = sidecar.Lifetime(idle=0.1, wait=0.2, stay=False)
    life.start()
    assert life.done.wait(2)  # nobody came
    life = sidecar.Lifetime(idle=0.1, wait=0.1, stay=False)
    life.clients(1)  # came while starting
    life.start()
    assert not life.done.wait(0.3)
    life.clients(0)
    assert life.done.wait(2)
    stay = sidecar.Lifetime(idle=0.01, wait=0.01, stay=True)
    stay.start()
    stay.clients(0)
    assert not stay.done.wait(0.2)


def _start(repo, env, *extra):
    p = subprocess.Popen(
        [sys.executable, "-m", "graphkit_core.sidecar", "--directory", str(repo), *extra],
        stdout=subprocess.PIPE,
        text=True,
        env=env,
    )
    line = json.loads(p.stdout.readline())
    return p, line


def test_the_command(tmp_path, runtime):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    env = {**os.environ, "XDG_RUNTIME_DIR": str(runtime)}
    first, ready = _start(repo, env, "--idle", "0.5", "--wait", "20")
    try:
        assert not ready["already_running"]
        assert ready["work_items_dir"] == str((repo / ".work-items").resolve())
        second, again = _start(repo, env)
        assert second.wait(10) == 0  # found the first and left
        assert again["already_running"] and again["pid"] == first.pid
        inst = discovery.for_directory(repo, runtime / discovery.CORE_DIR)
        with Client(inst.socket, inst.token, timeout=5) as c:
            c.call("tools.list", initiator="user")
        assert first.wait(10) == 0  # the last client left: it stopped by itself
        assert not list((runtime / discovery.CORE_DIR).glob("*.json"))
    finally:
        if first.poll() is None:
            first.kill()


def test_stopped_by_sigterm(tmp_path, runtime):
    env = {**os.environ, "XDG_RUNTIME_DIR": str(runtime)}
    p, ready = _start(tmp_path, env, "--stay")
    threading.Event().wait(0.2)
    p.terminate()
    assert p.wait(10) == 0
    assert not os.path.exists(ready["socket"])


def test_ensure_running_starts_one_or_finds_it(tmp_path, runtime):
    store = WorkItemStore(tmp_path / ".work-items")
    store.create("Pad", author="Ada")
    inst = sidecar.ensure_running(tmp_path, store.root)
    try:
        assert inst.alive and Path(inst.work_items_dir) == store.root.resolve()
        assert sidecar.ensure_running(tmp_path, store.root).pid == inst.pid  # found, not started
        with Client(inst.socket, inst.token, timeout=5) as c:
            assert c.hello["app"] == "graphkit-core"
    finally:
        os.kill(inst.pid, signal.SIGTERM)


def test_core_stop_refuses_while_others_use_it(core):
    asked = []
    core.on_stop = asked.append
    with connect(core, client="vscode"), connect(core, client="mcp-bridge") as bridge:
        assert wait_for(lambda: core.counts and core.counts[-1] == 2)
        assert bridge.hello["code"] == core.code and len(core.code) == 16
        out = bridge.call("core.stop", client="mcp-bridge")
        assert out == {"stopping": False, "reasons": ["connected: vscode"]} and asked == []
        assert bridge.call("core.stop", client="mcp-bridge", force=True)["stopping"]
        assert asked == ["asked by mcp-bridge"]


def test_core_stop_when_alone(core):
    asked = []
    with connect(core, client="mcp-bridge") as bridge:
        assert wait_for(lambda: core.counts and core.counts[-1] == 1)
        out = bridge.call("core.stop", client="mcp-bridge")
        assert out["reasons"] == ["this core is not a process of its own"]  # no serve()
        core.on_stop = asked.append
        assert bridge.call("core.stop", client="mcp-bridge") == {"stopping": True, "reasons": []}
    assert asked == ["asked by mcp-bridge"]


def test_code_stamp_changes_with_the_files(tmp_path):
    from graphkit_core import code_stamp

    (tmp_path / "a.py").write_text("x = 1\n")
    first = code_stamp.stamp(tmp_path)
    assert code_stamp.stamp(tmp_path) == first
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.py").write_text("y = 2\n")
    assert code_stamp.stamp(tmp_path) != first
    (tmp_path / "notes.txt").write_text("not code")
    second = code_stamp.stamp(tmp_path)
    assert code_stamp.stamp(tmp_path) == second


def test_the_bridge_restarts_a_core_on_older_code(tmp_path, runtime, monkeypatch):
    import io

    from graphkit_core import code_stamp
    from graphkit_core.rpc import mcp

    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    bridge = mcp.Bridge(repo, io.StringIO())  # starts a real core

    def ask(rid, method, **params):
        return bridge.handle({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})

    def names():
        return [t["name"] for t in ask(1, "tools/list")["result"]["tools"]]

    pids = []
    try:
        assert "restart_core" not in names()  # the core runs the code on disk
        pids.append(bridge.core.pid)
        real = code_stamp.stamp()
        monkeypatch.setattr(code_stamp, "stamp", lambda root=None: "edited-since")
        assert names()[-1] == "restart_core"
        status = json.loads(
            ask(2, "tools/call", name="graphkit_status")["result"]["content"][0]["text"]
        )
        assert "restart_core" in status["core_code"]
        out = ask(3, "tools/call", name="restart_core", arguments={})["result"]
        assert not out["isError"], out
        pids.append(bridge.core.pid)
        assert pids[1] != pids[0] and not discovery._alive(pids[0])
        monkeypatch.setattr(code_stamp, "stamp", lambda root=None: real)
        assert "restart_core" not in names()
    finally:
        bridge.core.drop()
        for pid in pids:
            if discovery._alive(pid):
                os.kill(pid, signal.SIGTERM)


def test_lens_tools_read_the_sources_results(core, tmp_path, monkeypatch):
    """D26 through the core: results collections from the source config's results folders,
    verdicts written to the source's reviews folder."""
    runs = tmp_path / "runs"
    run = runs / "2026-12-06-dag-mutation"
    run.mkdir(parents=True)
    rec = {
        "uid": "freecad:c:add",
        "qname": "App::add",
        "file": "src/A.cpp",
        "line": 1,
        "end": 2,
        "answer": {"directness": "direct", "summary": "adds"},
        "problems": [],
        "provenance": {"job": "dag-mutation", "revision": "r1"},
    }
    (run / "records.jsonl").write_text(json.dumps(rec) + "\n")
    config = tmp_path / "sources.toml"
    config.write_text(
        '[sources.g]\nkind = "neo4j"\nuri = "bolt://localhost:7687"\npreset = "codegraph"\n'
        'auth_command = "echo neo4j/x"\n'
        f'results = "{runs}"\nreviews = "{tmp_path / "reviews"}"\n'
    )
    monkeypatch.setenv("QT_GRAPHKIT_APP_CONFIG", str(config))
    with connect(core) as c:
        listed = c.tool("list_lenses", {}, initiator="host-agent")
        assert json.loads(listed["content"])["results"] == [run.name]
        out = c.tool("read_result", {"run": run.name, "uid": "freecad:c:add"}, initiator="user")
        assert json.loads(out["content"])["review"] == "unreviewed"
        out = c.tool(
            "review_result",
            {"run": run.name, "uid": "freecad:c:add", "verdict": "accepted"},
            initiator="host-agent",
        )
        assert not out["is_error"], out
        refused = c.tool(
            "review_result",
            {"run": run.name, "uid": "freecad:c:add", "verdict": "rejected"},
            initiator="agent",
        )
        assert refused["is_error"]
    (written,) = (tmp_path / "reviews" / "dag-mutation").glob("*.jsonl")
    assert json.loads(written.read_text())["reviewer"] == "Ada"
