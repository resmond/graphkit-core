"""A walkthrough that goes on by itself, its one Pause, and what may be asked meanwhile (D59)."""

import json

import pytest
from test_guide import call
from test_script import Review, StandIn, Window
from test_talk import FakeVoice

from graphkit_core.guide import (
    ASK_MORE,
    CARRY_ON,
    DRIVING,
    NEXT,
    PAUSED,
    STOPPED,
    Guide,
    Target,
    guide_tools,
)
from graphkit_core.rpc.protocol import Dispatcher, Session
from graphkit_core.sequence.advance import (
    BETWEEN,
    CONTINUOUS,
    LEAST,
    STEP_BY_STEP,
    other,
    reading_time,
)
from graphkit_core.sequence.run import ASK, EARLIER, NOT_SENT, SENT, STOP, ScriptRun
from graphkit_core.sequence.script import read_script
from graphkit_core.talk import ALL, OFF, ON, SPEAKING
from graphkit_core.talk.controls import sentence_at
from graphkit_core.tools import Later

WALK = """
kind = "guide script"
title = "A walk"

[[step]]
name = "one"
title = "One"
target = "lenses.show"
text = "The first."
spoken = "This is the first. It has two sentences."
spoken_more = "And there is more."

[[step]]
name = "two"
title = "Two"
text = "The second."
spoken = "This is the second."

[[step]]
name = "try"
title = "Your turn"
target = "lenses.show"
text = "Now you."
wait = "press"

[[step]]
name = "asked"
title = "A question"
text = "Look."
question = "Is it right?"

[[step]]
name = "judge"
title = "Judge it"
text = "It is yours."
wait = "verdict"
test_press = "review.approve"

[[step]]
name = "bye"
title = "The end"
text = "Thank you."
"""
ONE, TWO = "This is the first. It has two sentences.", "This is the second."


@pytest.fixture
def window():
    return Window()


@pytest.fixture
def guide(window):
    g = Guide(window)
    g.talk.voice = FakeVoice()
    g.talk.choose(SPEAKING, ON)
    g.talk.speaker.clock = lambda: window.now
    window.now = 0.0
    return g


def begin(window, guide, advance=CONTINUOUS, step=""):
    run = ScriptRun(read_script(WALK), guide)
    run.set_advance(advance)
    run.go(step) if step else run.next()
    window.answer("choice", "Start")
    return run


def voice(guide):
    return guide.talk.voice


def test_it_goes_on_when_the_words_were_said(window, guide):
    run = begin(window, guide)
    assert run.cursor.at == "one" and window.said[-1][2] == () and not guide.asking
    assert guide.can_pause and not [t for t in window.timers if t[0] == BETWEEN]
    voice(guide).done()
    assert run.cursor.at == "one"
    window.fire(BETWEEN)
    assert run.cursor.at == "two" and run.done == {"one"} and voice(guide).said[-1] == TWO
    guide.talk.more()  # nothing more there
    voice(guide).done()
    window.fire(BETWEEN)
    assert run.cursor.at == "try" and guide.asking  # from here it waits for the person
    voice(guide).done()
    window.fire(BETWEEN)
    assert run.cursor.at == "try"
    window.watched["lenses.show"]()
    for step, answer in (("asked", ("choice", NEXT)), ("judge", None), ("bye", None)):
        assert run.cursor.at == step and guide.asking
        voice(guide).done()
        window.fire(BETWEEN)
        assert run.cursor.at == step
        if answer:
            window.answer(*answer)
        elif step == "judge":
            guide.verdict_given({"verdict": "approved"})
    window.answer("choice", NEXT)
    assert run.ended == "Finished" and guide.state == "idle"


def test_step_by_step_is_as_before(window, guide):
    run = begin(window, guide, STEP_BY_STEP)
    voice(guide).done()
    window.fire(BETWEEN)
    assert run.cursor.at == "one" and window.said[-1][2] == (NEXT,)


def test_more_is_waited_for(window, guide):
    run = begin(window, guide)
    voice(guide).done()
    guide.talk.more()
    window.fire(BETWEEN)  # it was taken back
    assert run.cursor.at == "one" and voice(guide).said[-1] == "And there is more."
    voice(guide).done()
    window.fire(BETWEEN)
    assert run.cursor.at == "two"


def test_with_nobody_speaking_there_is_time_to_read(window, guide):
    guide.talk.choose(SPEAKING, OFF)
    run = begin(window, guide)
    assert reading_time(run.script.steps[0]) == LEAST
    window.fire(BETWEEN)
    assert run.cursor.at == "one"
    window.fire(BETWEEN + LEAST)
    assert run.cursor.at == "two"
    guide.talk.choose(SPEAKING, ON)  # partway: it is read, then goes on
    voice(guide).done()
    window.fire(BETWEEN)
    assert run.cursor.at == "try"


@pytest.mark.parametrize("by", ["pause", "person_acted"])
def test_pause_and_carry_on_in_the_sentence(window, guide, by):
    run = begin(window, guide)
    window.now = ONE.index("two") / 14.5 + 0.01  # in its second sentence
    getattr(guide, by)()
    assert guide.state == PAUSED and voice(guide).stops and not guide.can_pause
    text, at, choices, _ = window.said[-1]
    assert (text, at) == ("The first.", "lenses.show")
    assert choices == (CARRY_ON, ASK, "Step by step", STOP)  # nothing to go back to
    assert window.question == "Paused, step 1 of 6" and run.describe()["paused"]
    count = len(voice(guide).said)
    window.fire(BETWEEN)
    assert run.cursor.at == "one" and len(voice(guide).said) == count  # it says nothing
    window.answer("choice", CARRY_ON)
    assert guide.state == DRIVING and voice(guide).said[-1] == "It has two sentences."
    voice(guide).done()
    window.fire(BETWEEN)
    assert run.cursor.at == "two"
    voice(guide).done()
    guide.pause()  # all was said
    guide.carry_on()  # on the marker
    assert voice(guide).said[-1] == TWO and run.cursor.at == "two"
    window.fire(BETWEEN)
    assert run.cursor.at == "try"


def test_paused_in_the_rest(window, guide):
    guide.talk.set_detail(ALL)
    begin(window, guide)
    voice(guide).done()
    guide.pause()
    guide.carry_on()
    assert voice(guide).said[-2:] == ["And there is more."] * 2


def test_pause_back_stop_and_the_other_way(window, guide):
    run = begin(window, guide, step="two")
    guide.pause()
    assert window.said[-1][2] == (CARRY_ON, EARLIER, ASK, "Step by step", STOP)
    window.answer("choice", EARLIER)
    assert run.cursor.at == "one" and guide.state == DRIVING
    guide.pause()
    window.answer("choice", "Step by step")
    assert run.advance == STEP_BY_STEP and guide.asking and window.said[-1][2] == (NEXT,)
    guide.pause()  # also while its question is open
    assert "Continuous" in window.said[-1][2]
    window.answer("choice", STOP)
    assert guide.state == STOPPED and run.resumable
    run.next()
    assert run.running and run.cursor.at == "one"


def test_paused_while_the_pointer_is_on_its_way(window, guide):
    window.slow = True
    run = begin(window, guide)
    guide.person_acted()
    assert window.said[-1][1] is None and not voice(guide).said[1:]
    window.slow = False
    window.answer("choice", CARRY_ON)
    assert voice(guide).said[-1] == ONE and run.cursor.at == "one"


def test_changed_partway(window, guide):
    run = begin(window, guide, STEP_BY_STEP)
    voice(guide).done()
    run.set_advance(CONTINUOUS)  # the words were heard
    count = len(voice(guide).said)
    window.fire(BETWEEN)
    assert run.cursor.at == "two" and len(voice(guide).said) == count + 1
    run.set_advance(STEP_BY_STEP)
    assert guide.asking and window.said[-1][2] == (NEXT,)
    run.next()
    assert run.cursor.at == "try" and "two" in run.done
    assert other(STEP_BY_STEP) == CONTINUOUS and other(CONTINUOUS) == STEP_BY_STEP
    with pytest.raises(ValueError):
        run.set_advance("fast")


def test_a_verdict_given_while_paused(window, guide):
    run = begin(window, guide, step="judge")
    guide.pause()
    guide.verdict_given({"verdict": "approved"})
    assert run.cursor.at == "judge"
    guide.carry_on()
    assert run.cursor.at == "bye" and "judge" in run.done


def agent(guide):
    tools = Dispatcher("t", lambda: guide_tools(guide), lambda s, i: True, refuse=guide.refuse)

    def asks(name, **args):
        return json.loads(call(tools, Session(authenticated=True), name, args, 1))["result"]

    return asks


def test_an_agent_answers_only_what_is_asked(window, guide):
    run = begin(window, guide)
    asks = agent(guide)
    guide.pause()
    assert asks("guide_point", text="Hello")["is_error"]  # a pause alone lets nobody in
    window.answer("choice", ASK)
    assert window.said[-1][2:] == ((CARRY_ON,), True)
    window.answer("reply", "Why?")
    assert window.question == NOT_SENT and asks("guide_point", text="Hello")["is_error"]
    window.answer("choice", CARRY_ON)
    got = []
    heard = guide.hear(60)
    assert isinstance(heard, Later)
    heard.then(lambda value, error: got.append(value))
    guide.tell("And this?")  # said to the capture window while it runs: that pauses it
    assert guide.state == PAUSED and window.question == SENT
    assert got[0]["view"]["script"]["step"] == "One"
    assert guide.describe()["may_answer"]
    assert asks("guide_press", target="lenses.show")["is_error"]
    assert asks("guide_start", title="Mine")["is_error"] and asks("guide_stop")["is_error"]
    assert not asks("guide_point", target="lenses.show", text="Because.")["is_error"]
    assert window.said[-1][:3] == ("Because.", "lenses.show", (CARRY_ON, ASK_MORE))
    assert voice(guide).said[-1] == "Because."
    assert not asks("guide_point", text="And so.")["is_error"]  # it may go on
    window.answer("choice", ASK_MORE)
    assert window.said[-1][3]
    window.answer("reply", "Really?")
    assert window.question == SENT
    guide.ask("Like this?", choices=("Yes", "No"))
    guide.carry_on()  # with its question open
    assert guide.state == DRIVING and run.cursor.at == "one" and not guide.may_answer
    assert asks("guide_point", text="Late")["is_error"]
    voice(guide).done()
    window.fire(BETWEEN)
    assert run.cursor.at == "two"


def test_looking_around_in_a_review_while_it_is_paused(window):
    review = Review(window)
    from test_script import REVIEW

    run = ScriptRun(read_script(REVIEW), review.guide)
    run.set_advance(CONTINUOUS)
    run.go("intro")
    window.answer("choice", "Start")
    window.wait(4)
    review.guide.person_acted()
    review.go("Change")
    assert run.cursor.at == "change" and review.guide.state == PAUSED
    assert window.question == "Paused, step 3 of 6"
    review.guide.carry_on()
    window.wait(4)
    assert review.guide.state == DRIVING and run.cursor.at == "change"
    run.close()
    count = len(window.said)
    review.guide.talk.choose(SPEAKING, OFF)
    assert len(window.said) == count and not review.guide.askers


def test_the_same_script_as_a_test(window, guide):
    run = ScriptRun(read_script(WALK), guide, StandIn(window, guide))
    run.set_advance(CONTINUOUS)
    run.next()
    for _ in range(40):
        if voice(guide).done and not run.ended:
            voice(guide).done()
        window.fire(BETWEEN)
        window.wait()
    assert run.ended == "Finished" and len(run.results) == 6
    assert run.person.acted == ["try", "asked", "judge", "bye"]


def test_where_a_sentence_begins():
    assert sentence_at(ONE, 3) == 0 and sentence_at(ONE, 25) == 19
    assert sentence_at("No 3.5 here.", 8) == 0


def test_a_panel_closed_and_a_target_waited_for(window, guide):
    text = WALK.replace('title = "Two"', 'title = "Two"\npress = ["panel.lenses off"]')
    text = text.replace('text = "The second."', 'text = "The second."\ntarget = "late"')
    run = ScriptRun(read_script(text), guide)
    window.all["panel.lenses"] = Target("panel.lenses", "Lenses", safe=True, checked=False)
    window.all["late"] = Target("late", "Late", visible=False)
    run.go("two")
    window.answer("choice", "Start")
    assert not window.pressed  # it is closed already
    window.wait(3)
    assert not run.problem and window.said[-1][1] != "late"
    window.all["late"] = Target("late", "Late")  # the picture stands still
    window.wait()
    assert window.said[-1][1] == "late"
    window.all["panel.lenses"] = Target("panel.lenses", "Lenses", safe=True, checked=True)
    run.go("two")
    assert window.pressed == ["panel.lenses"]
