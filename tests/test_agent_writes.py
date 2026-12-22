"""Agent writes: Claude Code's writes, approved in its prompt, kept and shown in the app."""

from __future__ import annotations

import json
import os

import pytest

from graphkit_core import agent_writes, sidecar
from graphkit_core.agent_writes import AgentWrites, summary
from graphkit_core.rpc.client import Client
from graphkit_core.rpc.server import SocketServer
from graphkit_core.settings.store import Settings
from graphkit_core.work_items.driving import Driving


def test_summary_keeps_what_a_person_knows_a_write_by_and_no_bodies():
    args = {"title": "Pad  callers\\n", "body": "x" * 999, "text": "secret", "id": "w1", "n": 3}
    assert summary(args) == {"title": "Pad callers\\n"}
    assert summary({"title": "t" * 200})["title"].endswith("...")
    assert len(summary({"name": "n" * 200})["name"]) == agent_writes.CUT


def test_the_log_newest_first_with_work_item_and_driver(tmp_path):
    wid = tmp_path / ".work-items"
    (wid / "w1").mkdir(parents=True)
    w = AgentWrites(wid, tmp_path / "state")
    assert w.recent() == []
    Driving(wid).claim("w1", "Claude Code (MCP bridge) - s1", "fix it")
    w.record(w.entry("save_iteration", {"id": "w1", "body": "..."}, "Claude Code (MCP bridge)"))
    w.record(w.entry("create_work_item", {"title": "New"}, "Claude Code (MCP bridge)", "no room"))
    last, first = w.recent()
    assert last["tool"] == "create_work_item" and last["error"] == "no room"
    assert "work_item" not in last and last["args"] == {"title": "New"}
    assert first["work_item"] == "w1" and first["driver"] == "Claude Code (MCP bridge) - s1"
    assert "args" not in first  # a body is never kept
    assert w.entry("x", {"id": "../etc"}, "c").get("work_item") is None


def test_the_log_is_cut_back(tmp_path, monkeypatch):
    monkeypatch.setattr(agent_writes, "KEEP", 3)
    w = AgentWrites(tmp_path / "wi", tmp_path / "state")
    for i in range(7):
        w.record({"tool": f"t{i}"})
    assert len(w.file.read_text().splitlines()) == 3
    assert [e["tool"] for e in w.recent(2)] == ["t6", "t5"]


# ---- through the core ------------------------------------------------------------------------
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
def core(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    c = sidecar.Core(tmp_path / "repo" / ".work-items", Settings(author="Ada"), tmp_path / "st")
    c.server = SocketServer(c.dispatcher, str(c.work_items_dir))
    c.server.start()
    c.presenter = FakeApp()
    yield c
    c.server.stop()


@pytest.mark.skipif(os.name != "posix", reason="the sidecar needs Unix sockets")
def test_a_claude_code_write_is_kept_and_shown_and_others_are_not(core):
    with Client(core.server.socket_name, core.dispatcher.token, client="t", timeout=5) as c:
        out = c.tool("create_work_item", {"title": "Pad", "intent": "Why."}, initiator="host-agent")
        assert not out["is_error"]
        item = json.loads(out["content"])["id"]
        c.tool("list_work_items", {}, initiator="host-agent")  # a read: not a write
        c.tool("create_work_item", {"title": "Mine", "intent": "x"}, initiator="user")  # the person
        c.tool("claim_work_item", {"id": item, "intent": "go on"}, initiator="host-agent")
    writes = [p for m, p in core.presenter.sent if m == "present.write"]
    assert [w["tool"] for w in writes] == ["create_work_item", "claim_work_item"]
    assert writes[0]["who"] == "Claude Code (MCP bridge)" and writes[0]["args"] == {
        "title": "Pad",
        "intent": "Why.",
    }
    assert writes[1]["work_item"] == item and writes[1]["driver"].startswith("Claude Code")
    assert [e["tool"] for e in core.writes.recent()] == ["claim_work_item", "create_work_item"]


def test_a_write_as_one_line():
    e = {"who": "Claude Code (MCP bridge)", "tool": "save_iteration", "work_item": "w1"}
    assert agent_writes.line(e) == "Claude Code (MCP bridge) wrote save_iteration in w1"
    e = {"tool": "create_work_item", "args": {"title": "Pad"}, "error": "no room"}
    assert agent_writes.line(e) == 'An agent wrote create_work_item "Pad" (failed: no room)'
