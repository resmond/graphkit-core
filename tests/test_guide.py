"""Guided display: the rules, on a display that only remembers what it was told."""

import json

import pytest

from graphkit_core.guide import (
    DRIVING,
    IDLE,
    IDLE_SECONDS,
    OFFERED,
    PAUSED,
    STOPPED,
    Guide,
    GuideError,
    Target,
    guide_tools,
)
from graphkit_core.marks import Marks
from graphkit_core.rpc.protocol import Dispatcher, Session
from graphkit_core.tools import DirectTools, Later, ToolSpec, run_handler


class FakeDisplay:
    def __init__(self):
        self.all = {
            t.name: t
            for t in (
                Target("lenses.show", "Show in view", safe=True),
                Target("lenses.accept", "Accept"),
                Target("panel.lenses", "Lenses", safe=True, checked=False),
                Target("lenses.refresh", "Refresh", safe=True, enabled=False),
                Target("lenses.hidden", "Hidden", safe=True, visible=False, note="panel closed"),
            )
        }
        self.slow = False
        self.arrive = None
        self.pressed, self.markers, self.said, self.timers, self.watched = [], [], [], [], {}
        self.answer = None
        self.cleared = 0
        self.pressed_by = []

    def targets(self, within="", limit=100):
        return [t for n, t in self.all.items() if n.startswith(within)][:limit]

    def target(self, name):
        return self.all.get(name)

    def move_to(self, name, arrived):
        self.arrive = arrived
        if not self.slow:
            arrived()

    def halt(self):
        self.arrive = None

    def press(self, name, by="hand"):
        self.pressed.append(name)
        self.pressed_by.append(by)

    def callout(self, text, at, choices, reply, answer, question="", keep=()):
        self.said.append((text, at, tuple(choices), reply))
        self.answer, self.question, self.keep = answer, question, tuple(keep)

    def show_cues(self, begun):
        self.cued = [cue.say for cue in begun]

    def settle(self, said):
        pass

    def watch(self, name, pressed):
        self.watched[name] = pressed
        return lambda: self.watched.pop(name)

    def marker(self, state, title):
        self.markers.append((state, title))

    def after(self, seconds, call):
        entry = [seconds, call]
        self.timers.append(entry)
        return lambda: entry in self.timers and self.timers.remove(entry)

    def fire(self, seconds):
        for entry in [e for e in self.timers if e[0] == seconds]:
            self.timers.remove(entry)
            entry[1]()

    def picture(self, max_side):
        return b"png"

    def about(self, name):
        return {"target": name, "kind": self.all[name].kind, "text": ""}

    def clear(self):
        self.cleared += 1


def result(later):
    got = []
    if not isinstance(later, Later):
        return later, False
    later.then(lambda value, error: got.append((value, error)))
    return got[0] if got else None


@pytest.fixture
def shown():
    return FakeDisplay()


@pytest.fixture
def guide(shown):
    g = Guide(shown)
    g.start("Lenses", "how they work")
    shown.answer("choice", "Start")
    assert g.state == DRIVING
    return g


def test_nothing_happens_before_the_person_presses_start(shown):
    g = Guide(shown)
    with pytest.raises(GuideError, match="guide_start"):
        g.press("lenses.show")
    later = g.start("Lenses")
    assert g.state == OFFERED and result(later) is None and not shown.markers
    with pytest.raises(GuideError):
        g.point("lenses.show")
    shown.answer("choice", "Not now")
    assert result(later) == ({"started": False, "answer": "Not now"}, False)
    assert g.state == IDLE


def test_a_target_is_the_persons_unless_it_is_registered_safe(guide, shown):
    with pytest.raises(GuideError, match="only the person"):
        guide.press("lenses.accept")
    assert result(guide.point("lenses.accept", "This saves your verdict."))[0] == {
        "at": "lenses.accept"
    }
    assert result(guide.press("lenses.show"))[0]["pressed"]
    assert shown.pressed == ["lenses.show"] and shown.pressed_by == ["agent"]


@pytest.mark.parametrize(
    "name, why", [("lenses.refresh", "greyed"), ("lenses.hidden", "panel closed"), ("x", "no targ")]
)
def test_press_says_why_not(guide, shown, name, why):
    with pytest.raises(GuideError, match=why):
        guide.press(name)
    assert not shown.pressed


def test_want_does_not_toggle_what_is_already_so(guide, shown):
    assert result(guide.press("panel.lenses", "off"))[0]["already"] == "off"
    assert not shown.pressed
    assert result(guide.press("panel.lenses", "on"))[0]["pressed"]


def test_a_click_on_the_way_pauses_and_the_press_does_not_happen(guide, shown):
    shown.slow = True
    later = guide.press("lenses.show")
    arrive = shown.arrive
    guide.person_acted()
    assert guide.state == PAUSED and result(later)[1]  # an error, in words
    arrive()  # a late arrival does nothing
    assert not shown.pressed
    with pytest.raises(GuideError, match="Paused"):
        guide.point("lenses.show")
    waits = guide.answer()
    guide.carry_on()
    assert result(waits) == ({"carry_on": True}, False) and guide.state == DRIVING


def test_press_checks_again_on_arrival(guide, shown):
    shown.slow = True
    later = guide.press("lenses.show")
    shown.all["lenses.show"] = Target("lenses.show", "Show", safe=True, enabled=False)
    shown.arrive()
    assert result(later)[1] and not shown.pressed


def test_an_open_question_is_the_persons_turn(guide, shown):
    later = guide.ask("Press Accept if you agree.", "lenses.accept", until_pressed=True)
    guide.person_acted()  # using the window now does not pause it
    assert guide.state == DRIVING and result(later) is None
    with pytest.raises(GuideError, match="turn"):
        guide.press("lenses.show")
    shown.watched["lenses.accept"]()
    assert result(later) == ({"pressed": "lenses.accept"}, False) and not shown.watched


def test_an_answer_after_the_time_limit_is_kept(guide, shown):
    later = guide.ask("Clear so far?", choices=["Yes", "No"], wait=20)
    shown.fire(20)
    assert result(later)[0]["waiting"] and guide._open
    shown.answer("choice", "Yes")
    assert guide.answer() == {"answer": "Yes"}
    assert guide.answer() == {"answer": "Yes"}  # a dropped connection can ask again


def test_stop_ends_the_wait_and_keeps_agents_out_of_the_view(guide, shown):
    show = ToolSpec("show", "", lambda: None, effect="view")
    node = ToolSpec("node", "", lambda: None)
    assert guide.refuse(show, "host-agent") == ""
    later = guide.ask("?")
    guide.stop()
    assert guide.state == STOPPED and result(later)[0]["stopped"]
    assert "stopped" in guide.refuse(show, "host-agent")
    assert guide.refuse(node, "host-agent") == "" and guide.refuse(show, "user") == ""
    guide.start("Again")
    shown.answer("choice", "Not now")
    assert guide.state == STOPPED  # still stopped
    guide.start("Again")
    shown.answer("choice", "Start")
    assert guide.refuse(show, "host-agent") == ""


def test_stop_on_the_way_halts_the_pointer(guide, shown):
    shown.slow = True
    later = guide.press("lenses.show")
    guide.stop()
    assert result(later)[1] and shown.arrive is None and not shown.pressed


def test_an_abandoned_guide_ends_but_an_open_question_stays(guide, shown):
    guide.ask("Still there?")
    shown.fire(IDLE_SECONDS)
    assert guide.state == DRIVING
    shown.answer("choice", "Next")
    shown.fire(IDLE_SECONDS)
    assert guide.state == IDLE


@pytest.mark.parametrize("choices", [["a", "a"], list("abcdef"), [""], ["x" * 41]])
def test_bad_choices(guide, choices):
    with pytest.raises(GuideError):
        guide.ask("?", choices=choices)


def test_no_guide_tool_writes_and_the_reading_ones_say_so(guide):
    specs = {s.name: s for s in guide_tools(guide)}
    assert {s.side_effect for s in specs.values()} == {"read", "view"}
    tools = DirectTools(specs.values())
    out = json.loads(tools.call("guide_targets", {"within": "lenses."}).content)
    assert out["targets"][1] == {
        "target": "lenses.accept",
        "title": "Accept",
        "kind": "button",
        "person_only": True,
    }
    assert tools.call("guide_look", {}).images


# ---- replies that come later, over the link ----------------------------------------------


def call(d, session, name, args, rid, later=None):
    msg = {"jsonrpc": "2.0", "id": rid, "method": "tools.call"}
    msg["params"] = {"name": name, "args": args, "initiator": "host-agent"}
    return d.handle(session, json.dumps(msg), later)


def test_the_link_replies_when_the_person_answers(guide, shown):
    d = Dispatcher("t", lambda: guide_tools(guide), lambda s, i: True, refuse=guide.refuse)
    session, sent = Session(authenticated=True), []
    assert call(d, session, "guide_ask", {"text": "Ok?"}, 7, sent.append) is None
    other = json.loads(call(d, session, "guide_targets", {}, 8, sent.append))
    assert other["id"] == 8 and not sent  # other requests are answered meanwhile
    shown.answer("reply", "why 46?")
    reply = json.loads(sent[0])
    assert reply["id"] == 7 and json.loads(reply["result"]["content"]) == {"reply": "why 46?"}


def test_a_transport_that_cannot_wait_hears_how_to_ask_again(guide):
    d = Dispatcher("t", lambda: guide_tools(guide), lambda s, i: True)
    out = json.loads(call(d, Session(authenticated=True), "guide_ask", {"text": "Ok?"}, 1))
    assert "guide_answer" in out["result"]["content"] and not out["result"]["is_error"]


def test_a_later_that_is_already_there_is_a_plain_result():
    done = Later()
    done.resolve({"x": 1})
    assert run_handler(ToolSpec("t", "", lambda: done), {}).content == '{"x": 1}'


# ---- marks -------------------------------------------------------------------------------


def test_a_marks_number_never_changes_its_meaning():
    changes = []
    marks = Marks()
    marks.on_change = lambda: changes.append(len(marks))
    assert marks.toggle("a", "A").number == 1 and marks.toggle("b", "B").number == 2
    assert marks.toggle("a", "A") is None  # taken away
    assert marks.toggle("a", "A").number == 3 and marks.get(2).target == "b"
    marks.clear()
    assert marks.toggle("b", "B").number == 1 and changes == [1, 2, 1, 2, 0, 1]


def test_the_agent_reads_marks_without_a_guide_and_marks_only_within_one(shown):
    g = Guide(shown)
    g.marks.add("lenses.show", "Show in view")
    assert g.marked()["marks"] == [
        {"mark": 1, "title": "Show in view", "by": "person"}
        | {"target": "lenses.show", "kind": "button"}
    ]
    with pytest.raises(GuideError):
        g.mark("lenses.accept")
    g.start("x")
    shown.answer("choice", "Start")
    assert g.mark("lenses.accept")["mark"] == 2
    g.stop()
    assert [m.number for m in g.marks] == [1]  # the person's stays


# ---- speaking, listening, selecting (graphkit_core.talk) ---------------------------------------
class FakeVoice:
    name, settings = "fake", {}

    def __init__(self):
        self.said, self.stops = [], 0

    def available(self):
        return ""

    def speak(self, text, done):
        self.said.append(text)

    def stop(self):
        self.stops += 1


@pytest.fixture
def voice(guide):
    guide.talk.voice = FakeVoice()
    guide.talk.choose("speaking", "on")
    return guide.talk.voice


def reading(guide):
    return guide.talk.row("speaking").activity == "talking"


def test_callouts_are_read_and_stop_when_the_next_step_comes(guide, shown, voice):
    guide.point("lenses.show", "Press `lenses.show`.")
    guide.point(text="Now #2", spoken="Now the second one.")
    assert voice.said == ["Press lenses show.", "Now the second one."]
    shown.slow = True
    guide.press("lenses.show")  # the pointer leaves, and the callout with it
    assert not reading(guide) and voice.stops == 2


def test_a_question_is_read_without_its_choices_until_it_is_answered(guide, shown, voice):
    guide.ask("Follow?", choices=["Yes", "No"])
    assert voice.said == ["Follow?"] and reading(guide)
    shown.answer("choice", "Yes")
    assert not reading(guide)


def test_the_offer_to_start_is_read_too(shown):
    g = Guide(shown)
    g.talk.voice = voice = FakeVoice()
    g.talk.choose("speaking", "on")
    g.start("Lenses", spoken="May I show you the lenses?")
    assert voice.said == ["May I show you the lenses?"]
    shown.answer("choice", "Not now")
    assert not reading(g)


def test_stop_silences_at_once_and_ends_listening_and_the_agents_end_only_silences(guide, voice):
    guide.talk.choose("listening", "on")
    guide.point(text="A long story.")
    guide.finish()
    assert not reading(guide) and guide.talk.row("listening").choice == "on"
    guide.start("Again")
    guide.display.answer("choice", "Start")
    guide.point(text="A long story.")
    guide.stop()
    assert not reading(guide)
    assert [r.choice for r in guide.talk.rows()] == ["on", "off", "off"]


def test_spoken_needs_a_text_that_is_shown(guide):
    with pytest.raises(GuideError, match="spoken goes with a text"):
        guide.point("lenses.show", spoken="Not on the screen.")


def test_an_agent_sees_the_three_rows_and_has_no_tool_to_change_them(guide, voice):
    talk = guide.describe()["talk"]
    assert talk["speaking"] == {"choice": "on", "activity": "idle", "detail": "summary"}
    assert talk["listening"]["not_ready"] == "no recogniser yet"
    for spec in guide_tools(guide):
        assert not {"speaking", "listening", "selecting", "choice"} & set(
            spec.schema["properties"]
        ), spec.name


def test_an_agent_is_told_when_the_person_scrolled_its_target_away(guide, shown):
    shown.all["code:lines=12"] = Target("code:lines=12", "line 12 of f", "line", away=True)
    out, error = result(guide.point("code:lines=12", "here"))
    assert not error and out["in_view"] is False and "scrolled" in out["note"]


def test_a_question_can_wait_for_the_verdict_itself(guide, shown):
    later = guide.ask("Judge it when you are ready.", "lenses.accept", until_verdict=True)
    assert shown.said[-1][2] == ()  # no Done button
    guide.person_acted()
    assert guide.state == DRIVING and not later.done
    guide.verdict_given({"verdict": "approved", "subject": "demo"})
    assert later.done
    guide.verdict_given({"verdict": "commented", "subject": "demo"})  # nobody waits for it
    assert guide.answer() == {"verdict": "approved", "subject": "demo"}
    guide.ask("More?", choices=["Yes"])
    guide.verdict_given({"verdict": "approved", "subject": "demo"})  # not what was asked
    assert guide.describe()["question_open"]


def test_a_question_about_the_review_ends_when_the_person_goes_elsewhere_in_it(guide, shown):
    at = {"order": "change first", "step": "Change", "next": "Reason"}
    guide.review = lambda: at
    shown.all["review.next"] = Target("review.next", "Next", safe=True)
    later = guide.ask("Press Next.", "review.next", until_pressed=True)
    guide.review_moved()  # the press itself moves the review first
    shown.watched["review.next"]()
    shown.fire(0)
    assert result(later) == ({"pressed": "review.next", "review": at}, False)
    later = guide.ask("Press Next.", "review.next", until_pressed=True)
    at["step"] = "Doubt"
    guide.review_moved()
    assert not later.done
    shown.fire(0)
    assert later.done and guide.answer() == {"moved": at}
    assert guide.state == DRIVING and not shown.watched
    later = guide.ask("Press it.", "lenses.show", until_pressed=True)
    guide.review_moved()  # not about the review
    shown.fire(0)
    assert not later.done and guide.describe()["review"]["step"] == "Doubt"
