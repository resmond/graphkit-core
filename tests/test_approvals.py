"""Questions that wait for the person, their words, and the kinds of messages."""

from __future__ import annotations

import json

import pytest

from graphkit_core.approvals import APPROVED, LINK_SECONDS, REFUSED, WITHDRAWN, Approvals, cut
from graphkit_core.messages import BUSY, PROBLEM, REPORT, SIGN, Messages
from graphkit_core.rpc.protocol import CANNOT_WAIT, Dispatcher, Session
from graphkit_core.tools import Later, ToolSpec, Words, when_approved, words_for
from graphkit_core.work_items.materials import Materials
from graphkit_core.work_items.store import WorkItemStore
from graphkit_core.work_items.tools import material_tools, work_item_tools

RAN: list = []
SAVE = ToolSpec(
    "save_it",
    "Saves it.",
    lambda name="": RAN.append(name) or "saved",
    {"type": "object", "properties": {"name": {"type": "string"}}, "additionalProperties": False},
    needs_approval=True,
    words=lambda a: Words(f"Save {a['name']}?", "Save it"),
)


@pytest.fixture(autouse=True)
def _nothing_ran():
    RAN.clear()


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def test_questions_are_answered_one_by_one_and_once():
    heard = []
    a = Approvals(Clock())
    a.subscribe(lambda q: heard.append((q.number, q.state)))
    args = {"name": "a"}
    one, two = a.ask(SAVE, args, "Claude"), a.ask(SAVE, {"name": "b"}, "Claude")
    args["name"] = "changed since"
    assert one.words.question == "Save a?" and one.args == {"name": "a"}  # as it was shown
    assert a.first is one and [q.number for q in a.waiting] == [1, 2]
    assert a.reply(one, True) and not a.reply(one, False)
    assert (one.state, a.first) == (APPROVED, two)
    assert a.reply(two, False) and two.state == REFUSED and a.first is None
    assert heard == [(1, "waiting"), (2, "waiting"), (1, "approved"), (2, "refused")]


def test_a_withdrawn_question_never_runs_its_action():
    a = Approvals(Clock())
    q = a.ask(SAVE, {"name": "a"}, "Claude", owner="chat")
    other = a.ask(SAVE, {"name": "b"}, "Claude", owner="link")
    out = when_approved(q.answer, lambda: RAN.append("no"))
    a.withdraw_all("chat", "stopped")
    assert q.state == WITHDRAWN and not a.reply(q, True) and not RAN
    got = []
    out.then(lambda outcome, _e: got.append(outcome))
    assert got[0].is_error and got[0].content == "stopped"
    assert a.waiting == (other,)


def test_a_question_waits_as_long_as_it_takes_unless_it_has_a_limit():
    clock = Clock()
    a = Approvals(clock)
    chat = a.ask(SAVE, {"name": "a"}, "Claude")
    link = a.ask(SAVE, {"name": "b"}, "Claude", limit=LINK_SECONDS)
    clock.now = LINK_SECONDS - 1
    a.expire()
    assert a.waiting == (chat, link)
    clock.now = LINK_SECONDS
    assert not a.reply(link, True) and link.state == WITHDRAWN  # the yes came too late
    clock.now = 1e6
    assert a.reply(chat, True)


def test_words_never_fail_and_long_details_are_cut():
    broken = ToolSpec("do_it", "", lambda: 1, needs_approval=True, words=lambda a: 1 / 0)
    w = words_for(broken, {"file": "a.py"})
    assert w.question == "Run \u201cdo it\u201d?" and w.details == ("File: a.py",)
    assert cut("short") == ("short", False)
    line, more = cut("x" * 400)
    assert more and len(line) == 300


def test_the_words_of_work_items_name_them_by_title(tmp_path):
    store = WorkItemStore(tmp_path)
    item = store.create("Surfaces", "## Intent\nx\n", "me").item_id
    store.add_iteration(item, "one", "me", None, None)
    tools = {t.name: t for t in work_item_tools(lambda: store)}
    tools |= {t.name: t for t in material_tools(lambda: Materials(tmp_path))}

    def asked(name, **args):
        w = words_for(tools[name], args)
        return w.question, w.yes

    assert asked("save_iteration", id=item, body="b") == (
        "Save iteration 2 of \u201cSurfaces\u201d?",
        "Save iteration 2",
    )
    assert asked("create_work_item", title="New", intent="i")[1] == "Create the work item"
    assert "\u201cSurfaces\u201d" in asked("revise_charter", id=item, body="b")[0]
    q = asked("add_material", id=item, title="T", text="t", type="log", summary="s")[0]
    assert q == "Keep \u201cT\u201d as a material of \u201cSurfaces\u201d?"
    assert "2 materials" in asked("annotate_materials", id=item, changes=[{"material": "a"}] * 2)[0]
    assert "\u201cn.txt\u201d" in asked("import_material", id=item, path="/x/n.txt")[0]


# ---- over the link ---------------------------------------------------------------------------
class Link:
    def __init__(self) -> None:
        self.approvals, self.replies, self.called = Approvals(Clock()), [], []
        self.d = Dispatcher(
            "t",
            lambda: [SAVE],
            offered=lambda spec, who: True,
            approver=lambda spec, args: self.approvals.ask(spec, args, "Claude").answer,
            called=lambda name, args, out, who: self.called.append(out.content),
        )
        self.s = Session(authenticated=True)

    def send(self, method, rid=None, wait=True, **params):
        msg = {"jsonrpc": "2.0", "method": method, "params": params}
        line = json.dumps(msg | ({"id": rid} if rid is not None else {}))
        later = (lambda r: self.replies.append(json.loads(r))) if wait else None
        out = self.d.handle(self.s, line, later)
        return json.loads(out) if out else None


def test_a_call_over_the_link_gets_its_reply_when_the_person_answers():
    link = Link()
    assert link.send("tools.call", 7, name="save_it", args={"name": "a"}) is None
    assert not link.replies and not RAN and not link.called
    link.approvals.reply(link.approvals.first, True)
    assert RAN == ["a"] and link.called == ["saved"]
    assert link.replies == [
        {"jsonrpc": "2.0", "id": 7, "result": {"content": "saved", "is_error": False}}
    ]
    link.send("tools.call", 8, name="save_it", args={"name": "b"})
    link.approvals.reply(link.approvals.first, False)
    assert RAN == ["a"] and "did not approve" in link.replies[1]["result"]["content"]


def test_a_client_that_gives_up_or_leaves_takes_its_question_along():
    link = Link()
    link.send("tools.call", 1, name="save_it", args={"name": "a"})
    link.send("tools.call", 2, name="save_it", args={"name": "b"})
    first, second = link.approvals.waiting
    link.send("tools.withdraw", id=1)
    assert first.state == WITHDRAWN and link.approvals.waiting == (second,)
    link.d.left(link.s)
    assert second.state == WITHDRAWN and not link.approvals.waiting
    assert not link.approvals.reply(first, True) and not RAN


def test_a_connection_that_cannot_wait_is_refused_and_a_wrong_call_is_not_asked():
    link = Link()
    out = link.send("tools.call", 1, wait=False, name="save_it", args={"name": "a"})
    assert out["result"] == {"content": CANNOT_WAIT, "is_error": True}
    assert not link.approvals.waiting and not RAN
    out = link.send("tools.call", 2, name="save_it", args={"nme": "a"})
    assert "INVALID_INPUT" in out["result"]["content"] and link.approvals._count == 1


def test_a_client_that_runs_out_of_time_says_so(tmp_path):
    import socket
    import threading

    from graphkit_core.rpc.client import Client

    path, lines = str(tmp_path / "s"), []
    srv = socket.socket(socket.AF_UNIX)
    srv.bind(path)
    srv.listen()

    def serve():
        conn, _ = srv.accept()
        with conn, conn.makefile("rwb") as f:
            f.readline()
            f.write(b'{"jsonrpc": "2.0", "id": 1, "result": {}}\n')
            f.flush()
            lines.extend(json.loads(f.readline()) for _ in range(2))

    t = threading.Thread(target=serve)
    t.start()
    with Client(path, "t", timeout=0.2) as c, pytest.raises(TimeoutError):
        c.tool("save_it", {"name": "a"}, "agent")
    t.join(5)
    srv.close()
    assert lines[1] == {"jsonrpc": "2.0", "method": "tools.withdraw", "params": {"id": 2}}


def test_a_later_result_after_a_yes_is_waited_for_too():
    slow, answer, got = Later(), Later(), []
    out = when_approved(answer, lambda: slow)
    out.then(lambda outcome, _e: got.append(outcome))
    answer.resolve(True)
    assert not got
    slow.resolve("done")
    assert got == ["done"]


# ---- messages ----------------------------------------------------------------------------------
def test_a_problem_stays_and_a_report_only_passes_in_front_of_it():
    clock = Clock()
    m = Messages(clock)
    m.say(PROBLEM, "Perspective: no such file", about="perspective")
    m.say(REPORT, "Saved")
    assert m.now().text == "Saved" and m.wait() == 10
    clock.now = 10
    assert m.now().shown == f"{SIGN} Perspective: no such file" and m.wait() is None
    clock.now = 3600
    assert m.now().kind == PROBLEM
    m.say(PROBLEM, "Newer")
    m.dismiss()
    assert m.now() is None


def test_the_next_success_of_the_same_action_ends_its_problem():
    m = Messages(Clock())
    m.say(PROBLEM, "Lens: broken", about="lens")
    m.say(REPORT, "Saved", about="perspective", seconds=1)
    m.dismiss()
    assert m.now().text == "Lens: broken"
    m.say(BUSY, "Reading...", about="lens")
    assert m.now().kind == BUSY and m.wait() is None
    m.dismiss()
    assert m.now() is None
