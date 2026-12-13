"""A guide that follows a script, for a person or as a test (no Qt; qt-graphkit D49, proposed).

``ScriptRun`` drives a ``Guide`` by the same calls an agent has (start, press, ask), so every rule
of the guide holds: the person accepts the start in their window, Stop ends it, what saves is theirs
to press. It is a ``Track``: a window shows its strip, and the person may go to any step. What an
earlier step did is not undone by going back; a step says in ``press`` how to get to where it
points, so it can be entered from anywhere.

**Left and taken up again.** The person may leave it at any step (``leave``, or the guide's Stop);
then they, or an agent they accept, go on from there. ``resume`` takes it up again at the step in
view. **The review moved by hand:** the script follows to its step for that place. If it has none
it says so, and waits until it is let go on or left.

**As a test** it is given a ``Person``: the test's own stand-in, which answers and presses. An app
never gives one. Then each step's ``expect`` is checked after it, and the strip says passed, failed
or not checked. A step that fails does not end the test.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from graphkit_core.guide import (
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
from graphkit_core.sequence.script import NEXT, PRESS, VERDICT, Expect, Script, ScriptStep
from graphkit_core.sequence.track import START, Cursor, Notes, Piece, Track
from graphkit_core.tools import Later

GUIDE, PERSON = "guide", "person"  # the lanes
LANES = ((GUIDE, "Guide"), (PERSON, "Person"))
SETTLE = 0.1  # seconds for the window to follow a press, and between two looks at what is expected
BY = "A script"  # would like to show you...
FINISHED, LEFT, HALTED = "Finished", "Left", "Stopped"
MAX_WHY = 300
BACK, LEAVE = "Back to the script", "Leave the script"
TRIES = 20  # looks, before what is expected has failed


class Person(Protocol):
    """Who answers in a test."""

    def start(self) -> None: ...  # accept the guide
    def act(self, step: ScriptStep) -> None: ...  # do what the step waits for


@dataclass(frozen=True)
class Result:
    state: str  # passed, failed, not checked
    why: str = ""


def problems(expect: Expect, guide: Guide, answer: Mapping[str, Any]) -> list[str]:
    """What is not as expected, in words (none: all of it is)."""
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
        guide.watchers.append(self._guide_changed)
        guide.movers.append(self._review_moved)
        guide.script = self.describe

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
            if at and not self.problem and self.guide.asking and self.script.step(at).wait == NEXT:
                self.done.add(at)  # it was shown, and this is the Next it waits for
            if self.cursor.next is None:
                self.finish()
            else:
                self.go(self.cursor.next)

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
        self._turn += 1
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
            if self.guide.script == self.describe:
                self.guide.script = lambda: None

    # ---- from step to step ---------------------------------------------------------------------
    def _fresh(self) -> None:
        self._turn += 1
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
            later = self.guide.start(s.title, s.about, s.spoken, MAX_WAIT_SECONDS, by=BY)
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

    def _enter(self, name: str) -> None:
        self._turn += 1
        self.problem, self._astray = "", False
        if self.guide.state == PAUSED:  # only a person's move comes here while it is paused
            self.guide.carry_on()
        self.guide.take_back()
        if not self.cursor.go(name):
            self.cursor.tell("step")
        if name != START:
            step = self.script.step(name)
            self._press(step, step.press)

    def _press(self, step: ScriptStep, left: tuple[str, ...]) -> None:
        """Get to where the step points: what the guide may press, and is not on already."""
        while left and (t := self.guide.display.target(left[0])) is not None and t.checked:
            left = left[1:]
        if not left:
            self._ask(step)
            return

        def rest() -> None:
            self._press(step, left[1:])

        self._call(lambda: self.guide.press(left[0], "on"), lambda _r: self._soon(rest))

    def _ask(self, step: ScriptStep) -> None:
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
                wait=MAX_WAIT_SECONDS,
            ),
            lambda answer: self._answered(step, answer),
        )
        if self.person is not None and self.running:
            self._soon(lambda: self._act(step))

    def _act(self, step: ScriptStep) -> None:
        """A test's person, once the question is there."""
        if not self.guide.asking:
            self._soon(lambda: self._act(step))
            return
        try:
            self.person.act(step)
        except Exception as exc:  # noqa: BLE001 - the test's result says it
            self._stuck(str(exc) or type(exc).__name__)

    def _answered(self, step: ScriptStep, answer: Mapping[str, Any]) -> None:
        if self.person is None and "moved" in answer:  # it waited for a press in the review
            self._follow(again=True)
            return
        self.done.add(step.name)
        if self.person is None:
            self._on()
        else:
            self._check(step, answer, TRIES)

    def _check(self, step: ScriptStep, answer: Mapping[str, Any], tries: int) -> None:
        if not step.expect:
            self._result(Result(NOT_CHECKED))
            return
        wrong = problems(step.expect, self.guide, answer)
        if wrong and tries:
            self._soon(lambda: self._check(step, answer, tries - 1))
        else:
            self._result(Result(FAILED if wrong else PASSED, "; ".join(wrong)))

    def _result(self, result: Result) -> None:
        self.results[self.cursor.at] = result
        self._on()

    def _on(self) -> None:
        after = self.cursor.next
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
        self._turn += 1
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
            if error and self.guide.state == PAUSED:
                self._soon(self._carry_on)
            elif error:
                self._stuck(str(result))
            elif result.get("waiting"):  # the time limit, or another caller waits: ask on
                self._soon(lambda: self._hear(self.guide.answer(MAX_WAIT_SECONDS), then))
            elif not (result.get(STOPPED) or result.get(IDLE)):  # else ``_guide_changed`` knows
                then(result)

        later.then(heard)

    def _carry_on(self) -> None:
        """The person used the window: wait until they let it go on, then this step again."""
        if self.guide.state == PAUSED:
            later = self.guide.answer(MAX_WAIT_SECONDS)
            self._hear(later, lambda _answer: self._enter(self.cursor.at))
        elif self.guide.state == DRIVING:
            self._enter(self.cursor.at)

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
            if again or self._astray or step != self.cursor.at:
                self._enter(step)
        elif at is None and now is None and not again:
            return  # the review was put away at a step that is not about it
        elif again or not self._astray:
            self._say_astray(at)

    def _say_astray(self, at: Mapping[str, Any] | None) -> None:
        self._turn += 1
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
        if self.running and state in (STOPPED, IDLE):
            self._turn += 1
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
                GUIDE if s.wait not in (PRESS, VERDICT) else PERSON,
                s.key,
                self.results[s.name].state if s.name in self.results else "",
                self.results[s.name].why if s.name in self.results else "",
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
            lanes=LANES,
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
            )
        step = self.script.step(at)
        waits = {PRESS: "", VERDICT: "A verdict. It is given in the main window."}.get(
            step.wait, ""
        )
        if step.wait == PRESS:
            t = self.guide.display.target(step.target)
            waits = f"A press on: {t.title if t else step.target}"
        if self.guide.state == PAUSED:
            waits = "Paused: the main window was used. Carry on there, or go to a step here."
        after = self.script.step(self.cursor.next) if self.cursor.next else None
        return Notes(
            step.title,
            tuple(p for p in (Piece(step.text), Piece(step.question, "The question")) if p.text),
            after.title if after else "",
            (after.spoken or after.text) if after else "",
            waits,
            problem=self.problem,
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
        if self.ended:
            out["ended"] = self.ended
        return out

    @staticmethod
    def words_of(s: Script) -> list[tuple[str, str, str, str]]:
        """Everything it will say: what is shown, its two tiers for the ear, and the question."""
        return [
            (offer_text(BY, s.title, s.about), s.spoken, "", ""),
            *((x.text, x.spoken, x.spoken_more, x.question) for x in s.steps),
        ]

    def report(self) -> list[str]:
        """A test's results, a line each."""
        out = []
        for s in self.script.steps:
            r = self.results.get(s.name, Result(NOT_CHECKED, "it was not reached"))
            out.append(f"{r.state:<12} {s.name}: {s.title}" + (f" ({r.why})" if r.why else ""))
        return out
