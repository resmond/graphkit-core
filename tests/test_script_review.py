"""What a live review needs of a guide script: changes one can see, and the ways back."""

import pytest
from test_script import StandIn, Window, states

from graphkit_core.guide import GREYED, HIDDEN, STANDS, Guide, Target
from graphkit_core.sequence import FAILED, PASSED
from graphkit_core.sequence.run import BACK, LEAVE, STEADY, TRIES, ScriptRun
from graphkit_core.sequence.script import ScriptError, read_script

ROW, MIDDLE, BAR = "card:view/links", "perspective:middle", "bar:view"
SCRIPT = """
kind = "guide script"
title = "Links"

[[step]]
name = "tick"
title = "Tick it"
target = "card:view/links"
question = "Tick it."
wait = "press"
[step.expect]
on = ["card:view/links"]
changes = ["graph"]
sees = "The lines move."
[[step.detour]]
when = "hidden"
say = "You hid this row."
at = "bar:view"
[[step.detour]]
when = "greyed"
say = "Another view greys it."
test_press = "perspective:middle"

[[step]]
name = "bye"
title = "The end"
text = "Thank you."
"""
HIDES, GREYS = "You hid this row.", "Another view greys it."


class Card(Window):
    """A window with a graph, and a row that can be hidden and greyed."""

    def __init__(self):
        super().__init__()
        self.lines, self.works = "behind", True
        self.set(ROW, checked=False)
        self.all[BAR] = Target(BAR, "View")
        self.all[MIDDLE] = Target(MIDDLE, "Middle", safe=True)

    def set(self, name, **what):
        self.all[name] = Target(name, "Clear links", **what)

    def look(self, name):
        return self.lines if name == "graph" else None

    def differ(self, before, after):
        return before != after

    def hide(self):
        self.set(ROW, visible=False, stands=HIDDEN, mend="Show it again")

    def mend(self, name):
        self.set(name, checked=False)

    def tick(self):
        self.set(ROW, checked=True)
        if self.works:
            self.lines = "between"
        self.watched[ROW]()


class Strays(StandIn):
    def __init__(self, window, guide, hides=True):
        super().__init__(window, guide)
        self.hides, self.strayed = hides, []

    def act(self, step):
        self.window.tick() if step.wait == "press" else super().act(step)

    def stray(self, d):
        self.strayed.append(d.when)
        if d.when == HIDDEN and self.hides:
            self.window.hide()
        elif d.when == GREYED:
            self.window.set(ROW, checked=False, enabled=False)

    def mend(self, d):
        self.window.mend(ROW)


@pytest.fixture
def window():
    return Card()


@pytest.fixture
def guide(window):
    return Guide(window)


def led(window, guide):
    run = ScriptRun(read_script(SCRIPT), guide)
    run.go("")
    run.next()
    window.answer("choice", "Start")
    window.wait(2)
    return run


def test_a_detour_is_said_once_where_the_way_back_is(window, guide):
    run = led(window, guide)
    window.hide()
    window.wait(STEADY - 2)
    assert window.said[-1][0] != HIDES  # it may be on its way
    window.wait(3)
    assert window.said[-1][:3] == (HIDES, BAR, ("Show it again", BACK, LEAVE))
    said = len(window.said)
    window.wait(10)
    assert len(window.said) == said and run.cursor.at == "tick"
    window.answer("choice", "Show it again")  # the person's to choose
    window.wait(3)
    assert window.said[-1][1] == ROW and window.all[ROW].visible  # the same step, asked again
    window.tick()
    assert run.cursor.at == "bye"


def test_put_right_by_hand_it_goes_on_by_itself(window, guide):
    run = led(window, guide)
    window.set(ROW, enabled=False)
    window.wait(STEADY + 1)
    assert window.said[-1][:2] == (GREYS, None)
    window.set(ROW, checked=False)
    window.wait(3)
    assert window.said[-1][1] == ROW and run.cursor.at == "tick"


def test_back_to_the_script_does_not_say_it_again(window, guide):
    run = led(window, guide)
    window.set(ROW, enabled=False)
    window.wait(STEADY + 1)
    window.answer("choice", BACK)
    said = [s[0] for s in window.said].count(GREYS)
    window.wait(12)
    assert [s[0] for s in window.said].count(GREYS) == said == 1
    window.set(ROW, checked=False)  # over, and then it happens again
    window.wait(3)
    window.set(ROW, enabled=False)
    window.wait(STEADY + 2)
    assert window.said[-1][0] == GREYS
    window.answer("choice", LEAVE)
    assert run.ended == "Left"


def as_test(window, guide, person):
    run = ScriptRun(read_script(SCRIPT), guide, person)
    run.next()
    window.wait(200)
    return run


def test_a_test_goes_on_every_detour_and_sees_the_change(window, guide):
    person = Strays(window, guide)
    run = as_test(window, guide, person)
    assert states(run)[0] == "done" and run.ended == "Finished"
    assert run.results["tick"].state == PASSED, run.results["tick"].why
    assert person.strayed == ["hidden", "greyed"]
    said = [s[0] for s in window.said]
    assert said.count(HIDES) == said.count(GREYS) == 1


def test_a_step_that_changes_nothing_fails(window, guide):
    window.works = False
    run = as_test(window, guide, Strays(window, guide))
    assert run.results["tick"].state == FAILED
    assert "nothing changed in graph; the person should see: The lines move." in run.report()[0]


def test_a_detour_nobody_notices_fails(window, guide):
    run = as_test(window, guide, Strays(window, guide, hides=False))
    assert run.results["tick"].state == FAILED
    assert "a detour was not noticed (hidden: card:view/links)" in run.results["tick"].why


def test_what_moved_before_the_step_is_not_its_change(window, guide):
    window.works = False
    moving = iter(range(TRIES // 2))  # the graph still glides when the step begins
    window.look = lambda _name: next(moving, "still")
    run = as_test(window, guide, Strays(window, guide))
    assert run.results["tick"].state == FAILED


def test_silent_steps_are_named():
    script = read_script(SCRIPT)
    assert script.silent() == ()
    quiet = SCRIPT.replace('changes = ["graph"]\nsees = "The lines move."\n', "")
    assert read_script(quiet).silent() == ("tick",)


@pytest.mark.parametrize(
    "old, new, says",
    [
        ('sees = "The lines move."', "", "changes and sees go together"),
        ('when = "hidden"', 'when = "lost"', "when is one of " + ", ".join(STANDS)),
        ('say = "You hid this row."', "", "say is missing"),
        ('when = "greyed"', 'when = "hidden"', "two detours are for the same thing"),
        ('target = "card:view/links"\nquestion', "question", "needs the target"),
    ],
)
def test_what_is_wrong_is_said(old, new, says):
    assert old in SCRIPT
    with pytest.raises(ScriptError, match=says):
        read_script(SCRIPT.replace(old, new))


def test_notes_say_what_one_should_see(window, guide):
    said = {p.head: p.text for p in led(window, guide).notes().words}
    assert said["What you should see"] == "The lines move."


def test_where_the_person_presses_that_press_is_the_change(window, guide):
    """The script goes to another view, and the person back: as before the step, and yet a
    change."""
    text = SCRIPT.replace('question = "Tick it."', 'press = ["perspective:middle"]\ntext = "Back."')
    press = window.press

    def pressed(name, by="hand"):
        press(name, by)
        window.lines = "in a ring"

    window.press = pressed
    window.tick = lambda: (window.set(ROW, checked=True), setattr(window, "lines", "behind"))
    window.tick = lambda go=window.tick: (go(), window.watched[ROW]())
    run = ScriptRun(read_script(text), guide, Strays(window, guide))
    run.next()
    window.wait(200)
    assert run.results["tick"].state == PASSED, run.results["tick"].why


def test_a_tests_person_looks_before_they_act(window, guide):
    person = Strays(window, guide)
    person.ready = lambda: False
    run = as_test(window, guide, person)
    assert run.cursor.at == "tick" and person.strayed == []
    person.ready = lambda: True
    window.wait(200)
    assert run.results["tick"].state == PASSED


def test_a_change_that_does_not_stay_is_none(window, guide):
    """The lines jump and are as before once they stand still: a person would see nothing new."""
    window.works = False
    person, tick = Strays(window, guide), window.tick
    window.tick = lambda: (setattr(window, "lines", "jumping"), tick())

    def ready():
        jumped, window.lines = window.lines == "jumping", "behind"
        return not jumped

    person.ready = ready
    run = as_test(window, guide, person)
    assert run.results["tick"].state == FAILED
