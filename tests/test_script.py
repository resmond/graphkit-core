"""A guide script: its file, a guide that follows it for a person, and the same as a test."""

import json

import pytest
from test_guide import FakeDisplay, call

from graphkit_core.guide import DRIVING, IDLE, NEXT, PAUSED, STOPPED, Guide, Target, guide_tools
from graphkit_core.rpc.protocol import Dispatcher, Session
from graphkit_core.sequence import AHEAD, DONE, FAILED, NOT_CHECKED, NOW, PASSED
from graphkit_core.sequence.advance import CONTINUOUS
from graphkit_core.sequence.run import BACK, LEAVE, SETTLE, TRIES, ScriptRun
from graphkit_core.sequence.script import ScriptError, load_script, read_script, script_files
from graphkit_core.speaking_box.referred import Also, Around
from graphkit_core.tools import ToolSpec

ALSO = '{ target = "a", says = "b" }'
SCRIPT = """
kind = "guide script"
title = "Show it"
about = "A short tour."

[[step]]
name = "open"
title = "Open the lenses"
key = true
press = ["panel.lenses"]
target = "lenses.show"
text = "Here they are."
spoken = "Here they are."
[step.expect]
open = ["lenses"]
shown = ["lenses.show"]
gone = ["lenses.hidden"]

[[step]]
name = "try"
title = "Try it"
target = "lenses.show"
question = "Press it."
wait = "press"
[step.expect]
step = "Change"

[[step]]
name = "judge"
title = "Judge it"
text = "It is yours."
wait = "verdict"
test_press = "review.approve"
[step.expect]
verdict = "approved"

[[step]]
name = "bye"
title = "The end"
text = "Thank you."
"""


class Window(FakeDisplay):
    """A display whose panel opens when it is pressed, and whose time passes when asked."""

    def press(self, name, by="hand"):
        super().press(name, by)
        if name == "panel.lenses":
            self.all[name] = Target(name, "Lenses", safe=True, checked=True)

    def settle(self, said):
        self.settled = said

    def wait(self, times=1):
        for _ in range(times):
            self.fire(SETTLE)


class StandIn:
    """The test's person."""

    def __init__(self, window, guide):
        self.window, self.guide, self.acted = window, guide, []

    def start(self):
        self.window.answer("choice", "Start")

    def ready(self):
        return True

    def act(self, step):
        self.acted.append(step.name)
        if step.wait == "press":
            self.window.watched[step.target]()
        elif step.wait == "verdict":
            self.guide.verdict_given({"verdict": step.test_press.partition(".")[2] + "d"})
        else:
            self.window.answer("choice", NEXT)


@pytest.fixture
def window():
    return Window()


@pytest.fixture
def guide(window):
    g = Guide(window)
    g.review = lambda: {"step": "Change", "order": "change first"}
    return g


def states(run):
    return [m.state for m in run.strip().marks]


def test_presented_step_by_step(window, guide):
    run = ScriptRun(read_script(SCRIPT), guide)
    assert run.notes().title == "Show it" and run.strip().can_next
    run.next()
    assert guide.state == "offered" and "main window" in run.notes().waits
    assert run.notes().do == "Press Start in the main window"
    assert window.said[-1][0].startswith("A script would like")
    assert "A short tour." in window.said[-1][0] and not run.strip().can_next
    run.next()  # only the person's Start, in their window, lets it begin
    assert guide.state == "offered" and not window.pressed
    window.answer("choice", "Start")
    assert window.pressed == ["panel.lenses"] and run.notes().title == "Open the lenses"
    assert window.pressed_by == ["script"]  # a script's press is no agent's (D90)
    window.wait()
    assert window.said[-1][:3] == ("Here they are.", "lenses.show", (NEXT,))
    window.answer("choice", NEXT)  # in the main window
    assert run.cursor.at == "try" and states(run) == [DONE, NOW, AHEAD, AHEAD]
    assert run.notes().waits == "A press on: Show in view"
    assert run.notes().do == "Click Show in view"
    marks = {m.key: m.waits for m in run.strip().marks}
    assert marks[run.cursor.at] and marks["judge"] and not all(marks.values())
    window.watched["lenses.show"]()  # the person does what is asked
    assert run.cursor.at == "judge" and "verdict" in run.notes().waits
    run.next()  # the presenter skips it: it was not done
    assert states(run) == [DONE, DONE, AHEAD, NOW] and run.strip().next_says == "Finish"
    run.next()
    assert guide.state == IDLE and run.ended == "Finished" and not run.results
    assert states(run) == [DONE, DONE, AHEAD, DONE]  # Next was all the last one waited for
    run.start()
    assert not run.ended and states(run) == [AHEAD] * 4


def test_back_to_an_earlier_step_gets_there_by_itself(window, guide):
    run = ScriptRun(read_script(SCRIPT), guide)
    run.end()
    window.answer("choice", "Start")
    assert run.cursor.at == "bye" and guide.asking
    run.go("open")
    window.wait()
    assert window.said[-1][1] == "lenses.show" and window.pressed == ["panel.lenses"]
    run.go("open")  # it is open now: it is not pressed shut
    window.wait()
    assert window.pressed == ["panel.lenses"]
    run.start()
    assert not guide.asking and guide.state == DRIVING and window.settled == ""


def test_not_now_stop_and_a_pause(window, guide):
    run = ScriptRun(read_script(SCRIPT), guide)
    run.next()
    window.answer("choice", "Not now")
    assert not run.running and "not accepted" in run.notes().problem and guide.state == IDLE
    run.next()
    window.slow = True
    window.answer("choice", "Start")
    guide.person_acted()  # while the pointer is on its way
    window.wait()
    assert guide.state == PAUSED and "Paused" in run.notes().waits
    assert run.notes().do == "Carry on in the main window" and not run.notes().coming
    window.slow = False
    guide.carry_on()
    window.wait()
    assert guide.asking and run.cursor.at == "open"
    guide.stop()
    assert guide.state == STOPPED and run.ended == "Stopped" and not run.running


def test_the_time_limit_and_another_caller_do_not_end_it(window, guide):
    run = ScriptRun(read_script(SCRIPT), guide)
    run.next()
    window.answer("choice", "Start")
    window.wait()
    guide.answer(1)  # an agent asks for the same answer
    window.wait()
    window.fire(300)
    window.wait()
    window.answer("choice", NEXT)
    assert run.cursor.at == "try"


@pytest.mark.parametrize("name", ["lenses.accept", "lenses.refresh", "no.such"])
def test_it_can_do_no_more_than_a_guide(window, guide, name):
    text = SCRIPT.replace('press = ["panel.lenses"]', f'press = ["{name}"]')
    run = ScriptRun(read_script(text), guide)
    run.next()
    window.answer("choice", "Start")
    window.wait(TRIES)  # it might still come
    assert name in run.notes().problem and not window.pressed
    assert not run.notes().coming and not run.notes().do  # its words never come: one may go on
    assert "cannot be shown" in window.said[-1][0] and window.said[-1][2] == (NEXT, LEAVE)
    run.next()
    assert not run.done  # it was not shown
    assert run.cursor.at == "try" and not run.problem


def test_the_same_script_as_a_test(window, guide):
    tester = StandIn(window, guide)
    run = ScriptRun(read_script(SCRIPT), guide, tester)
    run.next()
    window.wait(10)
    assert tester.acted == ["open", "try", "judge", "bye"] and run.ended == "Finished"
    assert [m.result for m in run.strip().marks] == [PASSED, PASSED, PASSED, NOT_CHECKED]
    assert run.strip().says == "Finished: 3 passed, 1 not checked"


def test_a_failed_step_says_why_and_the_test_goes_on(window, guide):
    text = SCRIPT.replace('step = "Change"', 'step = "Doubt"').replace(
        'verdict = "approved"', 'closed = ["lenses"]\nshown = ["lenses.hidden"]\nopen = ["nothing"]'
    )
    run = ScriptRun(read_script(text), guide, StandIn(window, guide))
    run.next()
    window.wait(3 * TRIES)
    assert [m.result for m in run.strip().marks] == [PASSED, FAILED, FAILED, NOT_CHECKED]
    assert "is Change, not Doubt" in run.results["try"].why
    why = run.results["judge"].why
    assert "panel lenses is open" in why and "lenses.hidden is not on" in why
    assert "no panel nothing" in why and run.report()[1].startswith("failed")


def test_a_step_that_cannot_be_shown_fails(window, guide):
    run = ScriptRun(
        read_script(SCRIPT.replace('target = "lenses.show"', 'target = "lenses.hidden"', 1)),
        guide,
        StandIn(window, guide),
    )
    run.next()
    window.wait(10 + TRIES)
    assert run.results["open"].state == FAILED and "panel closed" in run.results["open"].why
    assert run.results["judge"].state == PASSED


def test_a_hidden_panel_is_brought_up_by_the_guide(window, guide):
    """The guide opens what holds a step's target (2026-12-19): only what is shown changes."""
    asked = []

    def reveal(name):
        asked.append(name)
        window.all[name] = Target(name, "Hidden", safe=True)  # the panel came up
        return True

    window.reveal = reveal
    run = ScriptRun(
        read_script(SCRIPT.replace('target = "lenses.show"', 'target = "lenses.hidden"', 1)),
        guide,
        StandIn(window, guide),
    )
    run.next()
    window.wait(10 + TRIES)
    assert asked == ["lenses.hidden"]
    assert any(at == "lenses.hidden" for _text, at, *_ in window.said)  # pointed at, not failed
    assert "panel closed" not in run.results["open"].why


@pytest.mark.parametrize(
    ("old", "new", "says"),
    [
        ('kind = "guide script"', 'kind = "change"', "kind"),
        ('name = "try"', 'name = "open"', "the name open"),
        ('name = "try"', 'name = "Try it"', "small letters"),
        ('title = "Try it"', "", "title is missing"),
        ('question = "Press it."', "", "text is missing"),
        ('wait = "press"', 'wait = "a while"', "wait is one of"),
        ('wait = "verdict"', 'wait = "press"', "needs the target"),
        ('wait = "verdict"', 'spoken_question = "Well?"', "goes with a question"),
        ('wait = "verdict"', 'scope = "graph"', "a list of names"),
        ('wait = "verdict"', 'also = ["graph"]', "also is a list"),
        ('wait = "verdict"', 'also = [{ target = "a" }]', "says is missing"),
        ('wait = "verdict"', f"also = [{ALSO[:-2]}, kind = 1 }}]", "kind is one of"),
        ('wait = "verdict"', f'also = [{ALSO}, {ALSO[:-2]}, kind = "instead" }}]', "alone"),
        ('wait = "verdict"', f"also = [{', '.join(4 * [ALSO])}]", "at most 3 targets"),
        ('wait = "verdict"', "dim = 0.9", "a number from 0"),
        ('press = ["panel.lenses"]', 'press = "panel.lenses"', "a list of names"),
        ('text = "Thank you."', 'text = "Thank you."\nrun = "rm"', "run is not known"),
        ('verdict = "approved"', 'mood = "good"', "mood is not known"),
        ("key = true", 'key = "yes"', "true or false"),
        ('text = "Thank you."', f'text = "{"x" * 700}"', "at most 600"),
        ("[[step]]", "[[step", "line"),
    ],
)
def test_a_wrong_script_says_what_is_wrong(old, new, says):
    with pytest.raises(ScriptError, match=says):
        read_script(SCRIPT.replace(old, new, 1))


def test_what_is_in_scope_goes_to_the_display_before_the_pointer_and_with_the_callout(window):
    told = []
    window.prepare = lambda *args: told.append(args)
    asked = (
        'scope = ["lenses.accept"]\nalso = [{ target = "lenses.show", says = "here" }]\n'
        'spoken_question = "Will you press it?"\n'
    )
    text = SCRIPT.replace(
        'question = "Press it."', f'text = "This."\nquestion = "Press it."\n{asked}'
    )
    guide = Guide(window)
    run = ScriptRun(read_script(text), guide)
    run.next()
    window.answer("choice", "Start")
    run.go("try")
    window.wait(3)
    keep = ("lenses.accept", "lenses.show")
    around = Around(("lenses.accept",), (Also("lenses.show", "here"),))
    assert told[-1] == ("This.", (), "Press it.", keep, around) and window.keep == keep
    assert ("This.", "", "", "Press it.", "Will you press it?") in ScriptRun.words_of(run.script)


def test_a_file_that_cannot_be_read(tmp_path):
    with pytest.raises(ScriptError, match="none.toml: it cannot be read"):
        load_script(tmp_path / "none.toml")
    (tmp_path / "a.toml").write_text(SCRIPT)
    assert len(load_script(tmp_path / "a.toml").steps) == 4
    (tmp_path / "b.txt").write_text("")
    assert script_files(tmp_path) == [tmp_path / "a.toml"] and script_files(None) == []


# ---- in the app: left, taken up again, and the review moved by hand ----
REVIEW = """
kind = "guide script"
title = "A review"

[[step]]
name = "hello"
title = "Hello"
text = "Hello."

[[step]]
name = "intro"
title = "What it is"
press = ["review.list:Pump"]
text = "This."

[[step]]
name = "change"
title = "The change"
press = ["review.list:Pump", "review.step:Change"]
text = "Here."

[[step]]
name = "line"
title = "One line of it"
press = ["review.list:Pump", "review.step:Change"]
text = "And here."

[[step]]
name = "why"
title = "Go to why"
press = ["review.list:Pump", "review.step:Change"]
target = "review.next"
text = "Press Next."
wait = "press"

[[step]]
name = "reason"
title = "The reason"
press = ["review.list:Pump", "review.step:Reason"]
text = "Because."
"""


class Review:
    """A review in the window: its targets move it, for the guide and for the person."""

    def __init__(self, window):
        self.window, self.at = window, None
        for name in ("list:Pump", "step:Change", "step:Reason", "step:Doubt", "next"):
            window.all[f"review.{name}"] = Target(f"review.{name}", name, safe=True)
        self.guide = Guide(window)
        self.guide.review = lambda: self.at
        press = window.press

        def pressed(name, by="hand"):
            press(name, by)
            if name == "review.list:Pump":
                if self.at is None:
                    self.go("Introduction")
            elif name.startswith("review.step:"):
                self.go(name.partition(":")[2])

        window.press = pressed

    def go(self, step, change="Pump"):
        self.at = {"change": change, "step": step, "order": "change first"} if step else None
        self.guide.review_moved()
        self.window.fire(0)


@pytest.fixture
def review(window):
    return Review(window)


def begun(review, step=""):
    run = ScriptRun(read_script(REVIEW), review.guide)
    run.go(step) if step else run.next()
    review.window.answer("choice", "Start")
    review.window.wait(4)
    assert review.guide.asking
    return run


def test_where_a_step_is_in_a_review():
    s = read_script(REVIEW)
    assert [x.place for x in s.steps] == [
        None,
        ("Pump", "Introduction"),
        *[("Pump", "Change")] * 3,
        ("Pump", "Reason"),
    ]
    assert s.at("Pump", "Change") == "change" and s.at("Pump", "Change", "line") == "line"
    assert s.at("Pump", "Doubt") is None and s.at("Valve", "Change") is None


def test_a_step_about_a_finding():
    text = REVIEW.replace("review.list:Pump", "lenses.members:N::f").replace("review.s", "lenses.s")
    s = read_script(text)
    assert s.steps[2].place == ("N::f", "Change") and s.at("N::f", "Reason") == "reason"


def test_the_script_follows_the_person_through_the_review(review):
    run = begun(review)
    review.go("Change")  # by hand, while its question is open
    review.window.wait(4)
    assert run.cursor.at == "change" and review.guide.asking
    run.go("reason")
    review.window.wait(4)
    assert run.cursor.at == "reason" and review.at["step"] == "Reason"  # its own press: no echo
    review.go("Change")
    assert run.cursor.at == "change"
    run.go("line")
    review.window.wait(4)
    review.go("Change")  # it is there already
    assert run.cursor.at == "line" and review.guide.asking


def test_a_place_without_a_step_is_said(review):
    run = begun(review, "change")
    review.go("Doubt")
    said = review.window.said[-1]
    assert "**Doubt**" in said[0] and "no step" in said[0] and said[2] == (BACK, LEAVE)
    assert run.cursor.at == "change" and "Doubt" in run.notes().problem
    count = len(review.window.said)
    review.go("Evidence")  # it was said
    assert len(review.window.said) == count
    review.go("Change")
    review.window.wait(4)
    assert review.window.said[-1][0] == "Here." and not run.problem
    review.go("Change", change="Valve")
    review.window.answer("choice", BACK)
    review.window.wait(4)
    assert run.cursor.at == "change" and review.guide.asking
    review.go("")
    assert "closed" in review.window.said[-1][0]
    review.window.answer("choice", LEAVE)
    assert run.ended == "Left" and review.guide.state == IDLE


def test_the_press_a_step_waits_for_and_another_way_to_move(review):
    run = begun(review, "why")
    review.at = review.at | {"step": "Reason"}
    review.guide.review_moved()  # the press moves the review, and then is known as the press
    review.window.watched["review.next"]()
    review.window.fire(0)
    review.window.wait(4)
    assert run.cursor.at == "reason" and "why" in run.done
    run.go("why")
    review.window.wait(4)
    review.go("Doubt")  # some other way
    assert run.cursor.at == "why" and "why" in run.done and "no step" in review.window.said[-1][0]
    review.go("Reason")
    assert run.cursor.at == "reason"


def test_moved_while_the_pointer_was_on_its_way(review):
    run = begun(review)
    review.window.slow = True
    run.go("reason")
    review.guide.person_acted()
    assert review.guide.state == PAUSED
    review.window.slow = False
    review.go("Change")
    review.window.wait(4)
    assert run.cursor.at == "change" and review.guide.state == DRIVING and review.guide.asking


@pytest.mark.parametrize("stop", [False, True])
def test_left_and_taken_up_again_from_the_step_in_view(review, stop):
    run = begun(review, "change")
    review.guide.stop() if stop else run.leave()
    assert run.resumable and run.strip().next_says == "Go on" and not review.guide.asking
    assert review.guide.state == (STOPPED if stop else IDLE)
    review.go("Reason")  # the person goes on alone
    assert run.cursor.at == "change" and run.here == "reason"
    run.next()
    review.window.wait(4)
    assert run.running and run.cursor.at == "reason" and review.guide.asking
    run.leave()
    review.go("Doubt")
    assert run.here == "reason"  # none for that: where it was
    review.guide.start("An agent's own")
    run.resume()
    assert not run.running and "An agent is guiding" in run.problem


# ---- an agent beside it ----
def test_an_agent_takes_no_step_in_a_script_the_person_accepted(review):
    run = begun(review, "change")
    guide, window = review.guide, review.window
    empty = {"type": "object", "properties": {}}
    graph = ToolSpec("show", "", lambda: {}, empty, effect="view")
    offered = [*guide_tools(guide), graph]
    tools = Dispatcher("t", lambda: offered, lambda s, i: True, refuse=guide.refuse)

    def asks(name, args):
        return json.loads(call(tools, Session(authenticated=True), name, args, 1))["result"]

    before = (len(window.said), list(window.pressed), run.cursor.at)
    for name, args in (
        ("guide_start", {"title": "Mine"}),
        ("guide_point", {"target": "review.next"}),
        ("guide_press", {"target": "review.step:Reason"}),
        ("guide_ask", {"text": "Well?"}),
        ("guide_answer", {"wait": 1}),
        ("guide_mark", {"target": "review.next"}),
        ("guide_stop", {}),
        ("show", {}),
    ):
        out = asks(name, args)
        assert out["is_error"] and "A review" in out["content"], name
    assert before == (len(window.said), window.pressed, run.cursor.at) and guide.asking
    seen = asks("guide_targets", {})
    assert not seen["is_error"]
    assert json.loads(seen["content"])["script"] == {
        "title": "A review",
        "leads": True,
        "step": "The change",
    }
    run.leave()
    assert guide.describe()["script"] == {
        "title": "A review",
        "leads": False,
        "step": "The change",
        "ended": "Left",
    }
    guide.start("On from here")  # it asks, as ever
    assert guide.state == "offered" and not guide.scripted
    window.answer("choice", "Start")
    assert guide.point(text="Mine now") == {"said": True} and not run.running
    run.close()
    assert guide.script() is None and not guide.movers


UNTIL = """
kind = "guide script"
title = "Ask"

[[step]]
name = "ask"
title = "Ask the chat"
text = "Type it."
until = "question"

[[step]]
name = "answer"
title = "Its question"
text = "Read it first."
target = "question"
"""


def test_a_step_goes_on_by_itself_once_what_it_waits_for_is_there(window, guide):
    run = ScriptRun(read_script(UNTIL), guide)
    run.set_advance(CONTINUOUS)
    run.next()
    window.answer("choice", "Start")
    window.wait(3)
    assert run.cursor.at == "ask" and guide.asking  # also when steps go on by themselves
    window.all["question"] = Target("question", "The question", visible=False)
    window.wait()
    assert run.cursor.at == "ask"
    window.all["question"] = Target("question", "The question")
    window.wait()
    assert run.cursor.at == "answer" and guide.asking and "ask" in run.done


def test_next_is_there_as_well_and_the_waiting_ends_with_it(window, guide):
    run = ScriptRun(read_script(UNTIL), guide)
    run.next()
    window.answer("choice", "Start")
    window.all["question"] = Target("question", "The question")
    window.answer("choice", NEXT)
    window.wait(3)
    assert run.cursor.at == "answer" and guide.asking


def test_until_goes_with_next_only():
    with pytest.raises(ScriptError, match="until goes with"):
        read_script(UNTIL.replace('until = "question"', 'until = "question"\nwait = "verdict"'))


def test_a_step_that_cannot_be_shown_leaves_nothing_waiting_for_it(window, guide):
    """The next step is asked by then: neither its stand-in nor ``until`` acts for the last one."""
    text = UNTIL.replace('text = "Type it."', 'text = "Type it."\ntarget = "nowhere"')
    person = StandIn(window, guide)
    window.all["question"] = Target("question", "The question")
    run = ScriptRun(read_script(text), guide, person)
    run.next()
    window.wait(TRIES * 3 + 5)
    assert run.results["ask"].state == FAILED and person.acted == ["answer"]


NEEDS = """
kind = "guide script"
title = "Needs"

[[step]]
name = "save"
title = "Save"
text = "Save it."
needs = "view:saved"
missing = "Nothing is saved yet."

[[step]]
name = "answer"
title = "Answer"
text = "The question."
only_if = "question"

[[step]]
name = "last"
title = "Last"
text = "Done."
"""


def test_next_says_when_what_the_next_steps_need_is_not_there(window, guide):
    run = ScriptRun(read_script(NEEDS), guide)
    there = set()
    look = window.target
    window.target = lambda name: (
        (Target(name, name, "row") if name in there else None)
        if name in ("view:saved", "question")
        else look(name)
    )
    run.next()
    guide.choose("Start")
    assert run.cursor.at == "save"
    guide.choose("Next")
    assert window.said[-1][0] == "Nothing is saved yet." and guide.choices == (
        "Wait",
        "Go on without it",
    )
    guide.choose("Wait")
    assert window.said[-1][0] == "Save it." and run.cursor.at == "save"
    run.next()  # the strip's own Next, the same
    assert window.said[-1][0] == "Nothing is saved yet." and "save" not in run.done
    guide.choose("Wait")
    there.add("view:saved")
    guide.choose("Next")
    assert run.cursor.at == "last" and "save" in run.done  # no question: that step is left out
    there.add("question")
    run.go("save")
    run.next()
    assert run.cursor.at == "answer"


def test_one_may_go_on_without_it_and_a_wrong_need_is_said(window, guide):
    run = ScriptRun(read_script(NEEDS), guide)
    run.next()
    guide.choose("Start")
    guide.choose("Next")
    guide.choose("Go on without it")
    assert run.cursor.at == "last"
    with pytest.raises(ScriptError, match="go together"):
        read_script(NEEDS.replace('missing = "Nothing is saved yet."', ""))


def test_the_start_is_asked_at_the_end_of_the_approach(window, guide):
    run = ScriptRun(read_script(NEEDS), guide)
    run.approach = lambda: ("lenses.show", "nowhere")
    run.next()
    assert window.said[-1][1] == "lenses.show" and guide.state == "offered"


def test_a_standing_label_is_there_from_its_step_on():
    also = f'also = [{ALSO[:-2]}, kind = "standing" }}]'
    script = read_script(
        SCRIPT.replace('question = "Press it."', f'question = "Press it."\n{also}')
    )
    has = [len(script.around(s).also) for s in script.steps]
    first = next(i for i, s in enumerate(script.steps) if s.also)
    assert has == [0] * first + [1] * (len(has) - first)
    assert "a" not in script.around(script.steps[-1]).names  # no step is about it


@pytest.mark.parametrize(
    ("name", "why"),
    [
        ("start", "fixed"),
        ("bracket", "fixed"),
        ("blur", "fixed"),
        ("small-size", "fixed"),
        ("way", "a person's setting"),
        ("end", "a person's setting"),
        ("depth", "a person's setting"),
        ("small-shows", "a person's setting"),
        ("look", "a person's setting"),
    ],
)
def test_a_step_that_offers_a_pick_which_is_not_open_is_refused_when_it_is_read(
    tmp_path, name, why
):
    text = SCRIPT.replace('title = "Try it"', f'title = "Try it"\noptions = ["pace", "{name}"]')
    with pytest.raises(ScriptError, match=f"step try: options: '{name}' is {why}"):
        read_script(text)
    (tmp_path / "walk.toml").write_text(text, encoding="utf-8")
    with pytest.raises(ScriptError, match=f"walk.toml: step try: options: '{name}' is {why}"):
        load_script(tmp_path / "walk.toml")  # with the file, the step and the reason


def test_a_step_may_offer_what_is_still_open():
    text = SCRIPT.replace(
        'title = "Try it"', 'title = "Try it"\noptions = ["pace", "across", "down"]'
    )
    assert read_script(text).steps[1].options == ("pace", "across", "down")


def test_an_entry_of_a_kind_that_is_not_built_is_refused_when_the_script_is_read():
    more = 'options = ["pace", { kind = "more", says = "Why?" }]'
    with pytest.raises(ScriptError, match="step try: options: an entry of the kind 'more' is not"):
        read_script(SCRIPT.replace('title = "Try it"', f'title = "Try it"\n{more}'))
    table = 'options = [{ kind = "setting", name = "pace" }, "down"]'
    text = SCRIPT.replace('title = "Try it"', f'title = "Try it"\n{table}')
    assert read_script(text).steps[1].options == ("pace", "down")
    for wrong, says in (('options = "pace"', "is a list"), ("options = [3]", "an entry is a name")):
        with pytest.raises(ScriptError, match=f"step try: options.*{says}"):
            read_script(SCRIPT.replace('title = "Try it"', f'title = "Try it"\n{wrong}'))


def test_a_step_offers_answers_to_its_question_among_its_options():
    offers = (
        'options = [{ kind = "answer", says = "Yes" }, "pace", '
        '{ kind = "answer", says = "No", comment = true }]'
    )
    step = read_script(SCRIPT.replace('title = "Try it"', f'title = "Try it"\n{offers}')).steps[1]
    assert step.options == ("pace",)  # the settings, as before
    assert [(a.says, a.comment) for a in step.answers] == [("Yes", False), ("No", True)]
    assert step.around.answers == step.answers and step.around.options == ("pace",)
    assert read_script(SCRIPT).steps[1].answers == ()
    with pytest.raises(ScriptError, match="step try: 'answers'|step try.*answers"):
        read_script(SCRIPT.replace('title = "Try it"', 'title = "Try it"\nanswers = ["Yes"]'))
    twice = 'options = [{ kind = "answer", says = "Yes" }, { kind = "answer", says = "Yes" }]'
    with pytest.raises(ScriptError, match="step try: options: two answers say 'Yes'"):
        read_script(SCRIPT.replace('title = "Try it"', f'title = "Try it"\n{twice}'))
    one = 'options = [{ kind = "answer", says = "Yes" }]'
    with pytest.raises(ScriptError, match="step open: options: an answer is offered to a question"):
        read_script(
            SCRIPT.replace('title = "Open the lenses"', f'title = "Open the lenses"\n{one}')
        )
