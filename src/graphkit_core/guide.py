"""Guided display (no Qt): an agent shows the person something in the running window.

The agent moves a pointer of its own to a named **target** (a button, a list's row, a node),
which lights up, explains it in a **callout** beside it, asks a question there and gets the
answer, and presses the targets that only change what is shown. The person watches, and stays in
charge. This module holds the rules; a host draws (``Display``: qt-graphkit's ``GuideDisplay``).

The rules:
- Nothing starts without the person: ``guide_start`` asks them, in the window.
- Targets are named, never screen positions. A target is the person's alone to press unless the
  host registered it as ``safe`` (it only changes what is shown). The agent may point at any.
- The person's own click or key press **pauses** the guide, and only they carry on. While a
  question is open it is their turn: what they do in the window does not pause it.
- A callout that waits for a press, or for a verdict, goes away as soon as that has happened: what
  it said was about the step before it.
- **Stop** is always on the marker. After it, the agent's calls that change the view are refused
  (``refuse``), in this module's tools and the others, until the person accepts a new start.
- The person accepts **who** leads. While a guide script leads (D49), an agent may read where it is
  (``guide_targets``) and look, but takes no step, answers nothing and cannot end it; once the
  person has left the script, it may ask with ``guide_start``.
- **Asked during a script** (D59). What the person asks while a script leads pauses it, and then the
  agent may answer in the window (``may_answer``): point, ask and mark, not press. That ends when
  they carry on.
- A guide nobody has driven for ``IDLE_SECONDS`` ends by itself.

A call that waits (for the pointer to arrive, for an answer) returns a ``tools.Later``. An answer
that comes after the call's time limit is kept: ``guide_answer`` gets it.

**Marks** (``graphkit_core.marks``) work without a guide: the person numbers things on the screen,
and ``guide_marks`` tells the agent what each number is. A mark is a target too (``mark:1``).

**What the person says** (``graphkit_core.heard``, D51): ``guide_heard`` waits for the next sentence
they send from the capture window. It works without a start, and allows nothing more.

**Speaking, Listening, Selecting** (``graphkit_core.talk``): the guide tells ``talk`` which callout
is open, so it can be read aloud (``spoken``, the summary, then ``spoken_more``, the rest), and
which comes next, so its recording can be made while the pointer is on its way. An agent reads the
three rows with ``guide_targets``. Nothing here lets an agent change one: they are the person's.

**Cues** (``graphkit_core.cues``, D53) light up nodes while the words that name them are said.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import wraps
from typing import Any, Protocol

from graphkit_core.components import words as W
from graphkit_core.cues import CUES_SCHEMA, Cue, CueError, CueRun, read_cues
from graphkit_core.heard import KEPT, Heard, sentence
from graphkit_core.marks import AGENT, PERSON, Marks
from graphkit_core.speaking_box.referred import ALONE, Around
from graphkit_core.talk import Talk
from graphkit_core.tools import Later, Picture, ToolSpec, grouped

GROUP = "guide"
IDLE, OFFERED, DRIVING, PAUSED, STOPPED = "idle", "offered", "driving", "paused", "stopped"
MOVES = ("step:", "order.", "first", "previous", "next", "final")  # through a finding's steps
REVIEW = ("review.", *(f"lenses.{m}" for m in MOVES))  # so the targets of a review begin
AWAY = {"order": None, "step": None, "note": "the review is not in view"}
AN_AGENT = "An agent"
START, NOT_NOW, NEXT = "Start", "Not now", "Next"
SCRIPT_LEADS = (
    "The person started a guide script ({title}) and it leads, not you. guide_targets says where "
    "it is. If they ask you something (guide_heard), it pauses, and you may answer with "
    "guide_point or guide_ask until they carry on. Only they can leave it; then guide_start asks "
    "whether you may go on from there."
)
CARRY_ON, ASK_MORE = "Carry on", "Ask again"  # under an agent's answer during a script
WAIT_SECONDS, MAX_WAIT_SECONDS = 25, 300  # unsaid: within a client's own 30 s limit
IDLE_SECONDS = 600.0
MAX_TEXT, MAX_TITLE = 600, 80
MAX_MORE, MAX_QUESTION = 1200, 300  # of the spoken rest, and of a question shown apart
MAX_CHOICES, MAX_CHOICE = 5, 40

GUIDE_PROMPT = """\
To show the person something in their window, start with guide_start (they must accept), read the \
target names with guide_targets, then take small steps: guide_point to explain one thing beside \
it, guide_press to do a step for them, guide_ask to check they follow or to let them choose. One \
idea per callout, in plain words, saying what they see. A target with "person_only" is theirs to \
press: point at it and ask with until_pressed, or, where a verdict is wanted, with until_verdict. \
The person may have callouts read aloud, so give \
both tiers with every text: spoken is the summary, one sentence that is enough by itself; \
spoken_more is the rest, two to four sentences that go on from it and do not repeat it. They hear \
the summary, and the rest when they ask for it. Write both for the ear: whole words, no code, \
symbols or file names. They may be sent to a speech service, so leave out anything private. Over \
the graph, give cues too: each lights up nodes when the voice comes to the words that name them. \
In guide_ask put the explanation in text and the question itself in question. If a call says the \
guide is paused, the person is using the window: wait with guide_answer. If it says stopped, \
stop, and talk to them in the chat. End with guide_stop."""


# what stands in the way of a target: the person hid it, it is greyed, what holds it is at rest, or
# the editor of what holds it is open and may be taken for it
HIDDEN, GREYED, CLOSED, EDITOR = STANDS = ("hidden", "greyed", "closed", "editor")


class GuideError(RuntimeError):
    """Why a step cannot be taken now, in words for the agent."""


@dataclass(frozen=True)
class Target:
    """Something in the window with a name. ``safe``: pressing it only changes what is shown."""

    name: str
    title: str
    kind: str = "button"
    safe: bool = False
    visible: bool = True
    enabled: bool = True
    checked: bool | None = None  # a button that stays down, a check box: its state
    note: str = ""
    away: bool = False  # on a page that shows another part now (the person scrolled on)
    # what stands in the way of using it, one of ``STANDS`` ("": nothing); ``stands_so`` counts
    # greyed too
    stands: str = ""
    mend: str = ""  # what the person can choose to put that right, in words ("": nothing here)

    @property
    def stands_so(self) -> str:
        return self.stands or ("" if self.enabled else GREYED)

    def describe(self) -> dict[str, Any]:
        out: dict[str, Any] = {"target": self.name, "title": self.title, "kind": self.kind}
        if not self.safe:
            out["person_only"] = True
        if not self.visible:
            out["visible"] = False
        if not self.enabled:
            out["enabled"] = False
        if self.checked is not None:
            out["checked"] = self.checked
        if self.stands:
            out["stands"] = self.stands
        if self.note:
            out["note"] = self.note
        return out


class Display(Protocol):
    """What the guide needs of a window. Every call is made on the thread that draws it."""

    def targets(self, within: str = "", limit: int = 100) -> list[Target]: ...
    def target(self, name: str) -> Target | None: ...  # None: no such target now
    def move_to(self, name: str, arrived: Callable[[], None]) -> None: ...  # glide, light up
    def halt(self) -> None: ...  # stop a movement where it is; ``arrived`` is not called
    # run the target's real action; ``by``: who presses (``components.words``: hand, script, agent)
    def press(self, name: str, by: str = "hand") -> None: ...
    def reveal(self, name: str) -> bool: ...  # bring up what holds it (a hidden panel); True: wait
    def callout(  # at the pointer's target, or (at None) on its own; ``answer(kind, value)``
        self,
        text: str,
        at: str | None,
        choices: Sequence[str],
        reply: bool,
        answer: Callable[[str, str], None] | None,
        question: str = "",  # shown apart from the text, above the answers
        keep: Sequence[str] = (),  # targets it should not cover: its cues, and what is in scope
    ) -> None: ...
    # a display may also have ``prepare(text, choices, question, keep, around)``, called before
    # ``move_to``, or ``callout`` at no target: what the callout will hold when it arrives, for one
    # that goes along (qt-graphkit D103), and what else the step refers to
    # (``speaking_box.referred.Around``)
    def show_cues(self, begun: Sequence[Cue]) -> None: ...  # the last strong; none: as before
    def settle(self, said: str) -> None: ...  # the question has its answer ("": close it)
    def watch(self, name: str, pressed: Callable[[], None]) -> Callable[[], None]: ...
    def marker(self, state: str, title: str) -> None: ...  # with Stop, and Carry on if paused
    def after(self, seconds: float, call: Callable[[], None]) -> Callable[[], None]: ...
    def picture(self, max_side: int) -> bytes: ...  # the whole window, as PNG
    def about(self, name: str) -> dict[str, Any]: ...  # what a marked thing is, in detail
    def clear(self) -> None: ...  # the pointer, the light, the callout and the marker: gone
    def mend(self, name: str) -> None: ...  # the person chose the target's ``mend``: do it
    # how a target is drawn now, without the guide's own parts (None: it is not on the screen),
    # and whether two such looks differ to the eye; only a test asks
    def look(self, name: str) -> object: ...
    def differ(self, before: object, after: object) -> bool: ...


class Guide:
    def __init__(self, display: Display) -> None:
        self.display = display
        self.marks = Marks()
        self.talk = Talk()  # a host gives it a voice
        self.talk.cues = CueRun(display.after, lambda begun: self.display.show_cues(begun))
        self.heard = Heard(display.after, AN_AGENT)
        # what the window shows now, in a few facts: a host says
        self.view: Callable[[], Mapping[str, Any]] = dict
        self.state = IDLE
        self.title = ""
        self.by = AN_AGENT  # who leads, as the person reads it
        self.last_answer: dict[str, Any] | None = None  # kept until the next question
        self._before_offer = IDLE
        self._open = False  # a question is on the screen
        self.choices: tuple[str, ...] = ()  # the open question's
        self.said = 0  # how many callouts there were
        self._waiter: Later | None = None  # the call waiting for the person
        self._move: Later | None = None  # the call waiting for the pointer
        self._cancel_wait: Callable[[], None] | None = None
        self._cancel_idle: Callable[[], None] | None = None
        self._unwatch: Callable[[], None] | None = None
        self._for_verdict = False  # the open question ends with a verdict
        self._pressing = ""  # the target the open question waits to see pressed
        # the person asked something while a script leads, and has not carried on
        self.may_answer = False
        self.meanwhile: dict[str, Any] = {}  # the verdict they gave while it was paused
        self._aside: Callable[[str, str], None] | None = None  # who gets the open question's answer
        # of the script that leads: what a press under an agent's answer does (a script says)
        self.on_aside: Callable[[str, str], None] | None = None
        self.askers: list[Callable[[str, bool], None]] = []  # told what they asked, and if it went
        # where the person is in a review that is open (None: none is): a host says
        self.review: Callable[[], Mapping[str, Any] | None] = lambda: None
        self.watchers: list[Callable[[], None]] = []  # called when ``state`` has changed
        self.movers: list[Callable[[], None]] = []  # called when the review has moved
        # the guide script that is open and where it is (None: none is): whoever runs it says
        self.script: Callable[[], Mapping[str, Any] | None] = lambda: None
        # of the script that leads: whether its present step left out what only a first pass says
        # (``sequence.telling``), and saying that step again in all its words
        self.left_out: Callable[[], bool] = lambda: False
        self.explain: Callable[[], None] = lambda: None
        # of the script that leads: the person types an answer to its question (True), or is done
        # with it (False): it waits meanwhile
        self.attend: Callable[[bool], None] = lambda _on: None

    # ---- the person ------------------------------------------------------------------------
    def person_acted(self) -> None:
        """The person clicked or typed in the window, outside the guide's own parts."""
        if self.state == DRIVING and not self._open:
            self._set(PAUSED)
            self._halt("Paused: the person is using the window. Wait with guide_answer.")

    @property
    def can_pause(self) -> bool:
        """The marker offers Pause: a script leads, and the person has let it."""
        return self.scripted and self.state == DRIVING

    def pause(self) -> None:
        """The person's Pause, also while a script's question is open: it is taken back."""
        if self.state != DRIVING:
            return
        if asked := self._open:
            self._close_question()
        self._set(PAUSED)
        self._halt("Paused by the person. Wait with guide_answer.")
        if asked:
            self._tell({"taken_back": True}, keep=False)

    def aside(
        self,
        text: str,
        at: str | None,
        choices: Sequence[str],
        answer: Callable[[str, str], None],
        question: str = "",
        reply: bool = False,
        keep: Sequence[str] = (),
    ) -> None:
        """While it is paused, whoever leads shows a callout that is not read aloud; ``answer(kind,
        value)`` gets what the person chose or wrote. No tool does this."""
        if self.state != PAUSED:
            raise GuideError("not paused")
        self._close_question()
        self._open, self.choices, self._aside = True, tuple(choices), answer
        self.said += 1
        self.display.callout(text, at, choices, reply, self._answered, question, keep)

    def tell(self, text: str) -> bool:
        """The person says something that answers no question: whether an agent listens."""
        marks = [
            {"number": m.number, "target": m.target, "title": m.title}
            for m in self.marks
            if m.by == PERSON
        ]
        view = dict(self.view())
        if (at := self.review()) is not None:
            view["review"] = dict(at)
        if during := self.scripted and self.state != OFFERED:
            view["script"] = dict(self.script() or {})
            self.pause()
        sent = self.heard.send(sentence(text, marks, view))
        if during:
            self.may_answer = sent
            for asked in list(self.askers):
                asked(text, sent)
        return sent

    def verdict_given(self, facts: Mapping[str, Any]) -> None:
        """The host tells that the person gave a verdict just now (it is written already)."""
        if self._for_verdict:
            self._answered("verdict", "", facts)
        elif self.state == PAUSED:
            self.meanwhile = dict(facts)

    def review_moved(self) -> None:
        """The host tells that the review is at another step or in another order. A question that
        waits for a press in the review is over then, unless that press is what moved it (which
        is known only when the press has done its work)."""
        self._moved_away()
        for moved in list(self.movers):
            moved()

    def _moved_away(self) -> None:
        if not self._open or not self._pressing.startswith(REVIEW):
            return
        asked = self._unwatch

        def over() -> None:
            if self._open and self._unwatch is asked:
                self._answered("moved", "", {"moved": dict(self.review() or AWAY)})

        self.display.after(0, over)

    def choose(self, choice: str) -> None:
        """The person said a choice of the open question (D54), as if they pressed its button. No
        tool does this."""
        if choice in self.choices:
            self._answered("choice", choice)

    @property
    def for_the_hand(self) -> bool:
        """The open question waits for a verdict, or for a press in a review."""
        return self._for_verdict or self._pressing.startswith(REVIEW)

    def carry_on(self) -> None:
        if self.state == PAUSED:
            self._close_question()  # an agent's answer to what they asked, or the script's own
            self._halt("The person carried on.")
            self._tell({"carry_on": True})  # before whoever leads goes on, and asks anew
            self._set(DRIVING)

    def stop(self) -> None:
        """The person's Stop: everything goes, and the agent stays out of the view."""
        if self.state in (IDLE, STOPPED):
            return
        self._end(STOPPED, "The person stopped the guide. Talk to them in the chat.")
        self.talk.stopped()

    def take_up(self, title: str, by: str) -> None:
        """The person lets a guide script go on that they had accepted and left: their own press is
        the consent, so nothing is asked. No tool does this."""
        if self.state in (OFFERED, DRIVING, PAUSED):
            raise GuideError(f"{self.by} is guiding now ({self.title}): Stop ends that")
        self.title, self.by, self.last_answer = _text(title, MAX_TITLE, "title"), by, None
        self._set(DRIVING)

    @property
    def scripted(self) -> bool:
        """A guide script leads (or asks whether it may), and not an agent."""
        return self.by != AN_AGENT and self.state in (OFFERED, DRIVING, PAUSED)

    def agents(self, call: Callable[..., Any], answers: bool = False) -> Callable[..., Any]:
        """``call`` for the tools. What the person accepted was the script, so an agent takes no
        step in it and does not answer, stop or replace it. ``answers``: it may be called to answer
        what the person asked while the script is paused."""

        @wraps(call)
        def checked(*args: Any, **kw: Any) -> Any:
            if self.scripted and not (answers and self.may_answer and self.state == PAUSED):
                raise GuideError(SCRIPT_LEADS.format(title=self.title))
            return call(*args, **kw)

        return checked

    # ---- the agent -------------------------------------------------------------------------
    def start(
        self,
        title: str,
        why: str = "",
        spoken: str = "",
        wait: float = WAIT_SECONDS,
        spoken_more: str = "",
        by: str = "",
        approach: Sequence[str] = (),
    ) -> Later:
        """``approach``: targets the pointer goes along first, to ask beside the last of them (a
        host's own scripts: the person came there, or asked for it; no tool gives it). One that is
        not on the screen is passed over."""
        title = _text(title, MAX_TITLE, "title")
        aloud = _spoken(spoken, spoken_more)
        if self.state in (DRIVING, PAUSED):
            raise GuideError(f"already guiding ({self.title}): guide_stop ends it")
        if self.state == OFFERED:
            raise GuideError("already asked: guide_answer waits for the person")
        self._before_offer, self.title, self.by = self.state, title, by or AN_AGENT
        self._set(OFFERED)
        if why.strip():
            _text(why, MAX_TEXT, "why")
        text = offer_text(self.by, title, why)
        self._approach(tuple(approach), None, lambda at: self._offer(text, at, aloud))
        return self._wait(wait)

    def _offer(self, text: str, at: str | None, aloud: tuple[str, str]) -> None:
        self._question(text, at, (START, NOT_NOW), False, aloud)

    def _approach(
        self, way: tuple[str, ...], at: str | None, then: Callable[[str | None], None]
    ) -> None:
        """Along ``way``, target by target, then ``then(the last one on the screen)``."""
        if not way:
            then(at)
            return
        name, rest = way[0], way[1:]
        t = self.display.target(name)
        if t is not None and t.visible:
            self._go(name, lambda: self._approach(rest, name, then))
        else:
            self._approach(rest, at, then)

    def point(
        self,
        target: str = "",
        text: str = "",
        spoken: str = "",
        spoken_more: str = "",
        cues: Sequence[Cue | Mapping[str, Any]] = (),
        around: Around = ALONE,
    ) -> Later | dict[str, Any]:
        self._may_step()
        if not target and not text.strip():
            raise GuideError("give a target, a text, or both")
        words = _text(text, MAX_TEXT, "text") if text.strip() else ""
        aloud = _spoken(spoken, spoken_more)
        if aloud[0] and not words:
            raise GuideError("spoken goes with a text: the person must be able to read it too")
        tied = self._cues(cues, aloud)
        if not target:
            self._prepare(words, (), "", tied, around)
            self._told(words, None, aloud, tied, around)
            return {"said": True}
        self._visible(target)
        if words:
            self.talk.coming(words, *aloud)
            self._prepare(words, (), "", tied, around)

        def arrived() -> dict[str, Any]:
            if words:
                self._told(words, target, aloud, tied, around)
            now = self.display.target(target)
            if now is not None and now.away:
                return {"at": target, "in_view": False, "note": "the person scrolled elsewhere"}
            return {"at": target}

        return self._go(target, arrived)

    def _told(
        self,
        words: str,
        at: str | None,
        aloud: tuple[str, str],
        cues: Sequence[Cue],
        around: Around = ALONE,
    ) -> None:
        """Say something that is no question. An agent's answer during a script has the person's
        ways on below it."""
        if self.may_answer and self.state == PAUSED and self.on_aside is not None:
            self._question(words, at, (CARRY_ON, ASK_MORE), False, aloud, cues=cues)
            self._aside = self.on_aside
        else:
            self._say(words, at, (), False, None, aloud, cues=cues, around=around)

    def press(self, target: str, want: str = "") -> Later:
        self._may_step()
        self._pressable(target)

        def arrived() -> dict[str, Any]:
            t = self._pressable(target)  # it may have changed on the way
            if want and t.checked is not None and t.checked == (want == "on"):
                return {"pressed": False, "already": want, "target": target}
            # a script's press is the script's, not an agent's (D90)
            self.display.press(target, W.SCRIPT if self.scripted else W.AGENT)
            now = self.display.target(target)
            out: dict[str, Any] = {"pressed": True, "target": target}
            if now is not None and now.checked is not None:
                out["checked"] = now.checked
            return out

        return self._go(target, arrived)

    def ask(
        self,
        text: str = "",
        target: str = "",
        choices: Sequence[str] = (),
        reply: bool = False,
        until_pressed: bool = False,
        spoken: str = "",
        wait: float = WAIT_SECONDS,
        spoken_more: str = "",
        question: str = "",
        until_verdict: bool = False,
        cues: Sequence[Cue | Mapping[str, Any]] = (),
        around: Around = ALONE,
        spoken_question: str = "",
    ) -> Later:
        self._may_step()
        asked = _text(question, MAX_QUESTION, "question") if question.strip() else ""
        words = _text(text, MAX_TEXT, "text") if text.strip() or not asked else ""
        aloud = _spoken(spoken, spoken_more)
        if aloud[0] and not words:
            raise GuideError("spoken goes with a text: the person must be able to read it too")
        asked_aloud = ""
        if spoken_question.strip():
            asked_aloud = _text(spoken_question, MAX_QUESTION, "spoken_question")
            if not asked:
                raise GuideError("spoken_question goes with a question")
        tied = self._cues(cues, aloud)
        offered = tuple(_text(c, MAX_CHOICE, "a choice") for c in choices)
        if len(offered) > MAX_CHOICES or len(set(offered)) != len(offered):
            raise GuideError(f"choices: at most {MAX_CHOICES}, each different")
        if until_pressed and not target:
            raise GuideError("until_pressed needs the target the person should press")
        if not offered and not reply and not until_pressed and not until_verdict:
            offered = (NEXT,)
        if not target:
            self._prepare(words, offered, asked, tied, around)
            self._question(words, None, offered, reply, aloud, asked, tied, around, asked_aloud)
            self._for_verdict = until_verdict
            return self._wait(wait)
        self._visible(target)
        self.talk.coming(words, *aloud, asked, asked_aloud)
        self._prepare(words, offered, asked, tied, around)
        out = Later(_NO_ANSWER)

        def arrived() -> None:
            self._question(words, target, offered, reply, aloud, asked, tied, around, asked_aloud)
            self._for_verdict = until_verdict
            if until_pressed:
                self._pressing = target
                self._unwatch = self.display.watch(target, lambda: self._pressed(target))
            self._wait(wait).then(out.resolve)

        moved = self._go(target, arrived)
        moved.then(lambda result, error: out.resolve(result, True) if error else None)
        return out

    def _pressed(self, target: str) -> None:
        """The person pressed what they were asked to; in a review, also where they are now."""
        facts: dict[str, Any] = {"pressed": target}
        if target.startswith(REVIEW) and (at := self.review()) is not None:
            facts["review"] = dict(at)
        self._answered("pressed", target, facts)

    def answer(self, wait: float = WAIT_SECONDS) -> Later | dict[str, Any]:
        """Wait (on) for the person: the open question's answer, or Carry on when paused."""
        if self._open or self.state == PAUSED:
            return self._wait(wait)
        if self.last_answer is not None:
            return dict(self.last_answer)
        raise GuideError(f"nothing to wait for: the guide is {self.state}")

    def finish(self) -> dict[str, Any]:
        """The agent is done."""
        was = self.state
        if was not in (IDLE, STOPPED):
            self._end(IDLE, "The guide ended.")
        return {"state": self.state, "was": was}

    @property
    def asking(self) -> bool:
        """A question is on the screen."""
        return self._open

    def take_back(self) -> None:
        """Whoever leads goes elsewhere (a person moved a guide script to another step): the open
        question and the movement end without an answer. No tool does this."""
        if self._open and self.state != OFFERED:
            self._close_question()
            self._tell({"taken_back": True}, keep=False)
        self._halt("The guide went to another step.")
        self.talk.callout_gone()
        if self.state in (DRIVING, PAUSED):
            self.display.settle("")

    def describe(self, within: str = "", limit: int = 100) -> dict[str, Any]:
        found = self.display.targets(within, limit + 1)
        out: dict[str, Any] = {"state": self.state}
        if self.title and self.state != IDLE:
            out["title"] = self.title
        if self._open and self._aside is None:
            out["question_open"] = True
        if self.may_answer:
            out["may_answer"] = True
        if (at := self.review()) is not None:
            out["review"] = dict(at)
        if (script := self.script()) is not None:
            out["script"] = dict(script)
        out["talk"] = self.talk.describe()
        out["targets"] = [t.describe() for t in found[:limit]]
        if len(found) > limit:
            out["more"] = f"only {limit} listed: narrow with within, or raise limit"
        return out

    def hear(self, wait: float = WAIT_SECONDS) -> Later:
        """The agent listens for the next sentence."""
        return self.heard.wait(min(max(float(wait), 0.0), MAX_WAIT_SECONDS))

    def marked(self) -> dict[str, Any]:
        """What the person (or the agent) has numbered on the screen now."""
        found = []
        for m in self.marks:
            facts = {k: v for k, v in self.display.about(m.target).items() if v not in ("", None)}
            found.append({"mark": m.number, "title": m.title, "by": m.by} | facts)
        return {"marks": found}

    def mark(self, target: str, title: str = "") -> dict[str, Any]:
        """The agent numbers a target, to ask about it in the chat or in a callout."""
        self._may_step()
        t = self._visible(target)
        words = _text(title, MAX_CHOICE, "title") if title.strip() else t.title
        m = self.marks.add(target, words, AGENT)
        return {"mark": m.number, "title": m.title, "by": m.by}

    def look(self, max_side: int = 1280) -> Picture:
        png = self.display.picture(max(300, min(max_side, 1568)))
        return Picture(png, note=f"The whole window now. Guide: {self.state}.")

    def refuse(self, spec: ToolSpec, initiator: str) -> str:
        """Why another tool's call may not change the view now ("": it may). The person's own
        calls (initiator ``user``) always may."""
        if initiator == "user" or spec.side_effect != "view" or spec.group == GROUP:
            return ""
        if self.scripted:
            return SCRIPT_LEADS.format(title=self.title)
        if self.state == PAUSED:
            return "Paused: the person is using the window. Wait with guide_answer."
        if self.state == STOPPED:
            return (
                "The person stopped the guide, so agents may not change the view. Talk to them; "
                "guide_start asks whether you may show something again."
            )
        return ""

    # ---- the parts -------------------------------------------------------------------------
    def _set(self, state: str) -> None:
        self.state = state
        self.may_answer = False
        if state == PAUSED:
            self.meanwhile = {}
        if state in (IDLE, STOPPED):
            self.marks.clear_by(AGENT)  # the person's stay: they may still write about them
            self._clear()
        elif state != OFFERED:
            self.display.marker(state, self.title)
        self._touch()
        for changed in list(self.watchers):
            changed()

    def _touch(self) -> None:
        """Someone is here: the idle time starts again."""
        if self._cancel_idle is not None:
            self._cancel_idle()
            self._cancel_idle = None
        if self.state in (DRIVING, PAUSED):
            self._cancel_idle = self.display.after(IDLE_SECONDS, self._idle)

    def _idle(self) -> None:
        self._cancel_idle = None
        if self._open:  # the question stays until it is answered
            self._touch()
        else:
            self._end(IDLE, "The guide ended: nothing happened for a while.")

    def _may_step(self) -> None:
        answers = self.may_answer and self.state == PAUSED
        if self.state == PAUSED and not answers:
            raise GuideError("Paused: the person is using the window. Wait with guide_answer.")
        if self.state == STOPPED:
            raise GuideError("The person stopped the guide. Talk to them in the chat.")
        if self.state != DRIVING and not answers:
            raise GuideError("not started: guide_start asks the person first")
        if self._open and self._aside is None:  # an aside makes room for the answer
            raise GuideError("a question is open, so it is the person's turn: guide_answer waits")
        if self._move is not None:
            raise GuideError("the pointer is still moving for another call")
        self._touch()

    def _visible(self, name: str) -> Target:
        t = self.display.target(name)
        if t is None:
            raise GuideError(f"no target {name!r} now: guide_targets lists them")
        if not t.visible:
            raise GuideError(f"{name} is not on the screen now{f' ({t.note})' if t.note else ''}")
        return t

    def _cues(
        self, cues: Sequence[Cue | Mapping[str, Any]], spoken: tuple[str, str]
    ) -> tuple[Cue, ...]:
        """Checked: each phrase is spoken, and what it shows is there."""
        try:
            made = read_cues(cues, *spoken)
        except CueError as exc:
            raise GuideError(str(exc)) from None
        for cue in made:
            for name in cue.show:
                if self.display.target(name) is None:
                    raise GuideError(f"cues: {cue.say!r}: no target {name!r} now")
        return made

    def _pressable(self, name: str) -> Target:
        t = self._visible(name)
        if not t.safe:
            raise GuideError(
                f"only the person may press {name} ({t.title}): point at it and ask with "
                "until_pressed"
            )
        if not t.enabled:
            raise GuideError(f"{name} ({t.title}) is greyed out now")
        return t

    def _go(self, target: str, then: Callable[[], Any]) -> Later:
        """Move to ``target``, then ``then()``: its result is the call's."""
        if self._aside is not None:
            self._close_question()
        out = self._move = Later("The pointer is moving.")
        self.talk.callout_gone()  # the display takes it away: it was about the last target

        def arrived() -> None:
            if out.done:  # paused or stopped on the way
                return
            self._move = None
            try:
                result = then()
            except Exception as exc:  # noqa: BLE001 - reported to the agent
                out.resolve(str(exc) or type(exc).__name__, error=True)
            else:
                out.resolve(result)

        self.display.move_to(target, arrived)
        return out

    def _prepare(
        self,
        text: str,
        choices: Sequence[str],
        question: str,
        cues: Sequence[Cue],
        around: Around,
    ) -> None:
        """A display whose callout goes along to the target is told what it will hold there."""
        for name in around.names:
            if self.display.target(name) is None:
                raise GuideError(f"no target {name!r} now: the step refers to it")
        here = getattr(self.display, "options", None)
        for name in around.options:
            if here is None or name not in here.spreads:
                raise GuideError(f"nothing called {name!r} can be chosen here")
        if (prepare := getattr(self.display, "prepare", None)) is not None:
            prepare(text, choices, question, _keeps(cues, around.names), around)

    def _halt(self, why: str) -> None:
        move, self._move = self._move, None
        if move is not None:
            self.display.halt()
            self.talk.not_coming()
            move.resolve(why, error=True)

    def _question(
        self,
        text: str,
        at: str | None,
        choices: Sequence[str],
        reply: bool,
        spoken: tuple[str, str],
        question: str = "",
        cues: Sequence[Cue] = (),
        around: Around = ALONE,
        spoken_question: str = "",
    ) -> None:
        self._open, self.last_answer, self.choices = True, None, tuple(choices)
        self._aside = None
        self._say(
            text,
            at,
            choices,
            reply,
            self._answered,
            spoken,
            question,
            cues,
            around,
            spoken_question,
        )

    def _say(
        self,
        text: str,
        at: str | None,
        choices: Sequence[str],
        reply: bool,
        answer: Callable[[str, str], None] | None,
        spoken: tuple[str, str],
        question: str = "",
        cues: Sequence[Cue] = (),
        around: Around = ALONE,
        spoken_question: str = "",
    ) -> None:
        """Show a callout, and have it read aloud if the person wants that (not its choices)."""
        self.said += 1
        if not self.scripted or self.may_answer:
            self.heard.answered()
        keep = _keeps(cues, around.names)
        self.display.callout(text, at, choices, reply, answer, question, keep)
        self.talk.callout(text, *spoken, question, cues, spoken_question)

    def _clear(self) -> None:
        self.talk.callout_gone()
        self.display.clear()

    def _answered(self, kind: str, value: str, facts: Mapping[str, Any] | None = None) -> None:
        """``kind``: choice, reply, pressed, moved or verdict (``facts``: the answer in full)."""
        if not self._open:
            return
        aside = self._aside
        self._close_question()
        if aside is not None:
            aside(kind, value)
            return
        self.talk.callout_gone()  # they have read it
        if self.state == OFFERED:
            if value == START:
                self.display.settle(value)
                self._set(DRIVING)
                self._tell({"started": True})
            else:
                self._clear()
                self.state = self._before_offer
                self._tell({"started": False, "answer": NOT_NOW})
            return
        self.display.settle(value if kind not in ("pressed", "moved") else "")
        self._touch()
        if facts is not None:
            self._tell(dict(facts))
        else:
            self._tell({"answer": value} if kind == "choice" else {kind: value})

    def _close_question(self) -> None:
        self._open, self._for_verdict, self.choices = False, False, ()
        self._pressing, self._aside = "", None
        if self._unwatch is not None:
            self._unwatch()
            self._unwatch = None

    def _wait(self, seconds: float) -> Later:
        """A ``Later`` for what the person does next, or for the time limit."""
        if self._waiter is not None:  # one call waits at a time: the newest
            self._tell(_waiting("another call waits now"), keep=False)
        self._waiter = later = Later(_NO_ANSWER)
        limit = min(max(float(seconds), 0.0), MAX_WAIT_SECONDS)

        def over() -> None:
            self._cancel_wait = None
            if self._waiter is later:
                self._tell(_waiting("no answer yet"), keep=False)

        self._cancel_wait = self.display.after(limit, over)
        return later

    def _tell(self, result: Mapping[str, Any], keep: bool = True, error: bool = False) -> None:
        if keep:
            self.last_answer = dict(result)
        if self._cancel_wait is not None:
            self._cancel_wait()
            self._cancel_wait = None
        waiter, self._waiter = self._waiter, None
        if waiter is not None:
            waiter.resolve(dict(result), error)

    def _end(self, state: str, why: str) -> None:
        self._close_question()
        self._set(state)
        self._halt(why)
        self._tell({state: True, "note": why})


def offer_text(by: str, title: str, why: str = "") -> str:
    """The question whether ``by`` may start."""
    text = f"{by} would like to show you: {title}"
    return f"{text}\n\n{why.strip()}" if why.strip() else text


_NO_ANSWER = "No answer yet: guide_answer waits for it."


def _waiting(why: str) -> dict[str, Any]:
    return {"waiting": True, "note": f"{why}: guide_answer waits on"}


def _text(value: str, longest: int, what: str) -> str:
    value = str(value).strip()
    if not value:
        raise GuideError(f"{what}: empty")
    if len(value) > longest:
        raise GuideError(f"{what}: {len(value)} characters, at most {longest}")
    return value


def _spoken(summary: str, more: str) -> tuple[str, str]:
    """The two tiers, checked."""
    if more.strip() and not summary.strip():
        raise GuideError("spoken_more goes on from spoken: give both")
    return (
        _text(summary, MAX_TEXT, "spoken") if summary.strip() else "",
        _text(more, MAX_MORE, "spoken_more") if more.strip() else "",
    )


def _keeps(cues: Sequence[Cue], scope: Sequence[str]) -> tuple[str, ...]:
    """The targets a callout should not cover."""
    return tuple(dict.fromkeys([*(name for cue in cues for name in cue.show), *scope]))


# ---- the tools -----------------------------------------------------------------------------
_TARGET = {
    "type": "string",
    "description": "A target's name, from guide_targets. In an open exhibit: code:lines=12, "
    "code:lines=12-15 or code:lines=12;text=word. In an open proposed change: "
    "change:src/a.h;new=12, or old=12-15 for lines before the change.",
}
_SPOKEN = {
    "type": "string",
    "description": "The summary, said aloud when the person has Speaking on: one sentence for the "
    "ear that is enough by itself, in whole words, without code, symbols or anything private (a "
    "speech service may be given it). Left out, the text is read without its marks.",
}
_SPOKEN_MORE = {
    "type": "string",
    "description": "The rest, said when the person asks for it (Space or More), or at once if they "
    f"want all: two to four sentences (at most {MAX_MORE} characters) that go on from spoken and "
    "do not repeat it, written the same way. What matters must also be in the text on the screen.",
}
_WAIT = {
    "type": "number",
    "minimum": 0,
    "description": f"Seconds to wait for the person (default {WAIT_SECONDS}, at most "
    f"{MAX_WAIT_SECONDS}). A later answer is kept for guide_answer.",
}


_HEAR_WAIT = {
    "type": "number",
    "minimum": 0,
    "description": f"Seconds to listen (default {WAIT_SECONDS}, at most {MAX_WAIT_SECONDS}).",
}


def _obj(props: dict[str, Any], required: Sequence[str] = ()) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": props,
        "required": list(required),
        "additionalProperties": False,
    }


def guide_tools(guide: Guide) -> list[ToolSpec]:
    """The guide's tools (group ``guide``): none saves anything or runs code."""
    return grouped(
        GROUP,
        [
            ToolSpec(
                "guide_start",
                "Ask the person, in their window, whether you may show them something there: "
                "title (a few words) and why. Nothing else works until they press Start.",
                guide.agents(guide.start),
                _obj(
                    {
                        "title": {"type": "string"},
                        "why": {"type": "string"},
                        "spoken": _SPOKEN,
                        "spoken_more": _SPOKEN_MORE,
                        "wait": _WAIT,
                    },
                    ["title"],
                ),
                effect="view",
            ),
            ToolSpec(
                "guide_targets",
                "What can be pointed at now: name, title, whether it is visible and enabled, and "
                "person_only when you may not press it. within: only names starting with this "
                "(a list's name gives its rows). talk: the person's choices (off, on, once) for "
                "Speaking (callouts are read aloud; detail: the summary, or all), Listening and "
                "Selecting (their clicks mark things), with what each is doing now; only they "
                "change them.",
                guide.describe,
                _obj({"within": {"type": "string"}, "limit": {"type": "integer", "minimum": 1}}),
                effect="read",
            ),
            ToolSpec(
                "guide_point",
                "Move your pointer to a target, which lights up, and explain it in a callout "
                f"beside it (text, at most {MAX_TEXT} characters). Text alone says something "
                "without pointing. The callout stays until the next step.",
                guide.agents(guide.point, answers=True),
                _obj(
                    {
                        "target": _TARGET,
                        "text": {"type": "string"},
                        "spoken": _SPOKEN,
                        "spoken_more": _SPOKEN_MORE,
                        "cues": CUES_SCHEMA,
                    }
                ),
                effect="view",
            ),
            ToolSpec(
                "guide_press",
                "Move your pointer to a target and press it: its real action runs. Refused for "
                "person_only targets. want: for a target with a checked state, press only if it "
                "is not already so.",
                guide.agents(guide.press),
                _obj(
                    {"target": _TARGET, "want": {"type": "string", "enum": ["on", "off"]}},
                    ["target"],
                ),
                effect="view",
            ),
            ToolSpec(
                "guide_ask",
                "Ask the person in a callout and wait for the answer: text explains, question is "
                "the question itself, shown apart below it (and not read aloud unless the person "
                "wants that). Give one or both. choices become buttons "
                f"(default one, {NEXT}), reply adds a text box, until_pressed ends when they "
                "press the target themselves, and until_verdict when they have given a verdict in "
                "a review (the answer says which: verdict, subject, note). until_pressed on a "
                "button of a review (review.next) also ends when the person goes to another step "
                "or order some other way: the answer is moved, with the order and the step. "
                "With either, no button "
                "is needed, and the callout goes away by itself. While it is open, the window is "
                "theirs to use.",
                guide.agents(guide.ask, answers=True),
                _obj(
                    {
                        "text": {"type": "string"},
                        "question": {"type": "string"},
                        "target": _TARGET,
                        "choices": {"type": "array", "items": {"type": "string"}},
                        "reply": {"type": "boolean"},
                        "until_pressed": {"type": "boolean"},
                        "until_verdict": {"type": "boolean"},
                        "spoken": _SPOKEN,
                        "spoken_more": _SPOKEN_MORE,
                        "cues": CUES_SCHEMA,
                        "wait": _WAIT,
                    },
                ),
                effect="view",
            ),
            ToolSpec(
                "guide_answer",
                "Wait (on) for the person: the answer to the open question, or that they let you "
                "carry on after a pause. Gives the last answer again if nothing is open.",
                guide.agents(guide.answer, answers=True),
                _obj({"wait": _WAIT}),
                effect="read",
            ),
            ToolSpec(
                "guide_heard",
                "Listen: wait for the next thing the person says or types in the window's line and "
                "sends with Go, unless it answers an open question. Gives said, the time, marks "
                "(what they have numbered: number, target, title) and view (what is shown). Works "
                "without guide_start, and allows nothing more: to show them something, ask with "
                "guide_start. The window tells them that you listen, while this waits and for a "
                "minute after; then call it again, or they are told that nobody listens. If view "
                "has a script, that waits for your answer: give it with guide_point or guide_ask, "
                "without guide_start. Up to "
                f"{KEPT} sentences are kept meanwhile (more: how many are left).",
                guide.hear,
                _obj({"wait": _HEAR_WAIT}),
                effect="read",
            ),
            ToolSpec(
                "guide_marks",
                'What the person has numbered on the screen (they write "#1 is too small"): each '
                "mark's number, title, what it is, the panel it is in, its text and its size. "
                "Works without guide_start. A mark is a target too: mark:1.",
                guide.marked,
                _obj({}),
                effect="read",
            ),
            ToolSpec(
                "guide_mark",
                'Put a number on a target yourself, so you can ask about it ("do you mean #2 or '
                "#3?\"). Your marks go when the guide ends; the person's stay.",
                guide.agents(guide.mark, answers=True),
                _obj({"target": _TARGET, "title": {"type": "string"}}, ["target"]),
                effect="view",
            ),
            ToolSpec(
                "guide_look",
                "A picture of the whole window as the person sees it (PNG, longest side max_side "
                "pixels), panels, pointer and callout included. About a thousand or more tokens.",
                guide.look,
                _obj({"max_side": {"type": "integer", "minimum": 300}}),
                effect="read",
            ),
            ToolSpec(
                "guide_stop",
                "You are done: the pointer, the callout and the marker go away.",
                guide.agents(guide.finish),
                _obj({}),
                effect="view",
            ),
        ],
    )
