"""Answering the callout on the screen by saying it (qt-graphkit D54)."""

import json

import pytest
from test_guide import FakeDisplay

from graphkit_core.guide import DRIVING, IDLE, OFFERED, Guide, Target, guide_tools
from graphkit_core.heard import Outlet
from graphkit_core.review.kinds import KINDS, VERDICT
from graphkit_core.spoken_answers import HINT, SpokenAnswers
from graphkit_core.talk import Capture, HeardLog
from graphkit_core.talk.triggers import ANSWER, SEND


class Microphone:
    name = "microphone"

    def available(self):
        return ""

    def start(self, ears):
        self.ears = ears

    def stop(self):
        return False

    def says(self, text, *looks):
        self.ears.hearing()
        for look in looks:
            self.ears.so_far(look)
        self.ears.working()
        self.ears.heard(text)


class Stage:
    def __init__(self, tmp_path):
        self.display = FakeDisplay()
        self.guide = Guide(self.display)
        self.guide.talk.recogniser = self.mic = Microphone()
        self.copied = []
        outlet = Outlet(self.guide, lambda: False, lambda t: None, self.copied.append)
        self.answers = SpokenAnswers(self.guide)
        self.line = Capture(self.guide.talk, self.display.after, outlet, self.answers)
        self.log = tmp_path / "heard.jsonl"
        self.line.log = HeardLog(self.log)
        self.guide.talk.set_trigger(ANSWER, on=True)
        self.guide.talk.choose("listening", "on")

    def drive(self):
        self.guide.start("Show you Part")
        self.mic.says("Yes.")
        assert self.guide.state == DRIVING

    def ask(self, *choices, **more):
        got = []
        self.guide.ask("Which one?", choices=choices, **more).then(lambda r, e: got.append(r))
        return got


@pytest.fixture
def stage(tmp_path):
    return Stage(tmp_path)


@pytest.mark.parametrize("said", ["Yes.", "yes, please!", "Start", "Okay.", "OK"])
def test_an_offer_is_accepted(stage, said):
    stage.guide.start("Show you Part")
    stage.mic.says(said, said, said)
    assert stage.guide.state == DRIVING and not stage.line.line.shown and not stage.copied
    words = said.strip(".!")
    assert stage.line.hint == ("Start" if words == "Start" else f"{words}: Start")
    entry = json.loads(stage.log.read_text())
    assert (entry["heard"], entry["to"], entry["go"]) == (said, "question", "spoken")


@pytest.mark.parametrize("said", ["No.", "Not now.", "No, thanks."])
def test_an_offer_is_declined(stage, said):
    stage.guide.start("Show you Part")
    stage.mic.says(said)
    assert stage.guide.state == IDLE and stage.guide.last_answer["started"] is False
    assert not stage.line.line.shown


@pytest.mark.parametrize("said", ["Yes, but later.", "Start with the pump.", "Next.", "Sure. Yes."])
def test_anything_else_stays_in_the_line(stage, said):
    stage.guide.start("Show you Part")
    stage.mic.says(said)
    assert stage.guide.state == OFFERED and stage.line.line.shown == said


def test_off_at_first_remembered_and_nothing_without_it(stage):
    talk = stage.guide.talk
    assert talk.remembered()["triggers"][ANSWER] == {"on": True}
    assert not talk.triggers.__class__()[ANSWER].on
    assert not talk.set_trigger(ANSWER, phrase="yes")  # it has no phrase of its own
    talk.set_trigger(ANSWER, on=False)
    stage.guide.start("Show you Part")
    stage.mic.says("Yes.")
    assert stage.guide.state == OFFERED and stage.line.line.shown == "Yes."
    talk.restore({"triggers": {ANSWER: {"on": True, "phrase": "x"}}})
    assert talk.triggers[ANSWER].on and not talk.triggers[ANSWER].phrase


def test_no_tool_switches_it_or_answers(stage):
    assert not any("trigger" in t.name or "spoken" in t.name for t in guide_tools(stage.guide))
    stage.guide.start("Show you Part")
    for tool in guide_tools(stage.guide):  # words given to a tool are no words of the person
        for words in ({"text": "yes"}, {"title": "yes"}, {"target": "yes"}):
            try:
                tool.handler(**words)
            except (RuntimeError, TypeError):
                pass
        if tool.name != "guide_stop":
            assert stage.guide.state == OFFERED
    stage.line.edited("yes")  # typed
    assert stage.guide.state != DRIVING


def test_a_choice_by_its_exact_words(stage):
    stage.drive()
    got = stage.ask("The Pump!", "Both")
    stage.mic.says("Yes.")
    assert not got and stage.line.line.shown == "Yes."  # no such choice, so it is dictation
    stage.mic.says("Both.")
    assert not got and stage.line.line.shown == "Yes. Both."  # earlier words are not sent yet
    stage.line.discard()
    stage.mic.says("The pump please")
    stage.line.discard()
    assert not got
    stage.mic.says("the pump")
    assert got == [{"answer": "The Pump!"}] and stage.line.hint == "The Pump!"


def test_yes_where_it_is_a_choice_and_next(stage):
    stage.drive()
    got = stage.ask("Yes", "No")
    stage.mic.says("No.")
    assert got == [{"answer": "No"}]
    got = stage.ask()
    stage.mic.says("Next.")
    assert got == [{"answer": "Next"}] and stage.line.hint == "Next"


def test_choices_that_sound_the_same_are_for_the_hand(stage):
    stage.drive()
    got = stage.ask("C", "C++")
    stage.mic.says("C.")
    assert not got and stage.line.line.shown == "C."


def test_words_begun_before_the_callout_do_not_answer_it(stage):
    stage.mic.ears.hearing()
    stage.guide.start("Show you Part")
    stage.mic.ears.working()
    stage.mic.ears.heard("Yes.")
    assert stage.guide.state == OFFERED and stage.line.line.shown == "Yes."
    stage.line.discard()
    stage.mic.ears.hearing()
    stage.mic.ears.working()
    stage.mic.ears.hearing()  # the next one, while the first is worked out
    stage.mic.ears.heard("Yes.", "hearing")
    got = stage.ask()
    stage.mic.ears.heard("Next.")
    assert not got and stage.line.line.shown == "Next."


def test_what_was_typed_is_dictation(stage):
    stage.guide.start("Show you Part")
    stage.line.edited("I think")
    stage.mic.says("Yes.")
    assert stage.guide.state == OFFERED and stage.line.line.shown == "I think Yes."


def test_more_reads_the_rest(stage, monkeypatch):
    stage.drive()
    asked, talk = [], stage.guide.talk
    monkeypatch.setattr(talk, "more_now", lambda: "more")
    monkeypatch.setattr(talk, "more", lambda: asked.append(1))
    stage.guide.point(text="This is Part.", spoken="Part.", spoken_more="And more.")
    stage.mic.says("More.")
    assert asked == [1] and stage.line.hint == "More" and not stage.line.line.shown
    monkeypatch.setattr(talk, "more_now", lambda: "stop")
    stage.mic.says("More.")
    assert asked == [1] and stage.line.line.shown == "More."


# ---- never a verdict -------------------------------------------------------------------------
LABELS = sorted({w for k in KINDS.values() for v in k.verdicts.values() for w in (v.says, v.past)})


@pytest.mark.parametrize("label", LABELS)
def test_no_choice_that_is_called_like_a_verdict(stage, label):
    stage.drive()
    got = stage.ask(label, "Something else")
    stage.mic.says(label.strip("."))
    assert not got and stage.guide.asking and stage.line.line.shown
    stage.line.discard()
    stage.mic.says("Something else")  # that one is no verdict
    assert got


def test_nothing_while_a_verdict_is_waited_for(stage):
    stage.drive()
    got = stage.ask("Yes", "Next", until_verdict=True)
    for said in ("Yes.", "Next.", "Approve.", "Right."):
        stage.mic.says(said)
        assert stage.line.line.shown == said
        stage.line.discard()
    assert not got and stage.guide.asking
    stage.guide.verdict_given({"verdict": "approved"})  # by hand
    assert got == [{"verdict": "approved"}]


def test_no_press_in_a_review(stage):
    stage.display.all["review.next"] = Target("review.next", "Next step")
    stage.drive()
    got = stage.ask("Next", target="review.next", until_pressed=True)
    stage.mic.says("Next.")
    assert not got and not stage.display.pressed and stage.line.line.shown == "Next."


def test_at_the_last_step_of_a_review_only_next(stage):
    stage.drive()
    stage.guide.review = lambda: {"step": VERDICT}
    got = stage.ask("Yes", "No")
    stage.mic.says("Yes.")
    assert not got and stage.line.line.shown == "Yes."
    stage.line.discard()
    stage.display.answer("choice", "No")  # its button
    got = stage.ask()
    stage.mic.says("Next.")
    assert got == [{"answer": "Next"}]


# ---- the rest ----------------------------------------------------------------------------------
def test_the_offer_says_so_only_while_it_is_so(stage):
    talk = stage.guide.talk
    assert not stage.answers.hint
    stage.guide.start("Show you Part")
    assert stage.answers.hint == HINT
    talk.choose("listening", "off")
    assert not stage.answers.hint
    talk.choose("listening", "on")
    talk.set_trigger(ANSWER, on=False)
    assert not stage.answers.hint
    talk.set_trigger(ANSWER, on=True)
    stage.mic.says("Yes.")
    stage.ask()
    assert not stage.answers.hint


def test_beside_the_trigger_word(stage):
    stage.guide.talk.set_trigger(SEND, on=True)
    stage.mic.says("Tell me about Part.")
    stage.guide.start("Show you Part")
    stage.mic.says("Go.")
    assert stage.copied == ["Tell me about Part."] and stage.guide.state == OFFERED
    stage.mic.says("Okay. Go.")  # a line of its own, not an answer
    assert stage.copied[1:] == ["Okay."] and stage.guide.state == OFFERED
