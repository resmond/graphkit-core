"""A guide script: its file, a guide that follows it for a person, and the same as a test."""

import pytest
from test_guide import FakeDisplay

from graphkit_core.guide import DRIVING, IDLE, NEXT, PAUSED, STOPPED, Guide, Target
from graphkit_core.sequence import AHEAD, DONE, FAILED, NOT_CHECKED, NOW, PASSED
from graphkit_core.sequence.run import SETTLE, TRIES, ScriptRun
from graphkit_core.sequence.script import ScriptError, load_script, read_script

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

    def press(self, name):
        super().press(name)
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
    assert window.said[-1][0].startswith("A script would like")
    assert "A short tour." in window.said[-1][0] and not run.strip().can_next
    run.next()  # only the person's Start, in their window, lets it begin
    assert guide.state == "offered" and not window.pressed
    window.answer("choice", "Start")
    assert window.pressed == ["panel.lenses"] and run.notes().title == "Open the lenses"
    window.wait()
    assert window.said[-1][:3] == ("Here they are.", "lenses.show", (NEXT,))
    window.answer("choice", NEXT)  # in the main window
    assert run.cursor.at == "try" and states(run) == [DONE, NOW, AHEAD, AHEAD]
    assert run.notes().waits == "A press on: Show in view"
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
    assert name in run.notes().problem and not window.pressed and not guide.asking
    run.next()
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
    window.wait(10)
    assert run.results["open"].state == FAILED and "panel closed" in run.results["open"].why
    assert run.results["judge"].state == PASSED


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


def test_a_file_that_cannot_be_read(tmp_path):
    with pytest.raises(ScriptError, match="none.toml: it cannot be read"):
        load_script(tmp_path / "none.toml")
    (tmp_path / "a.toml").write_text(SCRIPT)
    assert len(load_script(tmp_path / "a.toml").steps) == 4
