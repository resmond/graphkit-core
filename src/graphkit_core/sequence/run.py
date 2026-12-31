"""A guide that follows a script, for a person or as a test (no Qt; unit 1 of the live reviews,
qt-graphkit D49, D93).

``ScriptRun`` drives a ``Guide`` by the same calls an agent has (start, press, ask), so every rule
of the guide holds: the person accepts the start in their window, Stop ends it, what saves is theirs
to press. It is a ``Track``: a window shows its strip, and the person may go to any step. What an
earlier step did is not undone by going back; a step says in ``press`` how to get to where it
points, so it can be entered from anywhere.

**Left and taken up again.** The person may leave it at any step (``leave``, or the guide's Stop);
then they, or an agent they accept, go on from there. ``resume`` takes it up again at the step in
view. **The review moved by hand:** the script follows to its step for that place. If it has none
it says so, and waits until it is let go on or left.

**Paused** (D59), by the marker's Pause, a click in the window or a question they ask: the callout
stays, with the ways on below it: carry on, back, ask, the other way to advance, stop. Carrying on
begins at the sentence that was being said. How it goes from step to step is ``advance``'s.

**No dead ends** (D87). A step may name what the next ones need (``needs``): Next says when that is
not there yet, and the person waits or goes on without it. A step ``only_if`` something is there is
left out without it. **The approach:** ``approach()`` gives the targets that lead to its start.

**Detours.** A step may name what can go wrong at it (``Detour``): the row it needs is hidden,
greyed, in a card at rest, or behind that card's editor. While the step waits the run looks for it,
says it once where the way back is, and goes on with the same step as soon as it is put right.

**As a test** it is given a ``Person``: the test's own stand-in, which answers and presses. An app
never gives one. Then each step's ``expect`` is checked after it, and the strip says passed, failed
or not checked. A step that fails does not end the test. Where a step says that something changes,
the look of that is taken before it is entered and compared after it. Each detour is brought about
on purpose, has to be noticed, and is put right again, before the step itself is done.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from graphkit_core.guide import (
    CARRY_ON,
    DRIVING,
    IDLE,
    MAX_WAIT_SECONDS,
    OFFERED,
    PAUSED,
    STOPPED,
    Guide,
    GuideError,
    offer_text,
)
from graphkit_core.guide import NEXT as NEXT_STEP
from graphkit_core.sequence.advance import (
    ADVANCES,
    BETWEEN,
    CONTINUOUS,
    STEP_BY_STEP,
    other,
    reading_time,
    runs_on,
)
from graphkit_core.sequence.model import (
    AHEAD,
    DONE,
    FAILED,
    NOT_CHECKED,
    NOW,
    PASSED,
    Mark,
    Strip,
)
from graphkit_core.sequence.presenting import is_question
from graphkit_core.sequence.script import (
    NEXT,
    OFF,
    PRESS,
    VERDICT,
    Detour,
    Expect,
    Script,
    ScriptStep,
)
from graphkit_core.sequence.track import START, Cursor, Notes, Piece, Track
from graphkit_core.talk import OFF as NOT_AT_ALL
from graphkit_core.talk import SAID, SPEAKING, Place
from graphkit_core.talk.text import clean, speakable
from graphkit_core.tools import Later

GUIDE, PERSON = "guide", "person"  # the lanes
SETTLE = 0.1  # seconds for the window to follow a press, and between two looks at what is expected
BY = "A script"  # would like to show you...
FINISHED, LEFT, HALTED = "Finished", "Left", "Stopped"
MAX_WHY = 300
BACK, LEAVE = "Back to the script", "Leave the script"
EARLIER, ASK, STOP = "Back", "Ask", "Stop"  # when it is paused
WAIT_FOR, WITHOUT = "Wait", "Go on without it"
SENT = "Sent. The answer comes here."
NOT_SENT = "Nobody is listening now. Ask in the chat instead."
TRIES = 20  # looks, before what is expected has failed
STEADY = 5  # looks at which a detour is there, before it is said: a card may be on its way


class Person(Protocol):
    """Who answers in a test."""

    def start(self) -> None: ...  # accept the guide
    def act(self, step: ScriptStep) -> None: ...  # do what the step waits for
    def stray(self, detour: Detour) -> None: ...  # bring it about, as the person might
    def mend(self, detour: Detour) -> None: ...  # and put it right
    def ready(self) -> bool: ...  # nothing moves any more: a person looks before they act


@dataclass(frozen=True)
class Result:
    state: str  # passed, failed, not checked
    why: str = ""


def problems(
    expect: Expect,
    guide: Guide,
    answer: Mapping[str, Any],
    before: Mapping[str, object] | None = None,
) -> list[str]:
    """What is not as expected, in words (none: all of it is). ``before``: how what should change
    looked when the step began."""
    at, out = guide.review() or {}, []
    for what in ("step", "order"):
        want, have = getattr(expect, what), at.get(what)
        if want and want != have:
            out.append(f"the review's {what} is {have or 'none'}, not {want}")
    if expect.verdict and answer.get("verdict") != expect.verdict:
        out.append(f"the verdict is {answer.get('verdict', 'none')}, not {expect.verdict}")
    for names, want in ((expect.open, True), (expect.closed, False)):
        for name in names:
            t = guide.display.target(f"panel.{name}")
            if t is None:
                out.append(f"there is no panel {name}")
            elif bool(t.checked) != want:
                out.append(f"the panel {name} is {'closed' if want else 'open'}")
    for names, want in ((expect.shown, True), (expect.gone, False)):
        for name in names:
            t = guide.display.target(name)
            if (t is not None and t.visible) != want:
                out.append(f"{name} is {'not ' if want else ''}on the screen")
    for names, want in ((expect.on, True), (expect.off, False)):
        for name in names:
            t = guide.display.target(name)
            if t is None or t.checked is None:
                out.append(f"{name} is nothing that is on or off now")
            elif t.checked != want:
                out.append(f"{name} is {'off' if want else 'on'}")
    for name in expect.changes:
        now = guide.display.look(name)
        if now is None:
            out.append(f"{name} is not on the screen, so nothing is seen to change there")
        elif not guide.display.differ((before or {}).get(name), now):
            out.append(f"nothing changed in {name}; the person should see: {expect.sees}")
    return out


class ScriptRun(Track):
    def __init__(self, script: Script, guide: Guide, person: Person | None = None) -> None:
        super().__init__(Cursor(s.name for s in script.steps))
        self.script, self.guide, self.person = script, guide, person
        self.done: set[str] = set()
        self.results: dict[str, Result] = {}
        self.problem = ""  # why the present step cannot be shown
        self.ended = ""  # how it ended
        self.running = False  # from the question whether to start, until the end
        self._turn = 0  # what was asked before the last move does not count any more
        self._to = START  # the step to begin at
        self._astray = False  # the review is where the script has no step, and it said so
        self.advance = STEP_BY_STEP
        self.approach: Callable[[], tuple[str, ...]] = tuple  # the host's: the way to its start
        self.hurry = 1.0  # a test's share of the time that reading and rests take
        self._playing = False  # the present step goes on by itself
        self._before = -1  # how many callouts there were before its own; -1: it is not asked for
        self._planned: tuple[str, Callable[[], None]] | None = None  # why it goes on soon; cancel
        self._held = False  # paused, and the ways on are there
        self._there = False  # the pointer was at its target then
        self._place: Place | None = None  # where the voice was then
        self._before_step: dict[str, object] = {}  # a test's: how what should change looked
        self._still = False  # a test's: the change was seen, and nothing moves any more
        self._strayed: Detour | None = None  # the detour whose callout is open
        self._heard: set[Detour] = set()  # said already, and still so
        self._waits = False  # the present step is still to be done
        self._tried: set[Detour] = set()  # a test's: brought about at the present step
        # the step at which the person types an answer ("": they do not), and where the voice
        # was when it stopped for that (False: it was not reading)
        self._attending = ""
        self._cut: Place | None | bool = False
        guide.talk.watch(self._talk_changed)
        guide.askers.append(self._asked)
        guide.on_aside = self._chosen
        guide.watchers.append(self._guide_changed)
        guide.movers.append(self._review_moved)
        guide.script = self.describe
        guide.left_out = lambda: self.can_explain
        guide.explain = self.explain
        guide.attend = self.attend

    # ---- the person's moves --------------------------------------------------------------------
    def go(self, step: str) -> None:
        if self.ended or not self.running:
            if step == START:
                self._fresh()
                self.cursor.go(START)
                self.cursor.tell("start")
            elif self.resumable:
                self.resume(step)
            else:
                self._begin(step)
        elif self.guide.state == OFFERED:  # not accepted yet: it will begin there
            self._to = step or self.cursor.steps[0]
        else:
            self._enter(step)

    def next(self) -> None:
        if self.resumable:
            self.resume()
            return
        if self.ended:
            return
        if not self.running:
            self.go(self.cursor.next or self.cursor.steps[0])
        elif self.guide.state != OFFERED:
            at = self.cursor.at
            shown = self._playing or (self.guide.asking and not self._held)
            if at and not self.problem and shown and self.script.step(at).wait == NEXT:
                if not self._has(self.script.step(at)):
                    self._missing(self.script.step(at))
                    return
                self.done.add(at)  # it was shown, and this is the Next it waits for
            self._on()

    @property
    def can_explain(self) -> bool:
        """The present step left out what only a first pass says (``telling``)."""
        at = self.cursor.at
        return bool(at) and self.running and not self.ended and self.script.left_out(at)

    def explain(self) -> None:
        """The person asked to have the present step explained again: it is said once more, in all
        its words, and keeps them while this run lasts."""
        if self.can_explain:
            at = self.cursor.at
            self.script = self.script.explained(at)
            self._enter(at)

    def attend(self, on: bool) -> None:
        """The person types an answer to the present step's question, or is done with it (Enter,
        or the box was emptied or left). Meanwhile the script waits: the voice stops at once, and
        nothing goes on by itself. Then its words go on where they were."""
        at = self.cursor.at
        if on:
            if self._attending or not at or not self.running or self._held:
                return
            self._attending = at
            reading = self._shown() and not self.guide.talk.over  # they are read, or will be
            self._cut = self.guide.talk.hold() if reading else False
            self._unplan()
            return
        was, cut = self._attending, self._cut
        self._attending, self._cut = "", False
        if was and was == at and cut is not False and self.running and not self._held:
            if self.guide.state == DRIVING:
                self._enter(at, cut)

    def set_advance(self, name: str) -> None:
        """How it goes on from here: the person's choice. The present step follows it at once, from
        the sentence it is in."""
        if name not in ADVANCES:
            raise ValueError(f"an advance is one of {', '.join(ADVANCES)}, not {name!r}")
        if name == self.advance:
            return
        self.advance = name
        self.cursor.tell("advance")
        at = self.cursor.at
        if self._held and not self.guide.may_answer:
            self._offer_ways()  # which names the other one
        if (
            self.running
            and at
            and self.guide.state == DRIVING
            and self._shown()
            and not self._astray
        ):
            if self._playing != self._runs_on(self.script.step(at)):
                self._enter(at, self.guide.talk.hold())

    def _runs_on(self, step: ScriptStep) -> bool:
        return runs_on(self.advance, step, last=step is self.script.steps[-1])

    def leave(self) -> None:
        """The person, or an agent they accept, goes on from here without it."""
        self.finish(LEFT)

    @property
    def resumable(self) -> bool:
        return self.ended in (LEFT, HALTED)

    @property
    def here(self) -> str:
        """The step for what is in view now; where the script was, if it has none for that."""
        return self._step_in_view() or self.cursor.at or self.cursor.steps[0]

    def resume(self, step: str = "") -> None:
        """The person takes it up again, at the step in view."""
        step = step or self.here
        try:
            self.guide.take_up(self.script.title, BY)
        except GuideError as exc:
            self.problem = f"It cannot go on: {exc}"
            self.cursor.tell("step")
            return
        self.running, self.ended = True, ""
        self._enter(step)

    def finish(self, how: str = FINISHED) -> None:
        self._rest()
        if self.running:
            self.running, self.ended = False, how
            self.guide.take_back()
            self.guide.finish()
            self.cursor.tell("end")

    def close(self) -> None:
        """The window that led it goes away."""
        self.finish("Closed")
        if self._guide_changed in self.guide.watchers:
            self.guide.watchers.remove(self._guide_changed)
            self.guide.movers.remove(self._review_moved)
            self.guide.askers.remove(self._asked)
            self.guide.talk.unwatch(self._talk_changed)
            if self.guide.on_aside == self._chosen:
                self.guide.on_aside = None
            if self.guide.script == self.describe:
                self.guide.script = lambda: None
            if self.guide.explain == self.explain:
                self.guide.left_out, self.guide.explain = (lambda: False), (lambda: None)
                self.guide.attend = lambda _on: None

    # ---- from step to step ---------------------------------------------------------------------
    def _shown(self) -> bool:
        """The present step's callout has opened."""
        return 0 <= self._before < self.guide.said

    def _rest(self) -> None:
        """What was going on for the present step does not count any more."""
        self._turn += 1
        self._playing = self._held = False
        self._before = -1
        self._strayed = None
        self._unplan()

    def _fresh(self) -> None:
        self._rest()
        self.ended = self.problem = ""
        self.done, self.results = set(), {}

    def _begin(self, step: str) -> None:
        """Ask the person, in their window, whether it may start."""
        at_start = not self.cursor.at
        self._fresh()
        self._to = step
        s, leads = self.script, self.guide
        if leads.state in (DRIVING, PAUSED, OFFERED):
            self.problem = f"It cannot start: {leads.by} is guiding now ({leads.title})."
            self.cursor.tell("step")
            return
        try:
            later = self.guide.start(
                s.title, s.about, s.spoken, MAX_WAIT_SECONDS, by=BY, approach=self.approach()
            )
        except GuideError as exc:
            self.problem = f"It cannot start: {exc}"
            self.cursor.tell("step")
            return
        self.running = True
        self._hear(later, self._started)
        if at_start or not self.cursor.go(START):
            self.cursor.tell("start")
        if self.person is not None:
            self.person.start()

    def _started(self, answer: Mapping[str, Any]) -> None:
        if answer.get("started"):
            self._enter(self._to)
        else:
            self.running, self.problem = False, "It was not accepted in the main window."
            self.cursor.tell("start")

    def _enter(self, name: str, place: Place | None = None) -> None:
        """``place``: where its words go on, if it was paused in them."""
        self._rest()
        self._place = place
        self.problem, self._astray = "", False
        if self.guide.state == PAUSED:  # only a person's move comes here while it is paused
            self.guide.carry_on()
        self.guide.take_back()
        if name != self.cursor.at:
            self._heard, self._tried = set(), set()
        if not self.cursor.go(name):
            self.cursor.tell("step")
        if name != START:
            step, turn = self.script.step(name), self._turn
            self._waits = True
            if self.person is not None and step.wait != PRESS:
                self._looks(step, lambda: self._press(step, step.press))
            else:
                self._press(step, step.press)
            if step.detour and turn == self._turn:
                self._soon(lambda: self._mind(step))

    def _press(self, step: ScriptStep, left: tuple[str, ...]) -> None:
        """Get to where the step points: what the guide may press, and is not on already."""
        while left:
            name, want = left[0].removesuffix(OFF), not left[0].endswith(OFF)
            t = self.guide.display.target(name)
            if t is None or t.checked is None or t.checked != want:
                break
            left = left[1:]
        if not left:
            ask = lambda: self._ask(step)  # noqa: E731
            if self.person is not None and step.wait == PRESS:  # what they press is the change
                self._when_there(step.target, lambda: self._looks(step, ask))
            else:
                self._when_there(step.target, ask)
            return

        def rest() -> None:
            self._press(step, left[1:])

        def press() -> None:
            self._call(
                lambda: self.guide.press(name, "on" if want else "off"), lambda _r: self._soon(rest)
            )

        self._when_there(name, press)

    def _when_there(
        self, name: str, then: Callable[[], None], looks: int = TRIES, revealed: bool = False
    ) -> None:
        """``then()`` once ``name`` is on the screen: after a press the picture may still be moving.
        What holds it, if hidden (a panel), is brought up first: the guide opens what it needs
        (2026-12-19), which only changes what is shown. Also when that takes too long: then the
        guide says what is wrong."""
        display = self.guide.display
        t = display.target(name) if name else None
        if not name or not looks or (t is not None and t.visible):
            then()
            return
        if not revealed:
            reveal = getattr(display, "reveal", None)
            if reveal is not None and reveal(name):
                looks = 2 * TRIES  # its motion takes a moment
        self._soon(lambda: self._when_there(name, then, looks - 1, True))  # one reveal

    def _ask(self, step: ScriptStep) -> None:
        self.guide.talk.go_on_at(self._place)
        self._before = self.guide.said
        if self._runs_on(step):
            self._call(
                lambda: self.guide.point(
                    step.target,
                    step.text,
                    step.spoken,
                    step.spoken_more,
                    step.cues,
                    self.script.around(step),
                ),
                lambda _at: self._play(step),
            )
            return
        turn = self._turn
        self._call(
            lambda: self.guide.ask(
                step.text,
                step.target,
                until_pressed=step.wait == PRESS,
                until_verdict=step.wait == VERDICT,
                spoken=step.spoken,
                spoken_more=step.spoken_more,
                cues=step.cues,
                question=step.question,
                around=self.script.around(step),
                spoken_question=step.spoken_question,
                wait=MAX_WAIT_SECONDS,
            ),
            lambda answer: self._answered(step, answer),
        )
        if turn != self._turn:  # it could not be shown, and something else is asked by now
            return
        if self.person is not None and self.running:
            self._soon(lambda: self._act(step))
        if step.until:
            self._look_out(step)

    def _looks(
        self,
        step: ScriptStep,
        then: Callable[[], None],
        last: dict[str, object] | None = None,
        tries: int = TRIES,
    ) -> None:
        """In a test: how what the step changes looks before it, once it stands still: before the
        script's own press, or, where it waits for the person's, before that. What still moves from
        the step before would else count as the change."""
        if not step.expect.changes:
            then()
            return
        display = self.guide.display
        now = {name: display.look(name) for name in step.expect.changes}
        moves = last is None or any(display.differ(last[n], now[n]) for n in now)
        if moves and tries:
            self._soon(lambda: self._looks(step, then, now, tries - 1))
        else:
            self._before_step = now
            then()

    # ---- detours -------------------------------------------------------------------------------
    def _is_so(self, d: Detour) -> bool:
        t = self.guide.display.target(d.of)
        return t is not None and t.stands_so == d.when

    def _mind(self, step: ScriptStep, last: Detour | None = None, looks: int = 1) -> None:
        """While the step waits: whether the person is on one of its detours, or back from it."""
        if not self._waits:
            return
        if self._strayed is not None:
            if not self._is_so(self._strayed):
                self._enter(step.name)
                return
            if self.person is not None and looks > 2 * TRIES:
                self._result(Result(FAILED, f"it was not put right: {self._strayed.say}"))
                return
            self._soon(lambda: self._mind(step, None, looks + 1))
            return
        self._heard = {d for d in self._heard if self._is_so(d)}
        now = next((d for d in step.detour if d not in self._heard and self._is_so(d)), None)
        looks = looks + 1 if now is not None and now is last else 1
        if now is not None and looks >= STEADY and self.guide.state == DRIVING:
            self._say_detour(step, now)
        else:
            self._soon(lambda: self._mind(step, now, looks))

    def _say_detour(self, step: ScriptStep, d: Detour) -> None:
        """Said once, where the way back is; what puts it right is the person's to choose."""
        self._rest()
        self.guide.take_back()
        self._heard.add(d)
        self._strayed = d
        t = self.guide.display.target(d.of)
        mend = t.mend if t is not None else ""

        def chosen(answer: Mapping[str, Any]) -> None:
            said = answer.get("answer")
            if said == LEAVE:
                self.leave()
            elif mend and said == mend:
                self.guide.display.mend(d.of)
            else:
                self._enter(step.name)

        turn = self._turn
        self._call(
            lambda: self.guide.ask(
                d.say,
                d.at if d.at and self._there_now(d.at) else "",
                choices=(*((mend,) if mend else ()), BACK, LEAVE),
                spoken=d.spoken,
                wait=MAX_WAIT_SECONDS,
            ),
            chosen,
        )
        if turn != self._turn:
            return
        self.cursor.tell("step")
        if self.person is not None:
            self._soon(lambda: self._put_right(d))
        self._soon(lambda: self._mind(step))

    def _put_right(self, d: Detour) -> None:
        if self.person.ready():
            self._by_person(lambda: self.person.mend(d))
        else:
            self._soon(lambda: self._put_right(d))

    def _stray(self, step: ScriptStep, d: Detour) -> None:
        """In a test: the person goes astray on purpose, and the run has to notice."""
        self._tried.add(d)

        def missed() -> None:
            self._by_person(lambda: self.person.mend(d))
            self._result(Result(FAILED, f"a detour was not noticed ({d.when}: {d.of})"))

        def wait(looks: int) -> None:  # ends when it is noticed: that is another turn
            self._soon(lambda: wait(looks - 1)) if looks else missed()

        if self._by_person(lambda: self.person.stray(d)):
            wait(2 * TRIES)

    def _by_person(self, does: Callable[[], None]) -> bool:
        """What a test's person does; a failure is the step's result."""
        try:
            does()
        except Exception as exc:  # noqa: BLE001 - the test's result says it
            self._stuck(str(exc) or type(exc).__name__)
            return False
        return True

    def _look_out(self, step: ScriptStep) -> None:
        """On, as with Next, once what the step waits for is on the screen."""
        t = self.guide.display.target(step.until)
        if t is not None and t.visible and self.guide.asking:
            self._rest()
            self.guide.take_back()
            self._answered(step, {})
        else:
            self._soon(lambda: self._look_out(step))

    def _play(self, step: ScriptStep) -> None:
        """Its callout is open and waits for nobody: on, when its words are over."""
        self._playing = True
        self._talk_changed()

    def _talk_changed(self) -> None:
        if not self._playing:
            return
        talk = self.guide.talk
        why = talk.over
        if self._planned is not None and self._planned[0] != why:
            self._unplan()
        if not why or self._planned is not None:
            return
        step, turn = self.script.step(self.cursor.at), self._turn
        wait = BETWEEN + (0 if why == SAID else reading_time(step, talk.speaker.pace))

        def over() -> None:
            self._planned = None
            if turn == self._turn and self._playing and self.guide.state == DRIVING:
                self._playing = False
                self._answered(step, {})

        self._planned = why, self.guide.display.after(wait * self.hurry, over)

    def _unplan(self) -> None:
        planned, self._planned = self._planned, None
        if planned is not None:
            planned[1]()

    def _act(self, step: ScriptStep) -> None:
        """A test's person, once the question is there."""
        if not self.guide.asking or not self.person.ready():
            self._soon(lambda: self._act(step))
            return
        astray = next((d for d in step.detour if d not in self._tried), None)
        if astray is not None:
            self._stray(step, astray)
        else:
            self._by_person(lambda: self.person.act(step))

    def _answered(self, step: ScriptStep, answer: Mapping[str, Any]) -> None:
        if self.person is None and "moved" in answer:  # it waited for a press in the review
            self._follow(again=True)
            return
        if self.person is None and not self._has(step):
            self._missing(step)
            return
        self.done.add(step.name)
        self._waits = False
        if self.person is None:
            self._on()
        else:
            self._still = False
            self._check(step, answer, TRIES)

    def _check(self, step: ScriptStep, answer: Mapping[str, Any], tries: int) -> None:
        if not step.expect:
            self._result(Result(NOT_CHECKED))
            return
        wrong = problems(step.expect, self.guide, answer, self._before_step)
        if wrong and tries:
            self._soon(lambda: self._check(step, answer, tries - 1))
        elif not wrong and step.expect.changes and not self._still:
            # on its way: it counts once it stands still, or what only flickers would pass
            self._still = self.person.ready()
            self._soon(lambda: self._check(step, answer, tries))
        else:
            self._result(Result(FAILED if wrong else PASSED, "; ".join(wrong)))

    def _result(self, result: Result) -> None:
        self.results[self.cursor.at] = result
        self._on()

    def _there_now(self, target: str) -> bool:
        t = self.guide.display.target(target)
        return t is not None and t.visible

    def _has(self, step: ScriptStep) -> bool:
        return not step.needs or self._there_now(step.needs)

    def _missing(self, step: ScriptStep) -> None:
        """What the next steps need is not there: said, and the person's to decide."""
        self._rest()
        self.guide.take_back()
        later = self.guide.ask(
            step.missing,
            step.target if step.target and self._there_now(step.target) else "",
            choices=(WAIT_FOR, WITHOUT),
            wait=MAX_WAIT_SECONDS,
        )

        def chosen(answer: Mapping[str, Any]) -> None:
            self._on() if answer.get("answer") == WITHOUT else self._enter(step.name)

        self._hear(later, chosen)
        if step.until:
            self._look_out(step)  # it may still come

    def _on(self) -> None:
        names = self.cursor.steps
        ahead = names[names.index(self.cursor.at) + 1 :] if self.cursor.at else names
        steps = (self.script.step(n) for n in ahead)
        after = next((s.name for s in steps if not s.only_if or self._there_now(s.only_if)), None)
        if after is None:
            self.finish()
        else:
            self._enter(after)

    def _stuck(self, why: str) -> None:
        """The step cannot be shown. A person reads why and goes on; a test has failed there."""
        if self.person is not None:
            self._result(Result(FAILED, why))
            return
        self.guide.take_back()
        self._rest()
        if self.guide.state == DRIVING:  # said where the person looks, and they go on from there
            later = self.guide.ask(
                f"This step cannot be shown now.\n\n{why[:MAX_WHY]}",
                choices=(NEXT_STEP, LEAVE),
                wait=MAX_WAIT_SECONDS,
            )
            self._hear(later, lambda a: self.leave() if a.get("answer") == LEAVE else self._on())
        self.problem = why
        self.cursor.tell("step")

    # ---- the guide's answers -------------------------------------------------------------------
    def _soon(self, call: Callable[[], None]) -> None:
        turn = self._turn
        self.guide.display.after(SETTLE, lambda: call() if turn == self._turn else None)

    def _call(
        self, ask: Callable[[], Later | dict[str, Any]], then: Callable[[Mapping[str, Any]], None]
    ) -> None:
        try:
            later = ask()
        except GuideError as exc:
            self._stuck(str(exc))
            return
        self._hear(later, then)

    def _hear(self, later: Later, then: Callable[[Mapping[str, Any]], None]) -> None:
        turn = self._turn

        def heard(result: Any, error: bool) -> None:
            if turn != self._turn:
                return
            if error:
                self._stuck(str(result))
            elif result.get("waiting"):  # the time limit, or another caller waits: ask on
                self._soon(lambda: self._hear(self.guide.answer(MAX_WAIT_SECONDS), then))
            elif not (result.get(STOPPED) or result.get(IDLE)):  # else ``_guide_changed`` knows
                then(result)

        if isinstance(later, Later):
            later.then(heard)
        else:
            heard(later, False)

    # ---- paused ----------------------------------------------------------------------------------
    def _hold(self) -> None:
        """Paused just now: the voice stops, and the ways on are offered."""
        self._there = self._shown()
        self._rest()
        self._held = True
        if self._there:  # else its words go on where they would have
            self._place = self.guide.talk.hold()
        self._offer_ways()

    def _offer_ways(self) -> None:
        step = self.script.step(self.cursor.at)
        ways = [CARRY_ON, EARLIER, ASK, ADVANCES[other(self.advance)].title, STOP]
        if not self.cursor.previous:
            ways.remove(EARLIER)
        self.guide.aside(
            step.text or step.question,
            self._at(step),
            ways,
            self._chosen,
            f"Paused, step {self.cursor.number} of {len(self.cursor.steps)}",
            keep=step.keeps,
        )

    def _at(self, step: ScriptStep) -> str | None:
        """Where the pause is shown: at the step's target while that is there."""
        there = self.guide.display.target(step.target) if step.target and self._there else None
        return step.target if there is not None and there.visible else None

    def _chosen(self, kind: str, value: str) -> None:
        """What the person chose while it is paused."""
        if kind == "reply":
            self.guide.tell(value)
        elif value == CARRY_ON:
            self.guide.carry_on()
        elif value == EARLIER:
            self._enter(self.cursor.previous)
        elif value == STOP:
            self.guide.stop()
        elif value == ADVANCES[other(self.advance)].title:
            self.set_advance(other(self.advance))
            self.guide.carry_on()
        else:  # Ask, and Ask again
            step = self.script.step(self.cursor.at)
            words = step.text or step.question
            question = "What would you like to ask?"
            self.guide.aside(words, self._at(step), (CARRY_ON,), self._chosen, question, reply=True)

    def _asked(self, text: str, sent: bool) -> None:
        """They asked an agent something, here or with the capture window's Go."""
        if self._held:
            at = self._at(self.script.step(self.cursor.at))
            said = f"You asked: {text[:MAX_WHY]}"
            self.guide.aside(said, at, (CARRY_ON,), self._chosen, SENT if sent else NOT_SENT)

    def _go_on(self) -> None:
        """The person carries on."""
        step, given = self.script.step(self.cursor.at), self.guide.meanwhile
        if step.wait == VERDICT and given:
            self._rest()
            self._answered(step, given)
        else:
            self._enter(step.name, self._place)

    # ---- the review, moved by hand ---------------------------------------------------------------
    def _step_in_view(self) -> str | None:
        at = self.guide.review()
        if at is None:
            return None
        what = at.get("change") or at.get("finding", "")
        return self.script.at(what, at.get("step", ""), self.cursor.at)

    def _review_moved(self) -> None:
        """By the person, if a question is open or the guide is paused; else the script did it."""
        theirs = self.guide.asking or self.guide.state == PAUSED
        if self.person is None and self.running and self.guide.state != OFFERED and theirs:
            turn = self._turn  # if it was the press a step waits for, the script has moved by then
            self.guide.display.after(0, lambda: self._follow() if turn == self._turn else None)

    def _follow(self, again: bool = False) -> None:
        """To the step for where the review is. ``again``: the question is gone, so also if that
        is the present one."""
        step, at = self._step_in_view(), self.guide.review()
        now = self.script.step(self.cursor.at).place if self.cursor.at else None
        if step is not None:
            if self._held and self.advance == CONTINUOUS:  # they look around: it waits there
                if step != self.cursor.at:
                    self._there, self._place = False, None
                    self.cursor.go(step)
                    self._offer_ways()
            elif again or self._astray or step != self.cursor.at:
                self._enter(step)
        elif at is None and now is None and not again:
            return  # the review was put away at a step that is not about it
        elif again or not self._astray:
            self._say_astray(at)

    def _say_astray(self, at: Mapping[str, Any] | None) -> None:
        self._rest()
        self._astray = True
        where = "The review is closed" if at is None else f"You are at **{at.get('step')}**"
        title = self.script.step(self.cursor.at).title if self.cursor.at else self.script.title
        if self.guide.state == PAUSED:
            self.guide.carry_on()
        self.guide.take_back()
        self.problem = f"{where.replace('*', '')} in the main window: no step of this script."
        self._call(
            lambda: self.guide.ask(
                f"{where}, and this script has no step for that. It waits at **{title}**. "
                "Look around as long as you like.",
                choices=(BACK, LEAVE),
                wait=MAX_WAIT_SECONDS,
            ),
            lambda a: self.leave() if a.get("answer") == LEAVE else self._enter(self.cursor.at),
        )
        self.cursor.tell("step")

    def _guide_changed(self) -> None:
        state = self.guide.state
        if self.running and state == PAUSED and self.cursor.at and not self._held:
            self._hold()
        elif self._held and state == DRIVING:
            self._go_on()
        if self.running and state in (STOPPED, IDLE):
            self._rest()
            self.running, self.ended = False, HALTED
            self.cursor.tell("end")
        elif self.running:
            self.cursor.tell("state")

    # ---- what a window shows -------------------------------------------------------------------
    def strip(self) -> Strip:
        marks = tuple(
            Mark(
                s.name,
                s.title,
                NOW
                if s.name == self.cursor.at and not self.ended
                else DONE
                if s.name in self.done
                else AHEAD,
                PERSON if s.wait in (PRESS, VERDICT) or is_question(s.question) else GUIDE,
                s.key,
                self.results[s.name].state if s.name in self.results else "",
                self.results[s.name].why if s.name in self.results else "",
                waits=s.wait in (PRESS, VERDICT),
            )
            for s in self.script.steps
        )
        last = self.cursor.next is None
        return Strip(
            self.script.title,
            marks,
            self.cursor.at,
            end=self.ended or "End",
            ended=self.ended,
            about="Test of a script" if self.person is not None else "Script",
            lanes=((GUIDE, self._voice()), (PERSON, "You")),
            can_previous=bool(self.cursor.at) and not self.ended,
            can_next=self.resumable or (not self.ended and self.guide.state != OFFERED),
            next_says="Go on"
            if self.resumable
            else "Finish"
            if last
            else "Next"
            if self.running or self.ended
            else "Begin",
        )

    def _voice(self) -> str:
        """Who leads, for the lane: the voice by its name ("Ada (local)" is Ada), if one speaks."""
        talk = self.guide.talk
        silent = talk.row(SPEAKING).choice == NOT_AT_ALL
        return "Guide" if silent else talk.speaker.who() or "Guide"

    def notes(self) -> Notes:
        at = self.cursor.at
        if self.ended:
            return Notes(self.ended, tuple(self._outcome()), problem=self.problem, over=True)
        if not at:
            offered = self.running and self.guide.state == OFFERED
            return Notes(
                self.script.title,
                (Piece(self.script.about),) if self.script.about else (),
                self.script.steps[0].title,
                self.script.steps[0].spoken or self.script.steps[0].text,
                "Start, in the main window" if offered else "",
                problem=self.problem,
                do="Press Start in the main window" if offered else "",
                spoken=clean(self.script.spoken),
            )
        step = self.script.step(at)
        waits = do = ""
        if step.wait == VERDICT:
            waits = "A verdict. It is given in the main window."
            do = "Give your verdict in the main window"
        elif step.wait == PRESS:
            t = self.guide.display.target(step.target)
            name = t.title if t else step.target
            waits, do = f"A press on: {name}", f"Click {name}"
        if self.problem:
            do = ""  # there is nothing to click: one may go on
        if self.guide.state == PAUSED:
            waits = "Paused. Carry on in the main window, or go to a step here."
            do = "Carry on in the main window"
        after = self.script.step(self.cursor.next) if self.cursor.next else None
        return Notes(
            step.title,
            tuple(
                p
                for p in (
                    Piece(step.text),
                    Piece(step.expect.sees, "What you should see"),
                    Piece(step.question, "The question"),
                )
                if p.text
            ),
            after.title if after else "",
            (after.spoken or after.text) if after else "",
            waits,
            problem=self.problem,
            do=do,
            spoken=clean(step.spoken) or speakable(step.text),
            coming=self.running
            and self.guide.state == DRIVING
            and not self.problem
            and not self._shown(),
        )

    def _outcome(self) -> list[Piece]:
        if self.person is None:
            left = [s.title for s in self.script.steps if s.name not in self.done]
            return [Piece(", ".join(left), "Not done")] if left else []
        failed = [
            Piece(self.results[s.name].why, f"{s.title}: failed")
            for s in self.script.steps
            if s.name in self.results and self.results[s.name].state == FAILED
        ]
        return failed or [Piece("Each step that was checked did what the script expects of it.")]

    def describe(self) -> dict[str, Any] | None:
        """For an agent: the script and where it is, so that it can go on there if the person
        leaves the script and accepts it."""
        out: dict[str, Any] = {"title": self.script.title, "leads": self.running}
        if at := self.cursor.at:
            out["step"] = self.script.step(at).title
        if self._held:
            out["paused"] = True
        if self.ended:
            out["ended"] = self.ended
        return out

    @staticmethod
    def words_of(s: Script) -> list[tuple[str, str, str, str, str]]:
        """Everything it will say: what is shown, its two tiers for the ear, and the question
        with its own words for the ear.
        What is said on a detour too: it may not wait for its voice either. And on a repeat the
        steps in all their words, for the person who asks to have one explained again."""
        again = [x for x in s.whole if s.left_out(x.name)]
        return [
            (offer_text(BY, s.title, s.about), s.spoken, "", "", ""),
            *(
                (x.text, x.spoken, x.spoken_more, x.question, x.spoken_question)
                for x in (*s.steps, *again)
            ),
            *((d.say, d.spoken, "", "", "") for x in s.steps for d in x.detour),
        ]

    def report(self) -> list[str]:
        """A test's results, a line each."""
        out = []
        for s in self.script.steps:
            r = self.results.get(s.name, Result(NOT_CHECKED, "it was not reached"))
            out.append(f"{r.state:<12} {s.name}: {s.title}" + (f" ({r.why})" if r.why else ""))
        return out
