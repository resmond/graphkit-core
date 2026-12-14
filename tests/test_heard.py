"""Who gets what the person says with Go (qt-graphkit D51)."""

import pytest
from test_guide import FakeDisplay

from graphkit_core.guide import Guide, guide_tools
from graphkit_core.heard import KEPT, LATELY, NOBODY, Outlet, called
from graphkit_core.marks import AGENT


class Display(FakeDisplay):
    """Its timers can be run and cancelled."""

    def after(self, seconds, call):
        item = (seconds, call)
        self.timers.append(item)
        return lambda: item in self.timers and self.timers.remove(item)

    def run(self, seconds):
        (item,) = [t for t in self.timers if t[0] == seconds]
        self.timers.remove(item)
        item[1]()


@pytest.fixture
def display():
    return Display()


@pytest.fixture
def guide(display):
    g = Guide(display)
    g.heard.caller = lambda: ("link", "claude-code")
    return g


@pytest.fixture
def copied():
    return []


@pytest.fixture
def outlet(guide, display, copied):
    return Outlet(guide, lambda: display.words, lambda t: display.answer("reply", t), copied.append)


def result(later):
    got = []
    later.then(lambda r, e: got.append((r, e)))
    return got[0][0] if got else None


def test_nobody_listens_so_it_is_copied_and_not_kept(guide, outlet, copied, display):
    display.words = False
    assert outlet.aim == "Go copies it."
    assert outlet.send("one") == ("clipboard", NOBODY) and copied == ["one"]
    assert outlet.status == ""
    assert result(guide.hear(5)) is None  # they were told that nobody got it


def test_a_waiting_agent_gets_it_with_the_marks_and_the_view(guide, outlet, copied, display):
    display.words = False
    guide.marks.add("lenses.show", "Show")
    guide.marks.add("lenses.list", "Mine", AGENT)
    guide.view = lambda: {"shows": "graph"}
    later = guide.hear(5)
    assert outlet.aim == "Claude is listening."
    assert outlet.send("one") == ("Claude", "") and not copied
    got = result(later)
    assert got["said"] == "one" and got["view"] == {"shows": "graph"} and got["time"]
    assert got["marks"] == [{"number": 1, "target": "lenses.show", "title": "Show"}]
    assert outlet.status == "Sent to Claude, waiting for an answer"
    guide.start("Look")  # an offer is an answer
    assert outlet.status == ""


def test_shortly_after_a_call_it_still_listens_and_sentences_are_kept(guide, outlet, display):
    display.words = False
    later = guide.hear(5)
    display.run(5)
    assert result(later)["waiting"] is True and guide.heard.listening
    for n in range(KEPT + 2):
        outlet.send(str(n))
    got = result(guide.hear(5))
    assert (got["said"], got["more"]) == ("2", KEPT - 1)  # the oldest went
    display.run(LATELY)
    assert not guide.heard.listening and outlet.aim == "Go copies it."
    assert outlet.status == "Claude is not listening any more. Your sentence waits."
    for _ in range(KEPT - 1):
        got = result(guide.hear(5))
    assert got["said"] == str(KEPT + 1) and "more" not in got
    assert outlet.status.startswith("Sent")
    guide.hear(5)  # it listens on: that was dealt with
    assert outlet.status == ""


def test_an_open_question_comes_first(guide, outlet, display, copied):
    later = guide.hear(5)
    guide.start("Look")
    display.answer("choice", "Start")
    asked = guide.ask("Which?", reply=True, wait=9)
    display.words = True
    assert outlet.aim == "Go answers the question."
    assert outlet.send("the first") == ("question", "Answered")
    assert result(asked) == {"reply": "the first"} and result(later) is None
    assert outlet.aim == "Claude is listening."


def test_a_closed_connection_listens_no_more_and_a_newer_call_replaces_one(guide, display):
    first, second = guide.hear(5), guide.hear(5)
    assert result(first)["waiting"] and result(second) is None
    guide.heard.left("another")
    assert guide.heard.listening
    guide.heard.left("link")
    assert not guide.heard.listening and not display.timers and not guide.tell("one")


def test_it_only_reads_and_works_after_stop(guide, display):
    spec = next(s for s in guide_tools(guide) if s.name == "guide_heard")
    assert spec.side_effect == "read" and not guide.refuse(spec, "agent")
    guide.start("Look")
    guide.stop()
    later = spec.handler(wait=5)
    assert guide.tell("one") and result(later)["said"] == "one" and guide.state == "stopped"


def test_names_for_the_person():
    assert called("claude-code", "An agent") == "Claude"
    assert called(" ", "An agent") == "An agent"
    assert called("Some\n  editor" + "x" * 50, "") == ("Some editor" + "x" * 50)[:30]
